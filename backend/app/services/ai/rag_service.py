from typing import Optional, List, Dict, Any, Tuple, AsyncGenerator
from datetime import datetime, timezone
import asyncio
from dataclasses import dataclass
from enum import Enum
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import logger
from app.core.exceptions import ValidationError, ResourceNotFoundError
from app.services.ai.llm_service import LLMService, LLMMessage, LLMResponse
from app.services.ai.embedding_service import EmbeddingService
from app.services.document import DocumentService
from app.services.chunk import ChunkService
from app.models.chunk import Chunk
from app.core.database.hybrid_search import HybridSearchService, SearchStrategy as HybridSearchStrategy


class RAGStrategy(str, Enum):
    """RAG retrieval strategies"""
    SIMILARITY = "similarity"
    HYBRID = "hybrid"
    KEYWORD = "keyword"
    SEMANTIC = "semantic"
    CONTEXTUAL = "contextual"


@dataclass
class RAGConfig:
    """RAG configuration"""
    strategy: RAGStrategy = RAGStrategy.HYBRID
    max_retrieved_chunks: int = 10
    similarity_threshold: float = 0.7
    chunk_overlap_window: int = 1
    context_max_tokens: int = 4000
    rerank_results: bool = True
    include_metadata: bool = True
    enable_query_expansion: bool = True
    enable_answer_synthesis: bool = True


@dataclass
class RetrievalResult:
    """Retrieved chunk with metadata"""
    chunk: Chunk
    similarity_score: float
    rank: int
    metadata: Dict[str, Any]


@dataclass
class RAGResponse:
    """RAG-enhanced response"""
    answer: str
    sources: List[RetrievalResult]
    query: str
    strategy: RAGStrategy
    llm_response: LLMResponse
    retrieval_time: float
    generation_time: float
    total_time: float
    metadata: Dict[str, Any]


class RAGService:
    """Retrieval Augmented Generation service"""
    
    def __init__(self, db: AsyncSession):
        self.db = db
        self.llm_service = LLMService()
        self.embedding_service = EmbeddingService()
        self.document_service = DocumentService(db)
        self.chunk_service = ChunkService(db)
        self.hybrid_search = HybridSearchService()
        self.config = RAGConfig()
    
    async def query(
        self,
        query: str,
        user_id: str,
        conversation_id: Optional[str] = None,
        document_ids: Optional[List[str]] = None,
        strategy: Optional[RAGStrategy] = None,
        config_override: Optional[RAGConfig] = None,
        **llm_kwargs
    ) -> RAGResponse:
        """Perform RAG query with retrieval and generation"""
        
        start_time = datetime.now(timezone.utc)
        
        # Use provided config or default
        config = config_override or self.config
        if strategy:
            config.strategy = strategy
        
        # Expand query if enabled
        expanded_query = query
        if config.enable_query_expansion:
            expanded_query = await self._expand_query(query, user_id, conversation_id)
        
        # Retrieve relevant chunks
        retrieval_start = datetime.now(timezone.utc)
        retrieved_chunks = await self._retrieve_chunks(
            query=expanded_query,
            user_id=user_id,
            document_ids=document_ids,
            strategy=config.strategy,
            max_chunks=config.max_retrieved_chunks,
            similarity_threshold=config.similarity_threshold
        )
        
        retrieval_time = (datetime.now(timezone.utc) - retrieval_start).total_seconds()
        
        # Rerank if enabled
        if config.rerank_results and len(retrieved_chunks) > 1:
            retrieved_chunks = await self._rerank_chunks(query, retrieved_chunks)
        
        # Add context windows around chunks
        if config.chunk_overlap_window > 0:
            retrieved_chunks = await self._add_context_windows(retrieved_chunks, config.chunk_overlap_window)
        
        # Generate answer with context
        generation_start = datetime.now(timezone.utc)
        
        context_text = self._build_context_text(retrieved_chunks, config.context_max_tokens)
        llm_response = await self._generate_answer(
            query=query,
            context=context_text,
            user_id=user_id,
            conversation_id=conversation_id,
            **llm_kwargs
        )
        
        generation_time = (datetime.now(timezone.utc) - generation_start).total_seconds()
        total_time = (datetime.now(timezone.utc) - start_time).total_seconds()
        
        # Build response
        return RAGResponse(
            answer=llm_response.content,
            sources=retrieved_chunks,
            query=query,
            strategy=config.strategy,
            llm_response=llm_response,
            retrieval_time=retrieval_time,
            generation_time=generation_time,
            total_time=total_time,
            metadata={
                "expanded_query": expanded_query,
                "num_sources": len(retrieved_chunks),
                "context_tokens": len(context_text.split()) if context_text else 0,
                "config": config.__dict__
            }
        )
    
    async def stream_query(
        self,
        query: str,
        user_id: str,
        conversation_id: Optional[str] = None,
        document_ids: Optional[List[str]] = None,
        strategy: Optional[RAGStrategy] = None,
        config_override: Optional[RAGConfig] = None,
        **llm_kwargs
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """Stream RAG query response"""
        
        start_time = datetime.now(timezone.utc)
        
        # Use provided config or default
        config = config_override or self.config
        if strategy:
            config.strategy = strategy
        
        # First, send retrieval status
        yield {
            "type": "retrieval_start",
            "query": query,
            "strategy": config.strategy.value,
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
        
        # Expand query if enabled
        expanded_query = query
        if config.enable_query_expansion:
            expanded_query = await self._expand_query(query, user_id, conversation_id)
            
            if expanded_query != query:
                yield {
                    "type": "query_expansion",
                    "original_query": query,
                    "expanded_query": expanded_query,
                    "timestamp": datetime.now(timezone.utc).isoformat()
                }
        
        # Retrieve chunks
        retrieval_start = datetime.now(timezone.utc)
        retrieved_chunks = await self._retrieve_chunks(
            query=expanded_query,
            user_id=user_id,
            document_ids=document_ids,
            strategy=config.strategy,
            max_chunks=config.max_retrieved_chunks,
            similarity_threshold=config.similarity_threshold
        )
        
        retrieval_time = (datetime.now(timezone.utc) - retrieval_start).total_seconds()
        
        yield {
            "type": "retrieval_complete",
            "num_chunks": len(retrieved_chunks),
            "retrieval_time": retrieval_time,
            "sources": [
                {
                    "chunk_id": chunk.chunk.id,
                    "document_id": chunk.chunk.document_id,
                    "similarity_score": chunk.similarity_score,
                    "document_title": chunk.chunk.document.title if chunk.chunk.document else None
                }
                for chunk in retrieved_chunks[:5]  # Show top 5 sources
            ],
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
        
        # Rerank if enabled
        if config.rerank_results and len(retrieved_chunks) > 1:
            retrieved_chunks = await self._rerank_chunks(query, retrieved_chunks)
            
            yield {
                "type": "reranking_complete",
                "timestamp": datetime.now(timezone.utc).isoformat()
            }
        
        # Add context windows
        if config.chunk_overlap_window > 0:
            retrieved_chunks = await self._add_context_windows(retrieved_chunks, config.chunk_overlap_window)
        
        # Build context and start generation
        context_text = self._build_context_text(retrieved_chunks, config.context_max_tokens)
        
        yield {
            "type": "generation_start",
            "context_tokens": len(context_text.split()) if context_text else 0,
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
        
        # Stream the answer generation
        messages = self._build_llm_messages(query, context_text, user_id, conversation_id)
        
        generation_start = datetime.now(timezone.utc)
        full_answer = ""
        
        async for chunk in self.llm_service.generate_stream(messages, **llm_kwargs):
            if chunk.get("content"):
                full_answer += chunk["content"]
            
            # Forward the chunk with RAG metadata
            chunk.update({
                "rag_query": query,
                "num_sources": len(retrieved_chunks)
            })
            
            yield chunk
        
        generation_time = (datetime.now(timezone.utc) - generation_start).total_seconds()
        total_time = (datetime.now(timezone.utc) - start_time).total_seconds()
        
        # Final summary
        yield {
            "type": "rag_complete",
            "query": query,
            "answer": full_answer,
            "sources": [
                {
                    "chunk_id": chunk.chunk.id,
                    "document_id": chunk.chunk.document_id,
                    "similarity_score": chunk.similarity_score,
                    "rank": chunk.rank,
                    "content_preview": chunk.chunk.content[:200] + "..." if len(chunk.chunk.content) > 200 else chunk.chunk.content,
                    "document_title": chunk.chunk.document.title if chunk.chunk.document else None,
                    "metadata": chunk.metadata
                }
                for chunk in retrieved_chunks
            ],
            "performance": {
                "retrieval_time": retrieval_time,
                "generation_time": generation_time,
                "total_time": total_time
            },
            "metadata": {
                "strategy": config.strategy.value,
                "expanded_query": expanded_query,
                "context_tokens": len(context_text.split()) if context_text else 0
            },
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
    
    async def _retrieve_chunks(
        self,
        query: str,
        user_id: str,
        document_ids: Optional[List[str]] = None,
        strategy: RAGStrategy = RAGStrategy.HYBRID,
        max_chunks: int = 10,
        similarity_threshold: float = 0.7
    ) -> List[RetrievalResult]:
        """Retrieve relevant chunks using specified strategy"""
        
        if strategy == RAGStrategy.SIMILARITY or strategy == RAGStrategy.SEMANTIC:
            return await self._semantic_retrieval(query, user_id, document_ids, max_chunks, similarity_threshold)
        
        elif strategy == RAGStrategy.KEYWORD:
            return await self._keyword_retrieval(query, user_id, document_ids, max_chunks)
        
        elif strategy == RAGStrategy.HYBRID:
            # Use the hybrid search service for advanced retrieval
            return await self._hybrid_search_retrieval(
                query, user_id, document_ids, max_chunks, similarity_threshold
            )
        
        elif strategy == RAGStrategy.CONTEXTUAL:
            # Use conversation context for better retrieval
            return await self._contextual_retrieval(query, user_id, document_ids, max_chunks, similarity_threshold)
        
        else:
            raise ValidationError(f"Unknown RAG strategy: {strategy}")
    
    async def _semantic_retrieval(
        self,
        query: str,
        user_id: str,
        document_ids: Optional[List[str]] = None,
        max_chunks: int = 10,
        similarity_threshold: float = 0.7
    ) -> List[RetrievalResult]:
        """Semantic retrieval using embeddings"""
        
        try:
            # Use the chunk service's similarity search
            chunks = await self.chunk_service.similarity_search(
                user_id=user_id,
                query_text=query,
                limit=max_chunks,
                document_id=document_ids[0] if document_ids and len(document_ids) == 1 else None,
                similarity_threshold=similarity_threshold
            )
            
            results = []
            for i, chunk in enumerate(chunks):
                similarity_score = getattr(chunk, '_similarity_score', 0.8)  # Mock score
                
                results.append(RetrievalResult(
                    chunk=chunk,
                    similarity_score=similarity_score,
                    rank=i + 1,
                    metadata={
                        "retrieval_method": "semantic",
                        "query": query,
                        "similarity_score": similarity_score
                    }
                ))
            
            return results
            
        except Exception as e:
            logger.error(f"Semantic retrieval failed: {e}")
            return []
    
    async def _keyword_retrieval(
        self,
        query: str,
        user_id: str,
        document_ids: Optional[List[str]] = None,
        max_chunks: int = 10
    ) -> List[RetrievalResult]:
        """Keyword-based retrieval using text search"""
        
        try:
            # Use the message service's search functionality as a base
            from app.services.message import MessageService
            message_service = MessageService(self.db)
            
            # Search for chunks with similar functionality
            # For now, use a simple text search approach
            chunks = await self.chunk_service.search_chunks(
                user_id=user_id,
                search_params={"query": query},
                limit=max_chunks
            )
            
            chunks_only = chunks[0] if isinstance(chunks, tuple) else chunks
            
            results = []
            for i, chunk in enumerate(chunks_only):
                # Simple relevance score based on query term matches
                relevance_score = self._calculate_keyword_score(query, chunk.content)
                
                results.append(RetrievalResult(
                    chunk=chunk,
                    similarity_score=relevance_score,
                    rank=i + 1,
                    metadata={
                        "retrieval_method": "keyword",
                        "query": query,
                        "relevance_score": relevance_score
                    }
                ))
            
            return results
            
        except Exception as e:
            logger.error(f"Keyword retrieval failed: {e}")
            return []
    
    async def _hybrid_search_retrieval(
        self,
        query: str,
        user_id: str,
        document_ids: Optional[List[str]] = None,
        max_chunks: int = 10,
        similarity_threshold: float = 0.7
    ) -> List[RetrievalResult]:
        """Advanced hybrid search retrieval using HybridSearchService"""
        
        try:
            # Map RAG strategy to hybrid search strategy
            search_strategy = HybridSearchStrategy.BALANCED
            
            # Perform hybrid search
            search_results = await self.hybrid_search.search(
                query=query,
                user_id=user_id,
                document_ids=document_ids,
                strategy=search_strategy,
                top_k=max_chunks
            )
            
            # Convert hybrid search results to RetrievalResult format
            results = []
            for i, search_result in enumerate(search_results):
                # Get the actual chunk from database
                chunk = await self.chunk_service.get_chunk(search_result.chunk_id)
                
                if chunk:
                    results.append(RetrievalResult(
                        chunk=chunk,
                        similarity_score=search_result.combined_score,
                        rank=search_result.rank,
                        metadata={
                            "retrieval_method": "hybrid_search",
                            "query": query,
                            "combined_score": search_result.combined_score,
                            "vector_score": search_result.vector_score,
                            "keyword_score": search_result.keyword_score,
                            "document_id": search_result.document_id,
                            "search_metadata": search_result.metadata
                        }
                    ))
            
            return results
            
        except Exception as e:
            logger.error(f"Hybrid search retrieval failed: {e}")
            # Fallback to semantic retrieval
            return await self._semantic_retrieval(
                query, user_id, document_ids, max_chunks, similarity_threshold
            )
    
    async def _contextual_retrieval(
        self,
        query: str,
        user_id: str,
        document_ids: Optional[List[str]] = None,
        max_chunks: int = 10,
        similarity_threshold: float = 0.7
    ) -> List[RetrievalResult]:
        """Contextual retrieval considering conversation history"""
        
        # For now, use hybrid search as base with contextual enhancement
        # In a full implementation, this would consider conversation context
        return await self._hybrid_search_retrieval(
            query, user_id, document_ids, max_chunks, similarity_threshold
        )
    
    async def _rerank_chunks(
        self,
        query: str,
        chunks: List[RetrievalResult]
    ) -> List[RetrievalResult]:
        """Rerank retrieved chunks for better relevance"""
        
        # Simple reranking based on query-chunk similarity
        # In production, use dedicated reranking models
        
        for chunk in chunks:
            # Calculate additional relevance signals
            content_length_penalty = len(chunk.chunk.content) / 10000  # Prefer shorter chunks
            recency_boost = 1.0  # Could boost newer documents
            
            # Adjust similarity score
            adjusted_score = (
                chunk.similarity_score * 0.7 +  # Original similarity
                (1 - content_length_penalty) * 0.2 +  # Length penalty
                recency_boost * 0.1  # Recency boost
            )
            
            chunk.similarity_score = min(adjusted_score, 1.0)
        
        # Re-sort by adjusted scores
        chunks.sort(key=lambda x: x.similarity_score, reverse=True)
        
        # Update ranks
        for i, chunk in enumerate(chunks):
            chunk.rank = i + 1
        
        return chunks
    
    async def _add_context_windows(
        self,
        chunks: List[RetrievalResult],
        window_size: int
    ) -> List[RetrievalResult]:
        """Add surrounding chunks for better context"""
        
        enhanced_chunks = []
        
        for result in chunks:
            try:
                # Get context around each chunk
                context_chunks = await self.chunk_service.get_chunk_context(
                    chunk_id=result.chunk.id,
                    user_id=result.chunk.user_id,
                    context_size=window_size
                )
                
                if context_chunks:
                    # Combine content from context chunks
                    combined_content = "\n".join([
                        chunk.content for chunk in context_chunks
                    ])
                    
                    # Create enhanced chunk with combined content
                    enhanced_chunk = result.chunk
                    enhanced_chunk._enhanced_content = combined_content
                    
                    result.metadata["context_window_size"] = len(context_chunks)
                    result.metadata["has_context"] = True
                else:
                    result.metadata["has_context"] = False
                
                enhanced_chunks.append(result)
                
            except Exception as e:
                logger.warning(f"Failed to add context window for chunk {result.chunk.id}: {e}")
                enhanced_chunks.append(result)
        
        return enhanced_chunks
    
    def _build_context_text(
        self,
        retrieved_chunks: List[RetrievalResult],
        max_tokens: int
    ) -> str:
        """Build context text from retrieved chunks"""
        
        if not retrieved_chunks:
            return ""
        
        context_parts = []
        current_tokens = 0
        
        for result in retrieved_chunks:
            chunk = result.chunk
            
            # Use enhanced content if available, otherwise original
            content = getattr(chunk, '_enhanced_content', chunk.content)
            
            # Estimate token count (rough approximation)
            content_tokens = len(content.split())
            
            if current_tokens + content_tokens > max_tokens:
                # Try to fit partial content
                remaining_tokens = max_tokens - current_tokens
                if remaining_tokens > 50:  # Only if meaningful content can fit
                    words = content.split()
                    partial_content = " ".join(words[:remaining_tokens])
                    context_parts.append(f"[Document: {chunk.document.title if chunk.document else 'Unknown'}]\n{partial_content}...\n")
                break
            
            context_parts.append(f"[Document: {chunk.document.title if chunk.document else 'Unknown'}]\n{content}\n")
            current_tokens += content_tokens
        
        return "\n---\n".join(context_parts)
    
    def _build_llm_messages(
        self,
        query: str,
        context: str,
        user_id: str,
        conversation_id: Optional[str] = None
    ) -> List[LLMMessage]:
        """Build LLM messages for RAG generation"""
        
        system_prompt = """당신은 제공된 문서를 바탕으로 정확하고 도움이 되는 답변을 제공하는 AI 어시스턴트입니다.

지침:
1. 제공된 문서의 정보만을 사용하여 답변하세요
2. 문서에서 찾을 수 없는 정보는 "제공된 문서에서 해당 정보를 찾을 수 없습니다"라고 명시하세요
3. 답변할 때는 관련된 문서를 참조하세요
4. 정확하고 간결하며 도움이 되는 답변을 제공하세요
5. 한국어로 답변하세요"""
        
        messages = [
            LLMMessage(role="system", content=system_prompt)
        ]
        
        if context:
            context_message = f"참고 문서:\n\n{context}\n\n질문에 답하기 위해 위의 문서를 참조하세요."
            messages.append(LLMMessage(role="user", content=context_message))
        
        messages.append(LLMMessage(role="user", content=query))
        
        return messages
    
    async def _generate_answer(
        self,
        query: str,
        context: str,
        user_id: str,
        conversation_id: Optional[str] = None,
        **llm_kwargs
    ) -> LLMResponse:
        """Generate answer using LLM with context"""
        
        messages = self._build_llm_messages(query, context, user_id, conversation_id)
        
        return await self.llm_service.generate_response(
            messages=messages,
            **llm_kwargs
        )
    
    async def _expand_query(
        self,
        query: str,
        user_id: str,
        conversation_id: Optional[str] = None
    ) -> str:
        """Expand query with synonyms and related terms"""
        
        # Simple query expansion (in production, use more sophisticated methods)
        # For now, just return the original query
        return query
    
    def _calculate_keyword_score(self, query: str, content: str) -> float:
        """Calculate keyword relevance score"""
        
        query_terms = set(query.lower().split())
        content_terms = set(content.lower().split())
        
        if not query_terms:
            return 0.0
        
        # Simple term frequency scoring
        matches = query_terms.intersection(content_terms)
        score = len(matches) / len(query_terms)
        
        return min(score, 1.0)
    
    def update_config(self, new_config: RAGConfig):
        """Update RAG configuration"""
        self.config = new_config
        logger.info(f"RAG configuration updated: {new_config}")
    
    async def health_check(self) -> Dict[str, Any]:
        """Check health of RAG service components"""
        
        health_status = {
            "rag_service": "healthy",
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
        
        # Check LLM service
        try:
            llm_health = await self.llm_service.health_check()
            health_status["llm_service"] = llm_health
        except Exception as e:
            health_status["llm_service"] = {"status": "unhealthy", "error": str(e)}
        
        # Check embedding service
        try:
            embedding_health = await self.embedding_service.health_check()
            health_status["embedding_service"] = embedding_health
        except Exception as e:
            health_status["embedding_service"] = {"status": "unhealthy", "error": str(e)}
        
        return health_status
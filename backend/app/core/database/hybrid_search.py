from typing import Optional, List, Dict, Any, Tuple, Union
from datetime import datetime, timezone
import asyncio
from dataclasses import dataclass
from enum import Enum
import math

from app.core.logging import logger
from app.core.exceptions import ValidationError, ResourceNotFoundError
from app.core.database.vector_db import VectorDBService, VectorSearchResult
from app.core.database.search_db import SearchDBService, SearchResult
from app.services.ai.embedding_service import EmbeddingService


class SearchStrategy(str, Enum):
    """Hybrid search strategies"""
    VECTOR_ONLY = "vector_only"
    KEYWORD_ONLY = "keyword_only"
    HYBRID_WEIGHTED = "hybrid_weighted"
    HYBRID_RRF = "hybrid_rrf"  # Reciprocal Rank Fusion
    ADAPTIVE = "adaptive"


@dataclass
class HybridSearchConfig:
    """Hybrid search configuration"""
    strategy: SearchStrategy = SearchStrategy.HYBRID_WEIGHTED
    vector_weight: float = 0.7
    keyword_weight: float = 0.3
    rrf_k: int = 60  # RRF parameter
    top_k: int = 10
    similarity_threshold: float = 0.5
    enable_reranking: bool = True
    boost_recent: bool = True
    boost_user_content: bool = True
    enable_query_expansion: bool = False


@dataclass
class HybridSearchResult:
    """Unified search result from hybrid search"""
    id: str
    document_id: Optional[str]
    chunk_id: Optional[str]
    title: str
    content: str
    score: float
    vector_score: Optional[float] = None
    keyword_score: Optional[float] = None
    rank: Optional[int] = None
    source: str = "hybrid"  # vector, keyword, or hybrid
    metadata: Dict[str, Any] = None
    highlights: Optional[Dict[str, List[str]]] = None
    created_at: Optional[datetime] = None


class HybridSearchService:
    """Hybrid search service combining vector and keyword search"""
    
    def __init__(self):
        self.vector_service = VectorDBService()
        self.search_service = SearchDBService()
        self.embedding_service = EmbeddingService()
        self.config = HybridSearchConfig()
    
    async def initialize(self):
        """Initialize search services and create indexes"""
        try:
            # Create vector collection for documents
            await self.vector_service.create_collection(
                collection_name="document_embeddings",
                dimension=768
            )
            
            # Create search index for documents
            await self.search_service.create_document_index("documents")
            
            logger.info("Hybrid search service initialized successfully")
            
        except Exception as e:
            logger.error(f"Failed to initialize hybrid search service: {e}")
            raise
    
    async def index_document(
        self,
        doc_id: str,
        title: str,
        content: str,
        user_id: str,
        document_id: Optional[str] = None,
        chunk_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        embedding: Optional[List[float]] = None
    ) -> bool:
        """Index document for both vector and keyword search"""
        
        try:
            # Generate embedding if not provided
            if embedding is None:
                embedding_result = await self.embedding_service.create_embedding(
                    text=f"{title} {content}",
                    use_cache=True
                )
                embedding = embedding_result.embedding
            
            # Prepare metadata
            full_metadata = {
                "title": title,
                "user_id": user_id,
                "document_id": document_id,
                "chunk_id": chunk_id,
                "indexed_at": datetime.now(timezone.utc).isoformat(),
                **(metadata or {})
            }
            
            # Index in vector database
            vector_success = await self.vector_service.store_embeddings(
                collection_name="document_embeddings",
                embeddings=[(doc_id, embedding, full_metadata)]
            )
            
            # Index in search database
            search_success = await self.search_service.index_document(
                doc_id=doc_id,
                title=title,
                content=content,
                user_id=user_id,
                document_id=document_id,
                chunk_id=chunk_id,
                metadata=metadata
            )
            
            success = vector_success and search_success
            
            if success:
                logger.debug(f"Successfully indexed document {doc_id} for hybrid search")
            else:
                logger.warning(f"Partial indexing failure for document {doc_id}")
            
            return success
            
        except Exception as e:
            logger.error(f"Failed to index document {doc_id} for hybrid search: {e}")
            return False
    
    async def search(
        self,
        query: str,
        user_id: Optional[str] = None,
        document_ids: Optional[List[str]] = None,
        content_types: Optional[List[str]] = None,
        tags: Optional[List[str]] = None,
        strategy: Optional[SearchStrategy] = None,
        top_k: Optional[int] = None,
        config_override: Optional[HybridSearchConfig] = None
    ) -> List[HybridSearchResult]:
        """Perform hybrid search combining vector and keyword search"""
        
        # Use provided config or default
        config = config_override or self.config
        if strategy:
            config.strategy = strategy
        if top_k:
            config.top_k = top_k
        
        try:
            if config.strategy == SearchStrategy.VECTOR_ONLY:
                return await self._vector_search_only(query, user_id, document_ids, config)
            
            elif config.strategy == SearchStrategy.KEYWORD_ONLY:
                return await self._keyword_search_only(query, user_id, document_ids, content_types, tags, config)
            
            elif config.strategy == SearchStrategy.HYBRID_WEIGHTED:
                return await self._hybrid_weighted_search(query, user_id, document_ids, content_types, tags, config)
            
            elif config.strategy == SearchStrategy.HYBRID_RRF:
                return await self._hybrid_rrf_search(query, user_id, document_ids, content_types, tags, config)
            
            elif config.strategy == SearchStrategy.ADAPTIVE:
                return await self._adaptive_search(query, user_id, document_ids, content_types, tags, config)
            
            else:
                raise ValidationError(f"Unknown search strategy: {config.strategy}")
                
        except Exception as e:
            logger.error(f"Hybrid search failed: {e}")
            return []
    
    async def _vector_search_only(
        self,
        query: str,
        user_id: Optional[str],
        document_ids: Optional[List[str]],
        config: HybridSearchConfig
    ) -> List[HybridSearchResult]:
        """Perform vector search only"""
        
        # Generate query embedding
        embedding_result = await self.embedding_service.create_embedding(query)
        query_vector = embedding_result.embedding
        
        # Build filter conditions
        filter_conditions = {}
        if user_id:
            filter_conditions["user_id"] = user_id
        if document_ids:
            filter_conditions["document_id"] = document_ids
        
        # Search vectors
        vector_results = await self.vector_service.search_similar(
            collection_name="document_embeddings",
            query_vector=query_vector,
            top_k=config.top_k,
            filter_conditions=filter_conditions
        )
        
        # Convert to hybrid search results
        results = []
        for i, result in enumerate(vector_results):
            if result.score >= config.similarity_threshold:
                hybrid_result = HybridSearchResult(
                    id=result.id,
                    document_id=result.metadata.get("document_id"),
                    chunk_id=result.metadata.get("chunk_id"),
                    title=result.metadata.get("title", ""),
                    content="",  # Vector search doesn't return full content
                    score=result.score,
                    vector_score=result.score,
                    rank=i + 1,
                    source="vector",
                    metadata=result.metadata
                )
                results.append(hybrid_result)
        
        return results
    
    async def _keyword_search_only(
        self,
        query: str,
        user_id: Optional[str],
        document_ids: Optional[List[str]],
        content_types: Optional[List[str]],
        tags: Optional[List[str]],
        config: HybridSearchConfig
    ) -> List[HybridSearchResult]:
        """Perform keyword search only"""
        
        # Search documents
        search_results = await self.search_service.search_documents(
            query=query,
            user_id=user_id,
            document_ids=document_ids,
            content_types=content_types,
            tags=tags,
            size=config.top_k,
            highlight=True
        )
        
        # Convert to hybrid search results
        results = []
        for i, result in enumerate(search_results):
            hybrid_result = HybridSearchResult(
                id=result.id,
                document_id=result.source.get("document_id"),
                chunk_id=result.source.get("chunk_id"),
                title=result.source.get("title", ""),
                content=result.source.get("content", ""),
                score=result.score / 10.0,  # Normalize Elasticsearch scores
                keyword_score=result.score,
                rank=i + 1,
                source="keyword",
                metadata=result.source.get("metadata", {}),
                highlights=result.highlights,
                created_at=self._parse_datetime(result.source.get("created_at"))
            )
            results.append(hybrid_result)
        
        return results
    
    async def _hybrid_weighted_search(
        self,
        query: str,
        user_id: Optional[str],
        document_ids: Optional[List[str]],
        content_types: Optional[List[str]],
        tags: Optional[List[str]],
        config: HybridSearchConfig
    ) -> List[HybridSearchResult]:
        """Perform weighted hybrid search"""
        
        # Run both searches concurrently
        vector_task = self._vector_search_only(query, user_id, document_ids, config)
        keyword_task = self._keyword_search_only(query, user_id, document_ids, content_types, tags, config)
        
        vector_results, keyword_results = await asyncio.gather(vector_task, keyword_task)
        
        # Combine and weight results
        combined_results = {}
        
        # Process vector results
        for result in vector_results:
            combined_results[result.id] = result
            combined_results[result.id].score = result.vector_score * config.vector_weight
        
        # Process keyword results and merge
        for result in keyword_results:
            if result.id in combined_results:
                # Merge results
                existing = combined_results[result.id]
                existing.score += (result.keyword_score / 10.0) * config.keyword_weight
                existing.keyword_score = result.keyword_score
                existing.content = result.content  # Use content from keyword search
                existing.highlights = result.highlights
                existing.source = "hybrid"
            else:
                # Add keyword-only result
                result.score = (result.keyword_score / 10.0) * config.keyword_weight
                combined_results[result.id] = result
        
        # Sort by combined score
        sorted_results = sorted(combined_results.values(), key=lambda x: x.score, reverse=True)
        
        # Update ranks
        for i, result in enumerate(sorted_results):
            result.rank = i + 1
        
        return sorted_results[:config.top_k]
    
    async def _hybrid_rrf_search(
        self,
        query: str,
        user_id: Optional[str],
        document_ids: Optional[List[str]],
        content_types: Optional[List[str]],
        tags: Optional[List[str]],
        config: HybridSearchConfig
    ) -> List[HybridSearchResult]:
        """Perform Reciprocal Rank Fusion hybrid search"""
        
        # Run both searches concurrently
        vector_task = self._vector_search_only(query, user_id, document_ids, config)
        keyword_task = self._keyword_search_only(query, user_id, document_ids, content_types, tags, config)
        
        vector_results, keyword_results = await asyncio.gather(vector_task, keyword_task)
        
        # Calculate RRF scores
        combined_results = {}
        
        # Process vector results
        for i, result in enumerate(vector_results):
            rrf_score = 1 / (config.rrf_k + i + 1)
            combined_results[result.id] = result
            combined_results[result.id].score = rrf_score
        
        # Process keyword results and merge
        for i, result in enumerate(keyword_results):
            rrf_score = 1 / (config.rrf_k + i + 1)
            
            if result.id in combined_results:
                # Merge RRF scores
                existing = combined_results[result.id]
                existing.score += rrf_score
                existing.keyword_score = result.keyword_score
                existing.content = result.content
                existing.highlights = result.highlights
                existing.source = "hybrid"
            else:
                # Add keyword-only result
                result.score = rrf_score
                combined_results[result.id] = result
        
        # Sort by RRF score
        sorted_results = sorted(combined_results.values(), key=lambda x: x.score, reverse=True)
        
        # Update ranks
        for i, result in enumerate(sorted_results):
            result.rank = i + 1
        
        return sorted_results[:config.top_k]
    
    async def _adaptive_search(
        self,
        query: str,
        user_id: Optional[str],
        document_ids: Optional[List[str]],
        content_types: Optional[List[str]],
        tags: Optional[List[str]],
        config: HybridSearchConfig
    ) -> List[HybridSearchResult]:
        """Adaptive search that chooses strategy based on query characteristics"""
        
        # Simple heuristics for strategy selection
        query_words = len(query.split())
        has_technical_terms = any(term in query.lower() for term in ['api', 'function', 'class', 'method', 'error'])
        has_korean = any('\uac00' <= char <= '\ud7af' for char in query)
        
        # Choose strategy based on query characteristics
        if query_words >= 10 or has_technical_terms:
            # Long queries or technical terms - prefer keyword search
            selected_strategy = SearchStrategy.KEYWORD_ONLY
        elif query_words <= 3 and not has_korean:
            # Short English queries - prefer vector search
            selected_strategy = SearchStrategy.VECTOR_ONLY
        else:
            # Mixed queries - use hybrid
            selected_strategy = SearchStrategy.HYBRID_WEIGHTED
        
        logger.debug(f"Adaptive search selected strategy: {selected_strategy.value} for query: '{query[:50]}...'")
        
        # Use selected strategy
        adaptive_config = HybridSearchConfig(**config.__dict__)
        adaptive_config.strategy = selected_strategy
        
        return await self.search(
            query=query,
            user_id=user_id,
            document_ids=document_ids,
            content_types=content_types,
            tags=tags,
            config_override=adaptive_config
        )
    
    async def delete_document(self, doc_id: str) -> bool:
        """Delete document from both vector and search databases"""
        
        try:
            # Delete from vector database
            vector_success = await self.vector_service.delete_embeddings(
                collection_name="document_embeddings",
                ids=[doc_id]
            )
            
            # Delete from search database
            search_success = await self.search_service.delete_document(doc_id)
            
            success = vector_success and search_success
            
            if success:
                logger.debug(f"Successfully deleted document {doc_id} from hybrid search")
            else:
                logger.warning(f"Partial deletion failure for document {doc_id}")
            
            return success
            
        except Exception as e:
            logger.error(f"Failed to delete document {doc_id} from hybrid search: {e}")
            return False
    
    async def delete_user_documents(self, user_id: str) -> Dict[str, Any]:
        """Delete all documents for a user from both databases"""
        
        try:
            # Delete from search database (which can filter by user_id)
            search_result = await self.search_service.delete_user_documents(user_id)
            
            # Vector database deletion would require querying first to get IDs
            # This is a simplified approach - in production, maintain a user-document mapping
            
            return {
                "deleted_from_search": search_result.get("deleted", 0),
                "deleted_from_vector": 0,  # Placeholder
                "user_id": user_id
            }
            
        except Exception as e:
            logger.error(f"Failed to delete user documents for {user_id}: {e}")
            return {"deleted_from_search": 0, "deleted_from_vector": 0}
    
    async def get_statistics(self) -> Dict[str, Any]:
        """Get hybrid search statistics"""
        
        try:
            # Get vector database stats
            vector_stats = await self.vector_service.get_collection_info("document_embeddings")
            
            # Get search database stats
            search_stats = await self.search_service.get_index_statistics("documents")
            
            return {
                "vector_database": vector_stats,
                "search_database": search_stats,
                "hybrid_search_config": self.config.__dict__,
                "timestamp": datetime.now(timezone.utc).isoformat()
            }
            
        except Exception as e:
            logger.error(f"Failed to get hybrid search statistics: {e}")
            return {}
    
    async def health_check(self) -> Dict[str, Any]:
        """Check health of hybrid search system"""
        
        health_status = {
            "hybrid_search": "healthy",
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
        
        try:
            # Check vector database health
            vector_health = await self.vector_service.health_check()
            health_status["vector_database"] = vector_health
            
            # Check search database health
            search_health = await self.search_service.health_check()
            health_status["search_database"] = search_health
            
            # Check embedding service health
            embedding_health = await self.embedding_service.health_check()
            health_status["embedding_service"] = embedding_health
            
            # Determine overall health
            all_healthy = all(
                any("healthy" in str(status).lower() for status in service.values() if isinstance(service, dict))
                if isinstance(service, dict) else "healthy" in str(service).lower()
                for service in [vector_health, search_health, embedding_health]
            )
            
            if not all_healthy:
                health_status["hybrid_search"] = "degraded"
            
        except Exception as e:
            health_status["hybrid_search"] = "unhealthy"
            health_status["error"] = str(e)
        
        return health_status
    
    def update_config(self, new_config: HybridSearchConfig):
        """Update hybrid search configuration"""
        self.config = new_config
        logger.info(f"Hybrid search configuration updated: {new_config}")
    
    def _parse_datetime(self, datetime_str: Optional[str]) -> Optional[datetime]:
        """Parse datetime string"""
        if not datetime_str:
            return None
        
        try:
            return datetime.fromisoformat(datetime_str.replace('Z', '+00:00'))
        except Exception:
            return None
    
    async def rerank_results(
        self,
        results: List[HybridSearchResult],
        query: str,
        user_id: Optional[str] = None
    ) -> List[HybridSearchResult]:
        """Rerank search results using additional signals"""
        
        if not results:
            return results
        
        try:
            # Apply reranking signals
            for result in results:
                boost_factor = 1.0
                
                # Boost recent content
                if self.config.boost_recent and result.created_at:
                    days_old = (datetime.now(timezone.utc) - result.created_at).days
                    if days_old < 7:
                        boost_factor *= 1.2
                    elif days_old < 30:
                        boost_factor *= 1.1
                
                # Boost user's own content
                if self.config.boost_user_content and user_id:
                    if result.metadata and result.metadata.get("user_id") == user_id:
                        boost_factor *= 1.15
                
                # Apply boost to score
                result.score *= boost_factor
            
            # Re-sort by adjusted scores
            results.sort(key=lambda x: x.score, reverse=True)
            
            # Update ranks
            for i, result in enumerate(results):
                result.rank = i + 1
            
            return results
            
        except Exception as e:
            logger.error(f"Reranking failed: {e}")
            return results
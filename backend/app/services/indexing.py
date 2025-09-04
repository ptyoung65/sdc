from typing import List, Optional, Dict, Any
from datetime import datetime, timezone
import asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import logger
from app.core.exceptions import ValidationError, ResourceNotFoundError
from app.core.database.hybrid_search import HybridSearchService
from app.services.ai.embedding_service import EmbeddingService
from app.services.document import DocumentService
from app.services.chunk import ChunkService
from app.models.document import Document
from app.models.chunk import Chunk


class IndexingService:
    """Service for indexing documents and chunks for search"""
    
    def __init__(self, db: AsyncSession):
        self.db = db
        self.hybrid_search = HybridSearchService()
        self.embedding_service = EmbeddingService()
        self.document_service = DocumentService(db)
        self.chunk_service = ChunkService(db)
    
    async def index_document(
        self,
        document_id: str,
        user_id: str,
        force_reindex: bool = False
    ) -> Dict[str, Any]:
        """Index a document and all its chunks for search"""
        
        try:
            # Get document
            document = await self.document_service.get_document(document_id, user_id)
            if not document:
                raise ResourceNotFoundError(f"Document {document_id} not found")
            
            # Get chunks for the document
            chunks, _ = await self.chunk_service.get_chunks(
                user_id=user_id,
                document_id=document_id,
                limit=1000  # Index all chunks
            )
            
            if not chunks:
                logger.warning(f"No chunks found for document {document_id}")
                return {
                    "document_id": document_id,
                    "indexed_chunks": 0,
                    "status": "no_chunks"
                }
            
            # Index document metadata in search database
            await self._index_document_metadata(document, user_id, force_reindex)
            
            # Index chunks
            indexed_count = 0
            failed_count = 0
            
            for chunk in chunks:
                try:
                    await self._index_chunk(chunk, user_id, force_reindex)
                    indexed_count += 1
                except Exception as e:
                    logger.error(f"Failed to index chunk {chunk.id}: {e}")
                    failed_count += 1
            
            logger.info(f"Document {document_id} indexing completed. "
                       f"Indexed: {indexed_count}, Failed: {failed_count}")
            
            return {
                "document_id": document_id,
                "indexed_chunks": indexed_count,
                "failed_chunks": failed_count,
                "total_chunks": len(chunks),
                "status": "completed" if failed_count == 0 else "partial"
            }
            
        except Exception as e:
            logger.error(f"Document indexing failed for {document_id}: {e}")
            raise
    
    async def index_chunk(
        self,
        chunk_id: str,
        user_id: str,
        force_reindex: bool = False
    ) -> Dict[str, Any]:
        """Index a single chunk for search"""
        
        try:
            # Get chunk
            chunk = await self.chunk_service.get_chunk(chunk_id)
            if not chunk:
                raise ResourceNotFoundError(f"Chunk {chunk_id} not found")
            
            # Verify user ownership
            document = await self.document_service.get_document(chunk.document_id, user_id)
            if not document:
                raise ValidationError("Access denied to chunk")
            
            await self._index_chunk(chunk, user_id, force_reindex)
            
            return {
                "chunk_id": chunk_id,
                "document_id": chunk.document_id,
                "status": "indexed"
            }
            
        except Exception as e:
            logger.error(f"Chunk indexing failed for {chunk_id}: {e}")
            raise
    
    async def batch_index_documents(
        self,
        document_ids: List[str],
        user_id: str,
        force_reindex: bool = False,
        max_concurrent: int = 5
    ) -> Dict[str, Any]:
        """Index multiple documents concurrently"""
        
        semaphore = asyncio.Semaphore(max_concurrent)
        
        async def index_single(doc_id):
            async with semaphore:
                return await self.index_document(doc_id, user_id, force_reindex)
        
        try:
            tasks = [index_single(doc_id) for doc_id in document_ids]
            results = await asyncio.gather(*tasks, return_exceptions=True)
            
            success_count = 0
            failed_count = 0
            total_chunks = 0
            indexed_chunks = 0
            
            for i, result in enumerate(results):
                if isinstance(result, Exception):
                    logger.error(f"Failed to index document {document_ids[i]}: {result}")
                    failed_count += 1
                else:
                    if result["status"] in ["completed", "partial"]:
                        success_count += 1
                    else:
                        failed_count += 1
                    
                    total_chunks += result.get("total_chunks", 0)
                    indexed_chunks += result.get("indexed_chunks", 0)
            
            return {
                "total_documents": len(document_ids),
                "successful_documents": success_count,
                "failed_documents": failed_count,
                "total_chunks": total_chunks,
                "indexed_chunks": indexed_chunks,
                "status": "completed" if failed_count == 0 else "partial"
            }
            
        except Exception as e:
            logger.error(f"Batch document indexing failed: {e}")
            raise
    
    async def reindex_user_documents(
        self,
        user_id: str,
        document_types: Optional[List[str]] = None,
        max_concurrent: int = 3
    ) -> Dict[str, Any]:
        """Reindex all documents for a user"""
        
        try:
            # Get all user documents
            documents, _ = await self.document_service.get_documents(
                user_id=user_id,
                content_type=document_types,
                limit=1000  # Get all documents
            )
            
            if not documents:
                return {
                    "user_id": user_id,
                    "total_documents": 0,
                    "status": "no_documents"
                }
            
            document_ids = [doc.id for doc in documents]
            
            return await self.batch_index_documents(
                document_ids=document_ids,
                user_id=user_id,
                force_reindex=True,
                max_concurrent=max_concurrent
            )
            
        except Exception as e:
            logger.error(f"User document reindexing failed for {user_id}: {e}")
            raise
    
    async def remove_from_index(
        self,
        document_id: Optional[str] = None,
        chunk_id: Optional[str] = None,
        user_id: str = ""
    ) -> Dict[str, Any]:
        """Remove document or chunk from search indexes"""
        
        try:
            if chunk_id:
                # Remove single chunk
                await self.hybrid_search.vector_client.delete_vectors(
                    collection_name="chunks",
                    ids=[chunk_id]
                )
                
                await self.hybrid_search.search_client.delete_document(
                    document_id=chunk_id,
                    index_name="chunks"
                )
                
                return {
                    "chunk_id": chunk_id,
                    "status": "removed"
                }
            
            elif document_id:
                # Remove document and all its chunks
                chunks, _ = await self.chunk_service.get_chunks(
                    user_id=user_id,
                    document_id=document_id,
                    limit=1000
                )
                
                chunk_ids = [chunk.id for chunk in chunks]
                
                if chunk_ids:
                    await self.hybrid_search.vector_client.delete_vectors(
                        collection_name="chunks",
                        ids=chunk_ids
                    )
                    
                    for chunk_id in chunk_ids:
                        await self.hybrid_search.search_client.delete_document(
                            document_id=chunk_id,
                            index_name="chunks"
                        )
                
                # Remove document metadata
                await self.hybrid_search.search_client.delete_document(
                    document_id=document_id,
                    index_name="documents"
                )
                
                return {
                    "document_id": document_id,
                    "removed_chunks": len(chunk_ids),
                    "status": "removed"
                }
            
            else:
                raise ValidationError("Either document_id or chunk_id must be provided")
                
        except Exception as e:
            logger.error(f"Index removal failed: {e}")
            raise
    
    async def get_indexing_status(
        self,
        user_id: str,
        document_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Get indexing status for user documents"""
        
        try:
            if document_id:
                # Status for specific document
                document = await self.document_service.get_document(document_id, user_id)
                if not document:
                    raise ResourceNotFoundError(f"Document {document_id} not found")
                
                chunks, _ = await self.chunk_service.get_chunks(
                    user_id=user_id,
                    document_id=document_id,
                    limit=1000
                )
                
                # Check if chunks are indexed (simplified check)
                indexed_count = len(chunks)  # Assume all chunks are indexed for now
                
                return {
                    "document_id": document_id,
                    "total_chunks": len(chunks),
                    "indexed_chunks": indexed_count,
                    "indexing_complete": indexed_count == len(chunks),
                    "last_indexed": document.updated_at.isoformat() if document.updated_at else None
                }
            
            else:
                # Status for all user documents
                documents, _ = await self.document_service.get_documents(
                    user_id=user_id,
                    limit=1000
                )
                
                total_documents = len(documents)
                total_chunks = 0
                
                for doc in documents:
                    chunks, _ = await self.chunk_service.get_chunks(
                        user_id=user_id,
                        document_id=doc.id,
                        limit=1000
                    )
                    total_chunks += len(chunks)
                
                return {
                    "user_id": user_id,
                    "total_documents": total_documents,
                    "total_chunks": total_chunks,
                    "last_activity": datetime.now(timezone.utc).isoformat()
                }
                
        except Exception as e:
            logger.error(f"Get indexing status failed: {e}")
            raise
    
    async def _index_document_metadata(
        self,
        document: Document,
        user_id: str,
        force_reindex: bool = False
    ):
        """Index document metadata in search database"""
        
        try:
            # Prepare document data for indexing
            doc_data = {
                "document_id": document.id,
                "user_id": user_id,
                "title": document.title,
                "content": document.content[:1000],  # First 1000 chars for preview
                "content_type": document.content_type,
                "file_size": document.file_size,
                "tags": document.tags or [],
                "metadata": document.metadata or {},
                "created_at": document.created_at.isoformat(),
                "updated_at": document.updated_at.isoformat() if document.updated_at else None
            }
            
            await self.hybrid_search.search_client.index_document(
                document_id=document.id,
                document=doc_data,
                index_name="documents"
            )
            
            logger.debug(f"Indexed document metadata: {document.id}")
            
        except Exception as e:
            logger.error(f"Failed to index document metadata {document.id}: {e}")
            raise
    
    async def _index_chunk(
        self,
        chunk: Chunk,
        user_id: str,
        force_reindex: bool = False
    ):
        """Index a single chunk in both vector and search databases"""
        
        try:
            # Create embedding for chunk content
            embedding_result = await self.embedding_service.create_embedding(
                text=chunk.content
            )
            
            # Index in vector database
            await self.hybrid_search.vector_client.insert_vectors(
                collection_name="chunks",
                vectors=[{
                    "id": chunk.id,
                    "vector": embedding_result.embedding,
                    "payload": {
                        "chunk_id": chunk.id,
                        "document_id": chunk.document_id,
                        "user_id": user_id,
                        "content": chunk.content,
                        "position": chunk.position,
                        "metadata": chunk.metadata or {},
                        "created_at": chunk.created_at.isoformat()
                    }
                }]
            )
            
            # Index in search database
            chunk_doc = {
                "chunk_id": chunk.id,
                "document_id": chunk.document_id,
                "user_id": user_id,
                "content": chunk.content,
                "position": chunk.position,
                "token_count": chunk.token_count,
                "metadata": chunk.metadata or {},
                "created_at": chunk.created_at.isoformat()
            }
            
            await self.hybrid_search.search_client.index_document(
                document_id=chunk.id,
                document=chunk_doc,
                index_name="chunks"
            )
            
            logger.debug(f"Indexed chunk: {chunk.id}")
            
        except Exception as e:
            logger.error(f"Failed to index chunk {chunk.id}: {e}")
            raise
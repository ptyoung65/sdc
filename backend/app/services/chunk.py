from typing import Optional, List, Dict, Any
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_, or_, desc
from sqlalchemy.orm import selectinload

from app.core.exceptions import (
    ResourceNotFoundError,
    InsufficientPermissionsError,
    ValidationError
)
from app.models.chunk import Chunk
from app.models.document import Document
from app.schemas.chunk import ChunkUpdate, ChunkSearchRequest
from app.schemas.common import PaginationMeta
from app.core.logging import logger, audit_logger


class ChunkService:
    """Chunk management service for document segments"""
    
    def __init__(self, db: AsyncSession):
        self.db = db
    
    async def get_chunk_by_id(
        self, 
        chunk_id: str,
        user_id: Optional[str] = None
    ) -> Optional[Chunk]:
        """Get chunk by ID with user access check"""
        stmt = select(Chunk).options(
            selectinload(Chunk.document)
        ).where(
            Chunk.id == chunk_id,
            Chunk.deleted_at.is_(None)
        )
        
        if user_id:
            stmt = stmt.where(Chunk.user_id == user_id)
        
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()
    
    async def get_chunks_by_document(
        self,
        document_id: str,
        user_id: str,
        page: int = 1,
        limit: int = 20
    ) -> tuple[List[Chunk], PaginationMeta]:
        """Get chunks from a specific document"""
        
        # Verify user access to document
        document = await self._get_document_by_id(document_id, user_id)
        if not document:
            raise ResourceNotFoundError("Document", document_id)
        
        stmt = select(Chunk).where(
            and_(
                Chunk.document_id == document_id,
                Chunk.deleted_at.is_(None)
            )
        ).order_by(Chunk.chunk_index)
        
        # Get total count
        count_stmt = select(func.count()).select_from(stmt.subquery())
        total_result = await self.db.execute(count_stmt)
        total = total_result.scalar() or 0
        
        # Apply pagination
        offset = (page - 1) * limit
        stmt = stmt.offset(offset).limit(limit)
        
        result = await self.db.execute(stmt)
        chunks = result.scalars().all()
        
        pagination = PaginationMeta.create(
            total=total,
            page=page,
            limit=limit
        )
        
        return list(chunks), pagination
    
    async def search_chunks(
        self,
        user_id: str,
        search_params: ChunkSearchRequest,
        page: int = 1,
        limit: int = 20
    ) -> tuple[List[Chunk], PaginationMeta]:
        """Search chunks with various filters"""
        
        stmt = select(Chunk).join(Document).where(
            and_(
                Chunk.user_id == user_id,
                Chunk.deleted_at.is_(None),
                Document.deleted_at.is_(None)
            )
        )
        
        # Apply search filters
        if search_params.query:
            search_term = f"%{search_params.query.lower()}%"
            stmt = stmt.where(
                func.lower(Chunk.content).like(search_term)
            )
        
        if search_params.document_id:
            stmt = stmt.where(Chunk.document_id == search_params.document_id)
        
        if search_params.min_length:
            stmt = stmt.where(func.length(Chunk.content) >= search_params.min_length)
        
        if search_params.max_length:
            stmt = stmt.where(func.length(Chunk.content) <= search_params.max_length)
        
        if search_params.has_embeddings is not None:
            if search_params.has_embeddings:
                stmt = stmt.where(Chunk.embedding_vector.is_not(None))
            else:
                stmt = stmt.where(Chunk.embedding_vector.is_(None))
        
        # Get total count
        count_stmt = select(func.count()).select_from(stmt.subquery())
        total_result = await self.db.execute(count_stmt)
        total = total_result.scalar() or 0
        
        # Apply pagination and ordering
        offset = (page - 1) * limit
        stmt = (
            stmt
            .order_by(desc(Chunk.updated_at))
            .offset(offset)
            .limit(limit)
        )
        
        result = await self.db.execute(stmt)
        chunks = result.scalars().all()
        
        pagination = PaginationMeta.create(
            total=total,
            page=page,
            limit=limit
        )
        
        return list(chunks), pagination
    
    async def update_chunk(
        self,
        chunk_id: str,
        updates: ChunkUpdate,
        user_id: str
    ) -> Chunk:
        """Update chunk content or metadata"""
        chunk = await self.get_chunk_by_id(chunk_id, user_id)
        if not chunk:
            raise ResourceNotFoundError("Chunk", chunk_id)
        
        # Update fields
        update_data = updates.model_dump(exclude_unset=True)
        chunk.update_from_dict(update_data)
        chunk.updated_by = user_id
        
        # If content changed, clear embeddings to trigger re-processing
        if 'content' in update_data:
            chunk.embedding_vector = None
            chunk.embedding_model = None
            chunk.embedding_created_at = None
        
        await self.db.commit()
        await self.db.refresh(chunk)
        
        audit_logger.log_user_action(
            user_id=user_id,
            action="update_chunk",
            resource="chunk",
            resource_id=chunk_id,
            details=update_data
        )
        
        return chunk
    
    async def delete_chunk(
        self,
        chunk_id: str,
        user_id: str,
        soft_delete: bool = True
    ) -> bool:
        """Delete chunk"""
        chunk = await self.get_chunk_by_id(chunk_id, user_id)
        if not chunk:
            raise ResourceNotFoundError("Chunk", chunk_id)
        
        if soft_delete:
            chunk.soft_delete()
            chunk.updated_by = user_id
        else:
            await self.db.delete(chunk)
        
        await self.db.commit()
        
        audit_logger.log_user_action(
            user_id=user_id,
            action="delete_chunk",
            resource="chunk",
            resource_id=chunk_id,
            details={"soft_delete": soft_delete}
        )
        
        return True
    
    async def create_embeddings(
        self,
        chunk_id: str,
        user_id: str,
        embedding_model: str = "mock-embedding-model"
    ) -> Chunk:
        """Create embeddings for chunk content"""
        chunk = await self.get_chunk_by_id(chunk_id, user_id)
        if not chunk:
            raise ResourceNotFoundError("Chunk", chunk_id)
        
        if not chunk.content:
            raise ValidationError("청크에 임베딩할 콘텐츠가 없습니다")
        
        # Mock embedding generation (in practice, use actual embedding models)
        mock_embedding = await self._generate_mock_embedding(chunk.content)
        
        # Update chunk with embedding
        chunk.embedding_vector = mock_embedding
        chunk.embedding_model = embedding_model
        chunk.embedding_created_at = datetime.now(timezone.utc)
        
        await self.db.commit()
        await self.db.refresh(chunk)
        
        audit_logger.log_user_action(
            user_id=user_id,
            action="create_chunk_embedding",
            resource="chunk",
            resource_id=chunk_id,
            details={
                "embedding_model": embedding_model,
                "content_length": len(chunk.content)
            }
        )
        
        return chunk
    
    async def similarity_search(
        self,
        user_id: str,
        query_text: str,
        limit: int = 10,
        document_id: Optional[str] = None,
        similarity_threshold: float = 0.5
    ) -> List[Chunk]:
        """Perform similarity search using embeddings"""
        
        # Generate embedding for query
        query_embedding = await self._generate_mock_embedding(query_text)
        
        # In a real implementation, this would use vector similarity functions
        # For now, we'll use simple text matching as a fallback
        stmt = select(Chunk).join(Document).where(
            and_(
                Chunk.user_id == user_id,
                Chunk.deleted_at.is_(None),
                Document.deleted_at.is_(None),
                Chunk.embedding_vector.is_not(None),
                func.lower(Chunk.content).like(f"%{query_text.lower()}%")
            )
        )
        
        if document_id:
            stmt = stmt.where(Chunk.document_id == document_id)
        
        stmt = stmt.order_by(desc(Chunk.updated_at)).limit(limit)
        
        result = await self.db.execute(stmt)
        chunks = result.scalars().all()
        
        # Mock similarity scoring
        for chunk in chunks:
            chunk._similarity_score = 0.8  # Mock score
        
        return chunks
    
    async def get_chunk_context(
        self,
        chunk_id: str,
        user_id: str,
        context_size: int = 2
    ) -> List[Chunk]:
        """Get surrounding chunks for context"""
        chunk = await self.get_chunk_by_id(chunk_id, user_id)
        if not chunk:
            raise ResourceNotFoundError("Chunk", chunk_id)
        
        # Get surrounding chunks from the same document
        stmt = select(Chunk).where(
            and_(
                Chunk.document_id == chunk.document_id,
                Chunk.deleted_at.is_(None),
                Chunk.chunk_index >= chunk.chunk_index - context_size,
                Chunk.chunk_index <= chunk.chunk_index + context_size
            )
        ).order_by(Chunk.chunk_index)
        
        result = await self.db.execute(stmt)
        return result.scalars().all()
    
    async def get_chunk_statistics(
        self,
        user_id: str,
        document_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Get chunk statistics"""
        
        stmt = select(Chunk).join(Document).where(
            and_(
                Chunk.user_id == user_id,
                Chunk.deleted_at.is_(None),
                Document.deleted_at.is_(None)
            )
        )
        
        if document_id:
            stmt = stmt.where(Chunk.document_id == document_id)
        
        # Total chunks
        total_stmt = select(func.count()).select_from(stmt.subquery())
        total_result = await self.db.execute(total_stmt)
        total_chunks = total_result.scalar() or 0
        
        # Chunks with embeddings
        embedded_stmt = select(func.count()).select_from(
            stmt.where(Chunk.embedding_vector.is_not(None)).subquery()
        )
        embedded_result = await self.db.execute(embedded_stmt)
        embedded_chunks = embedded_result.scalar() or 0
        
        # Average chunk length
        avg_length_stmt = select(func.avg(func.length(Chunk.content))).select_from(
            stmt.subquery()
        )
        avg_length_result = await self.db.execute(avg_length_stmt)
        avg_chunk_length = avg_length_result.scalar() or 0
        
        return {
            "total_chunks": total_chunks,
            "embedded_chunks": embedded_chunks,
            "pending_embeddings": total_chunks - embedded_chunks,
            "average_chunk_length": round(float(avg_chunk_length), 1)
        }
    
    async def batch_create_embeddings(
        self,
        user_id: str,
        document_id: Optional[str] = None,
        limit: int = 100
    ) -> Dict[str, Any]:
        """Create embeddings for multiple chunks in batch"""
        
        stmt = select(Chunk).join(Document).where(
            and_(
                Chunk.user_id == user_id,
                Chunk.deleted_at.is_(None),
                Document.deleted_at.is_(None),
                Chunk.embedding_vector.is_(None),
                Chunk.content.is_not(None)
            )
        ).limit(limit)
        
        if document_id:
            stmt = stmt.where(Chunk.document_id == document_id)
        
        result = await self.db.execute(stmt)
        chunks = result.scalars().all()
        
        processed_count = 0
        failed_count = 0
        
        for chunk in chunks:
            try:
                await self.create_embeddings(chunk.id, user_id)
                processed_count += 1
            except Exception as e:
                logger.error(f"Failed to create embedding for chunk {chunk.id}: {e}")
                failed_count += 1
        
        audit_logger.log_user_action(
            user_id=user_id,
            action="batch_create_embeddings",
            details={
                "processed_count": processed_count,
                "failed_count": failed_count,
                "document_id": document_id
            }
        )
        
        return {
            "processed_count": processed_count,
            "failed_count": failed_count,
            "total_requested": len(chunks)
        }
    
    # Helper methods
    async def _get_document_by_id(
        self, 
        document_id: str, 
        user_id: str
    ) -> Optional[Document]:
        """Get document by ID with user access check"""
        stmt = select(Document).where(
            and_(
                Document.id == document_id,
                Document.user_id == user_id,
                Document.deleted_at.is_(None)
            )
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()
    
    async def _generate_mock_embedding(self, text: str) -> List[float]:
        """Generate mock embedding vector for development"""
        # In practice, use actual embedding models like:
        # - OpenAI embeddings
        # - Sentence transformers
        # - KURE-v1 (Korean embedding model as specified in webconfig.md)
        
        # Simple hash-based mock embedding
        import hashlib
        hash_obj = hashlib.md5(text.encode())
        hash_bytes = hash_obj.digest()
        
        # Convert to normalized float vector (768 dimensions like many models)
        embedding = []
        for i in range(0, min(len(hash_bytes), 16)):  # Use first 16 bytes
            for j in range(4):  # Create 4 values per byte
                val = ((hash_bytes[i] >> (j * 2)) & 0x3) / 3.0  # Normalize to [0,1]
                embedding.append(val - 0.5)  # Center around 0
        
        # Pad or truncate to 768 dimensions
        while len(embedding) < 768:
            embedding.append(0.0)
        
        return embedding[:768]
from typing import Optional, List, Dict, Any, BinaryIO
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import mimetypes
import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_, or_, desc
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.core.exceptions import (
    ResourceNotFoundError,
    ValidationError,
    InsufficientPermissionsError
)
from app.models.document import Document
from app.models.chunk import Chunk
from app.models.user import User
from app.schemas.document import DocumentUpdate, DocumentSearchRequest
from app.schemas.common import PaginationMeta
from app.core.logging import logger, audit_logger


class DocumentService:
    """Document management service"""
    
    def __init__(self, db: AsyncSession):
        self.db = db
        self.upload_dir = Path(settings.UPLOAD_DIR)
        self.upload_dir.mkdir(parents=True, exist_ok=True)
    
    async def get_document_by_id(
        self, 
        document_id: str,
        user_id: Optional[str] = None
    ) -> Optional[Document]:
        """Get document by ID with user access check"""
        stmt = select(Document).options(
            selectinload(Document.chunks)
        ).where(
            Document.id == document_id,
            Document.deleted_at.is_(None)
        )
        
        if user_id:
            stmt = stmt.where(Document.user_id == user_id)
        
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()
    
    async def get_documents(
        self,
        user_id: str,
        page: int = 1,
        limit: int = 20,
        search_params: Optional[DocumentSearchRequest] = None
    ) -> tuple[List[Document], PaginationMeta]:
        """Get paginated list of user documents"""
        
        stmt = select(Document).where(
            and_(
                Document.user_id == user_id,
                Document.deleted_at.is_(None)
            )
        )
        
        # Apply search filters
        if search_params:
            if search_params.query:
                search_term = f"%{search_params.query.lower()}%"
                stmt = stmt.where(
                    or_(
                        func.lower(Document.filename).like(search_term),
                        func.lower(Document.title).like(search_term),
                        func.lower(Document.description).like(search_term)
                    )
                )
            
            if search_params.content_type:
                stmt = stmt.where(Document.content_type == search_params.content_type)
            
            if search_params.min_size:
                stmt = stmt.where(Document.file_size >= search_params.min_size)
            
            if search_params.max_size:
                stmt = stmt.where(Document.file_size <= search_params.max_size)
            
            if search_params.is_processed is not None:
                stmt = stmt.where(Document.is_processed == search_params.is_processed)
            
            if search_params.tags:
                for tag in search_params.tags:
                    stmt = stmt.where(Document.tags.op('?')(tag))
            
            if search_params.created_after:
                stmt = stmt.where(Document.created_at >= search_params.created_after)
            
            if search_params.created_before:
                stmt = stmt.where(Document.created_at <= search_params.created_before)
        
        # Get total count
        count_stmt = select(func.count()).select_from(stmt.subquery())
        total_result = await self.db.execute(count_stmt)
        total = total_result.scalar() or 0
        
        # Apply pagination and ordering
        offset = (page - 1) * limit
        stmt = stmt.order_by(desc(Document.created_at)).offset(offset).limit(limit)
        
        result = await self.db.execute(stmt)
        documents = result.scalars().all()
        
        pagination = PaginationMeta.create(
            total=total,
            page=page,
            limit=limit
        )
        
        return list(documents), pagination
    
    async def upload_document(
        self,
        user_id: str,
        file: BinaryIO,
        filename: str,
        content_type: Optional[str] = None,
        title: Optional[str] = None,
        description: Optional[str] = None,
        tags: Optional[List[str]] = None
    ) -> Document:
        """Upload and store document"""
        
        # Check user document limits
        user = await self._get_user_by_id(user_id)
        if not user:
            raise ResourceNotFoundError("User", user_id)
        
        user_doc_count = await self._get_user_document_count(user_id)
        if user_doc_count >= user.max_documents:
            raise ValidationError(f"사용자 문서 한도에 도달했습니다 ({user.max_documents}개)")
        
        # Read file content
        file_content = file.read()
        file_size = len(file_content)
        
        # Check file size limit
        max_size_bytes = user.max_file_size_mb * 1024 * 1024
        if file_size > max_size_bytes:
            raise ValidationError(f"파일 크기가 한도를 초과합니다 ({user.max_file_size_mb}MB)")
        
        # Generate file hash
        file_hash = hashlib.sha256(file_content).hexdigest()
        
        # Check for duplicate files
        existing_doc = await self._get_document_by_hash(user_id, file_hash)
        if existing_doc:
            raise ValidationError("동일한 파일이 이미 업로드되어 있습니다")
        
        # Determine content type
        if not content_type:
            content_type, _ = mimetypes.guess_type(filename)
            content_type = content_type or "application/octet-stream"
        
        # Generate unique file path
        file_id = str(uuid.uuid4())
        file_extension = Path(filename).suffix
        stored_filename = f"{file_id}{file_extension}"
        file_path = self.upload_dir / stored_filename
        
        # Save file to disk
        try:
            with open(file_path, "wb") as f:
                f.write(file_content)
        except Exception as e:
            logger.error(f"Failed to save file {filename}: {e}")
            raise ValidationError("파일 저장 중 오류가 발생했습니다")
        
        # Create document record
        document = Document(
            user_id=user_id,
            filename=filename,
            title=title or filename,
            description=description,
            content_type=content_type,
            file_size=file_size,
            file_path=str(file_path),
            file_hash=file_hash,
            tags=tags or [],
            metadata={
                "original_filename": filename,
                "upload_timestamp": datetime.now(timezone.utc).isoformat()
            },
            created_by=user_id
        )
        
        self.db.add(document)
        await self.db.commit()
        await self.db.refresh(document)
        
        audit_logger.log_user_action(
            user_id=user_id,
            action="upload_document",
            resource="document",
            resource_id=document.id,
            details={
                "filename": filename,
                "file_size": file_size,
                "content_type": content_type
            }
        )
        
        # Queue document for processing (in a real implementation)
        await self._queue_document_processing(document)
        
        return document
    
    async def update_document(
        self,
        document_id: str,
        updates: DocumentUpdate,
        user_id: str
    ) -> Document:
        """Update document metadata"""
        document = await self.get_document_by_id(document_id, user_id)
        if not document:
            raise ResourceNotFoundError("Document", document_id)
        
        # Update fields
        update_data = updates.model_dump(exclude_unset=True)
        document.update_from_dict(update_data)
        document.updated_by = user_id
        
        await self.db.commit()
        await self.db.refresh(document)
        
        audit_logger.log_user_action(
            user_id=user_id,
            action="update_document",
            resource="document",
            resource_id=document_id,
            details=update_data
        )
        
        return document
    
    async def delete_document(
        self,
        document_id: str,
        user_id: str,
        soft_delete: bool = True
    ) -> bool:
        """Delete document and associated file"""
        document = await self.get_document_by_id(document_id, user_id)
        if not document:
            raise ResourceNotFoundError("Document", document_id)
        
        if soft_delete:
            document.soft_delete()
            document.updated_by = user_id
        else:
            # Delete physical file
            try:
                file_path = Path(document.file_path)
                if file_path.exists():
                    file_path.unlink()
            except Exception as e:
                logger.warning(f"Failed to delete file {document.file_path}: {e}")
            
            await self.db.delete(document)
        
        await self.db.commit()
        
        audit_logger.log_user_action(
            user_id=user_id,
            action="delete_document",
            resource="document",
            resource_id=document_id,
            details={"soft_delete": soft_delete}
        )
        
        return True
    
    async def get_document_content(
        self,
        document_id: str,
        user_id: str
    ) -> bytes:
        """Get document file content"""
        document = await self.get_document_by_id(document_id, user_id)
        if not document:
            raise ResourceNotFoundError("Document", document_id)
        
        try:
            with open(document.file_path, "rb") as f:
                return f.read()
        except FileNotFoundError:
            logger.error(f"File not found for document {document_id}: {document.file_path}")
            raise ResourceNotFoundError("File", document.file_path)
        except Exception as e:
            logger.error(f"Error reading file for document {document_id}: {e}")
            raise ValidationError("파일을 읽을 수 없습니다")
    
    async def process_document(
        self,
        document_id: str,
        user_id: str
    ) -> Document:
        """Process document for search indexing"""
        document = await self.get_document_by_id(document_id, user_id)
        if not document:
            raise ResourceNotFoundError("Document", document_id)
        
        if document.is_processed:
            return document
        
        try:
            # Mark as processing
            document.processing_status = "processing"
            document.processing_started_at = datetime.now(timezone.utc)
            await self.db.commit()
            
            # Extract text content (mock implementation)
            content = await self._extract_text_content(document)
            
            # Create chunks (mock implementation)
            chunks = await self._create_document_chunks(document, content)
            
            # Update document status
            document.processing_status = "completed"
            document.processing_completed_at = datetime.now(timezone.utc)
            document.is_processed = True
            document.chunk_count = len(chunks)
            
            await self.db.commit()
            await self.db.refresh(document)
            
            audit_logger.log_user_action(
                user_id=user_id,
                action="process_document",
                resource="document",
                resource_id=document_id,
                details={"chunk_count": len(chunks)}
            )
            
            return document
            
        except Exception as e:
            # Mark as failed
            document.processing_status = "failed"
            document.processing_error = str(e)
            await self.db.commit()
            
            logger.error(f"Document processing failed for {document_id}: {e}")
            raise ValidationError("문서 처리 중 오류가 발생했습니다")
    
    async def search_documents_by_content(
        self,
        user_id: str,
        query: str,
        limit: int = 50
    ) -> List[Document]:
        """Search documents by content (through chunks)"""
        
        # This would use vector search in a real implementation
        stmt = (
            select(Document)
            .join(Chunk)
            .where(
                and_(
                    Document.user_id == user_id,
                    Document.deleted_at.is_(None),
                    func.lower(Chunk.content).like(f"%{query.lower()}%")
                )
            )
            .distinct()
            .order_by(desc(Document.created_at))
            .limit(limit)
        )
        
        result = await self.db.execute(stmt)
        return result.scalars().all()
    
    async def get_document_statistics(self, user_id: str) -> Dict[str, Any]:
        """Get document statistics for user"""
        
        # Total documents
        total_stmt = select(func.count(Document.id)).where(
            and_(
                Document.user_id == user_id,
                Document.deleted_at.is_(None)
            )
        )
        total_result = await self.db.execute(total_stmt)
        total_documents = total_result.scalar() or 0
        
        # Processed documents
        processed_stmt = select(func.count(Document.id)).where(
            and_(
                Document.user_id == user_id,
                Document.deleted_at.is_(None),
                Document.is_processed == True
            )
        )
        processed_result = await self.db.execute(processed_stmt)
        processed_documents = processed_result.scalar() or 0
        
        # Total file size
        size_stmt = select(func.sum(Document.file_size)).where(
            and_(
                Document.user_id == user_id,
                Document.deleted_at.is_(None)
            )
        )
        size_result = await self.db.execute(size_stmt)
        total_size_bytes = size_result.scalar() or 0
        total_size_mb = round(total_size_bytes / (1024 * 1024), 2)
        
        # Most common content types
        content_types_stmt = (
            select(
                Document.content_type,
                func.count(Document.id).label('count')
            )
            .where(
                and_(
                    Document.user_id == user_id,
                    Document.deleted_at.is_(None)
                )
            )
            .group_by(Document.content_type)
            .order_by(desc('count'))
            .limit(5)
        )
        content_types_result = await self.db.execute(content_types_stmt)
        content_types = [
            {"type": row.content_type, "count": row.count}
            for row in content_types_result
        ]
        
        return {
            "total_documents": total_documents,
            "processed_documents": processed_documents,
            "pending_documents": total_documents - processed_documents,
            "total_size_mb": total_size_mb,
            "content_types": content_types
        }
    
    # Helper methods
    async def _get_user_by_id(self, user_id: str) -> Optional[User]:
        """Get user by ID"""
        stmt = select(User).where(
            User.id == user_id,
            User.deleted_at.is_(None)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()
    
    async def _get_user_document_count(self, user_id: str) -> int:
        """Get user's document count"""
        stmt = select(func.count(Document.id)).where(
            and_(
                Document.user_id == user_id,
                Document.deleted_at.is_(None)
            )
        )
        result = await self.db.execute(stmt)
        return result.scalar() or 0
    
    async def _get_document_by_hash(
        self, 
        user_id: str, 
        file_hash: str
    ) -> Optional[Document]:
        """Get document by file hash"""
        stmt = select(Document).where(
            and_(
                Document.user_id == user_id,
                Document.file_hash == file_hash,
                Document.deleted_at.is_(None)
            )
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()
    
    async def _extract_text_content(self, document: Document) -> str:
        """Extract text content from document (mock implementation)"""
        # In a real implementation, this would use libraries like:
        # - PyPDF2 or pdfplumber for PDF files
        # - python-docx for Word documents
        # - BeautifulSoup for HTML files
        # - etc.
        
        if document.content_type == "text/plain":
            try:
                with open(document.file_path, "r", encoding="utf-8") as f:
                    return f.read()
            except Exception:
                return f"Mock text content for {document.filename}"
        else:
            return f"Mock extracted content from {document.filename} ({document.content_type})"
    
    async def _create_document_chunks(
        self, 
        document: Document, 
        content: str
    ) -> List[Chunk]:
        """Create searchable chunks from document content"""
        # Simple chunking strategy (in practice, use more sophisticated methods)
        chunk_size = 1000
        overlap = 100
        chunks = []
        
        for i in range(0, len(content), chunk_size - overlap):
            chunk_content = content[i:i + chunk_size]
            
            if chunk_content.strip():
                chunk = Chunk(
                    document_id=document.id,
                    user_id=document.user_id,
                    content=chunk_content.strip(),
                    chunk_index=len(chunks),
                    metadata={
                        "start_index": i,
                        "end_index": min(i + chunk_size, len(content)),
                        "chunk_size": len(chunk_content)
                    },
                    created_by=document.user_id
                )
                
                self.db.add(chunk)
                chunks.append(chunk)
        
        await self.db.commit()
        return chunks
    
    async def _queue_document_processing(self, document: Document):
        """Queue document for background processing"""
        # In a real implementation, this would use a task queue like Celery
        logger.info(f"Document {document.id} queued for processing")
        
        # For now, just mark it as queued
        document.processing_status = "queued"
        await self.db.commit()
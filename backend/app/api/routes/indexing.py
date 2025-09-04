from typing import Optional, List, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel, Field

from app.core.database import get_db
from app.core.exceptions import ValidationError, ResourceNotFoundError
from app.core.logging import logger
from app.models.user import User
from app.api.dependencies import get_current_active_user
from app.services.indexing import IndexingService

router = APIRouter()


class IndexDocumentRequest(BaseModel):
    document_id: str = Field(..., description="Document ID to index")
    force_reindex: bool = Field(False, description="Force reindexing even if already indexed")


class IndexChunkRequest(BaseModel):
    chunk_id: str = Field(..., description="Chunk ID to index")
    force_reindex: bool = Field(False, description="Force reindexing even if already indexed")


class BatchIndexRequest(BaseModel):
    document_ids: List[str] = Field(..., min_items=1, description="List of document IDs to index")
    force_reindex: bool = Field(False, description="Force reindexing even if already indexed")
    max_concurrent: int = Field(5, ge=1, le=20, description="Maximum concurrent indexing operations")


class ReindexUserRequest(BaseModel):
    document_types: Optional[List[str]] = Field(None, description="Filter by document types")
    max_concurrent: int = Field(3, ge=1, le=10, description="Maximum concurrent indexing operations")


class RemoveFromIndexRequest(BaseModel):
    document_id: Optional[str] = Field(None, description="Document ID to remove from index")
    chunk_id: Optional[str] = Field(None, description="Chunk ID to remove from index")


@router.post("/document")
async def index_document(
    request: IndexDocumentRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Index a single document for search"""
    try:
        indexing_service = IndexingService(db)
        
        # For large documents, run indexing in background
        def run_indexing():
            import asyncio
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                result = loop.run_until_complete(
                    indexing_service.index_document(
                        document_id=request.document_id,
                        user_id=current_user.id,
                        force_reindex=request.force_reindex
                    )
                )
                logger.info(f"Background indexing completed for document {request.document_id}: {result}")
            except Exception as e:
                logger.error(f"Background indexing failed for document {request.document_id}: {e}")
            finally:
                loop.close()
        
        background_tasks.add_task(run_indexing)
        
        return {
            "success": True,
            "message": "문서 인덱싱이 백그라운드에서 시작되었습니다",
            "data": {
                "document_id": request.document_id,
                "force_reindex": request.force_reindex,
                "status": "queued"
            }
        }
        
    except ValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e)
        )
    except ResourceNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Index document error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="문서 인덱싱 중 오류가 발생했습니다"
        )


@router.post("/chunk")
async def index_chunk(
    request: IndexChunkRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Index a single chunk for search"""
    try:
        indexing_service = IndexingService(db)
        
        result = await indexing_service.index_chunk(
            chunk_id=request.chunk_id,
            user_id=current_user.id,
            force_reindex=request.force_reindex
        )
        
        return {
            "success": True,
            "message": "청크 인덱싱이 완료되었습니다",
            "data": result
        }
        
    except ValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e)
        )
    except ResourceNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Index chunk error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="청크 인덱싱 중 오류가 발생했습니다"
        )


@router.post("/batch")
async def batch_index_documents(
    request: BatchIndexRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Index multiple documents concurrently"""
    try:
        indexing_service = IndexingService(db)
        
        # Run batch indexing in background
        def run_batch_indexing():
            import asyncio
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                result = loop.run_until_complete(
                    indexing_service.batch_index_documents(
                        document_ids=request.document_ids,
                        user_id=current_user.id,
                        force_reindex=request.force_reindex,
                        max_concurrent=request.max_concurrent
                    )
                )
                logger.info(f"Batch indexing completed: {result}")
            except Exception as e:
                logger.error(f"Batch indexing failed: {e}")
            finally:
                loop.close()
        
        background_tasks.add_task(run_batch_indexing)
        
        return {
            "success": True,
            "message": f"{len(request.document_ids)}개 문서의 배치 인덱싱이 백그라운드에서 시작되었습니다",
            "data": {
                "document_count": len(request.document_ids),
                "force_reindex": request.force_reindex,
                "max_concurrent": request.max_concurrent,
                "status": "queued"
            }
        }
        
    except ValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Batch index error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="배치 인덱싱 중 오류가 발생했습니다"
        )


@router.post("/reindex")
async def reindex_user_documents(
    request: ReindexUserRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Reindex all documents for the current user"""
    try:
        indexing_service = IndexingService(db)
        
        # Run reindexing in background
        def run_reindexing():
            import asyncio
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                result = loop.run_until_complete(
                    indexing_service.reindex_user_documents(
                        user_id=current_user.id,
                        document_types=request.document_types,
                        max_concurrent=request.max_concurrent
                    )
                )
                logger.info(f"User reindexing completed for {current_user.id}: {result}")
            except Exception as e:
                logger.error(f"User reindexing failed for {current_user.id}: {e}")
            finally:
                loop.close()
        
        background_tasks.add_task(run_reindexing)
        
        return {
            "success": True,
            "message": "사용자 문서 전체 재인덱싱이 백그라운드에서 시작되었습니다",
            "data": {
                "user_id": current_user.id,
                "document_types": request.document_types,
                "max_concurrent": request.max_concurrent,
                "status": "queued"
            }
        }
        
    except Exception as e:
        logger.error(f"Reindex user documents error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="사용자 문서 재인덱싱 중 오류가 발생했습니다"
        )


@router.delete("/remove")
async def remove_from_index(
    request: RemoveFromIndexRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Remove document or chunk from search indexes"""
    try:
        if not request.document_id and not request.chunk_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="document_id 또는 chunk_id 중 하나는 제공되어야 합니다"
            )
        
        indexing_service = IndexingService(db)
        
        result = await indexing_service.remove_from_index(
            document_id=request.document_id,
            chunk_id=request.chunk_id,
            user_id=current_user.id
        )
        
        return {
            "success": True,
            "message": "인덱스에서 제거되었습니다",
            "data": result
        }
        
    except ValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Remove from index error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="인덱스에서 제거하는 중 오류가 발생했습니다"
        )


@router.get("/status")
async def get_indexing_status(
    document_id: Optional[str] = None,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Get indexing status for user documents"""
    try:
        indexing_service = IndexingService(db)
        
        result = await indexing_service.get_indexing_status(
            user_id=current_user.id,
            document_id=document_id
        )
        
        return {
            "success": True,
            "message": "인덱싱 상태를 조회했습니다",
            "data": result
        }
        
    except ResourceNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Get indexing status error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="인덱싱 상태 조회 중 오류가 발생했습니다"
        )


@router.get("/health")
async def indexing_health_check(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Check indexing service health"""
    try:
        indexing_service = IndexingService(db)
        
        # Check hybrid search service health
        vector_health = await indexing_service.hybrid_search.vector_client.health_check()
        search_health = await indexing_service.hybrid_search.search_client.health_check()
        
        overall_status = "healthy" if vector_health and search_health else "degraded"
        
        return {
            "success": True,
            "message": "인덱싱 서비스 상태를 확인했습니다",
            "data": {
                "overall_status": overall_status,
                "vector_database": {
                    "status": "healthy" if vector_health else "unhealthy",
                    "service": "milvus"
                },
                "search_database": {
                    "status": "healthy" if search_health else "unhealthy",
                    "service": "elasticsearch"
                },
                "embedding_service": {
                    "status": "healthy",
                    "provider": indexing_service.embedding_service.get_available_providers()
                }
            }
        }
        
    except Exception as e:
        logger.error(f"Indexing health check error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="인덱싱 서비스 상태 확인 중 오류가 발생했습니다"
        )
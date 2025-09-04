from typing import Optional, List, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, status, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel
import json

from app.core.database import get_db
from app.core.exceptions import ValidationError, ResourceNotFoundError
from app.core.logging import logger
from app.services.ai.orchestrator import AIOrchestrator, TaskType
from app.services.ai.rag_service import RAGStrategy
from app.services.ai.llm_service import LLMProvider
from app.services.ai.embedding_service import EmbeddingProvider
from app.models.user import User
from app.schemas.common import BaseResponse, create_success_response
from app.api.dependencies import get_current_active_user


router = APIRouter()


# Request/Response models
class ChatRequest(BaseModel):
    message: str
    use_rag: bool = False
    document_ids: Optional[List[str]] = None
    rag_strategy: Optional[RAGStrategy] = None
    llm_provider: Optional[LLMProvider] = None
    temperature: Optional[float] = None
    max_tokens: Optional[int] = None


class DocumentQARequest(BaseModel):
    question: str
    document_ids: List[str]
    rag_strategy: Optional[RAGStrategy] = RAGStrategy.HYBRID
    max_sources: Optional[int] = 10
    similarity_threshold: Optional[float] = 0.7


class SummarizationRequest(BaseModel):
    text: str
    summary_type: str = "abstract"
    max_length: Optional[int] = None
    temperature: Optional[float] = 0.3


class EmbeddingRequest(BaseModel):
    texts: List[str]
    provider: Optional[EmbeddingProvider] = None
    normalize: bool = True


class SimilarityRequest(BaseModel):
    text1: str
    text2: str
    provider: Optional[EmbeddingProvider] = None


class HealthCheckResponse(BaseModel):
    status: str
    timestamp: str
    services: Dict[str, Any]
    metrics: Dict[str, Any]


@router.post("/{conversation_id}/chat/stream")
async def stream_chat(
    conversation_id: str,
    request: ChatRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Stream chat response with optional RAG enhancement"""
    try:
        orchestrator = AIOrchestrator(db)
        
        # Build kwargs for LLM
        llm_kwargs = {}
        if request.temperature is not None:
            llm_kwargs["temperature"] = request.temperature
        if request.max_tokens is not None:
            llm_kwargs["max_tokens"] = request.max_tokens
        
        async def generate_response():
            try:
                async for chunk in orchestrator.stream_chat_message(
                    message=request.message,
                    user_id=current_user.id,
                    conversation_id=conversation_id,
                    use_rag=request.use_rag,
                    document_ids=request.document_ids,
                    rag_strategy=request.rag_strategy,
                    llm_provider=request.llm_provider,
                    **llm_kwargs
                ):
                    yield f"data: {json.dumps(chunk)}\n\n"
                
                yield "data: [DONE]\n\n"
                
            except Exception as e:
                logger.error(f"Stream chat error: {e}")
                yield f"data: {json.dumps({'type': 'error', 'error': str(e)})}\n\n"
        
        return StreamingResponse(
            generate_response(),
            media_type="text/plain",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Headers": "*",
            }
        )
        
    except ValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Stream chat error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="채팅 스트리밍 중 오류가 발생했습니다"
        )


@router.post("/{conversation_id}/chat")
async def chat(
    conversation_id: str,
    request: ChatRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Process chat message and return response"""
    try:
        orchestrator = AIOrchestrator(db)
        
        # Build kwargs for LLM
        llm_kwargs = {}
        if request.temperature is not None:
            llm_kwargs["temperature"] = request.temperature
        if request.max_tokens is not None:
            llm_kwargs["max_tokens"] = request.max_tokens
        
        message = await orchestrator.process_chat_message(
            message=request.message,
            user_id=current_user.id,
            conversation_id=conversation_id,
            use_rag=request.use_rag,
            document_ids=request.document_ids,
            rag_strategy=request.rag_strategy,
            llm_provider=request.llm_provider,
            **llm_kwargs
        )
        
        return {
            "success": True,
            "message": "채팅 응답이 생성되었습니다",
            "data": {
                "message_id": message.id,
                "content": message.content,
                "metadata": message.metadata,
                "created_at": message.created_at.isoformat()
            }
        }
        
    except ValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Chat error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="채팅 처리 중 오류가 발생했습니다"
        )


@router.post("/document-qa")
async def document_qa(
    request: DocumentQARequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Answer questions about specific documents"""
    try:
        orchestrator = AIOrchestrator(db)
        
        result = await orchestrator.process_document_qa(
            question=request.question,
            document_ids=request.document_ids,
            user_id=current_user.id,
            rag_strategy=request.rag_strategy,
            max_retrieved_chunks=request.max_sources,
            similarity_threshold=request.similarity_threshold
        )
        
        return {
            "success": True,
            "message": "문서 질의응답이 완료되었습니다",
            "data": result
        }
        
    except ValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Document QA error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="문서 질의응답 중 오류가 발생했습니다"
        )


@router.post("/summarize")
async def summarize_text(
    request: SummarizationRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Summarize text content"""
    try:
        orchestrator = AIOrchestrator(db)
        
        result = await orchestrator.process_summarization(
            text=request.text,
            user_id=current_user.id,
            summary_type=request.summary_type,
            max_length=request.max_length,
            temperature=request.temperature
        )
        
        return {
            "success": True,
            "message": "텍스트 요약이 완료되었습니다",
            "data": result
        }
        
    except ValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Summarization error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="텍스트 요약 중 오류가 발생했습니다"
        )


@router.post("/embeddings")
async def create_embeddings(
    request: EmbeddingRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Create embeddings for text"""
    try:
        orchestrator = AIOrchestrator(db)
        
        if len(request.texts) == 1:
            # Single embedding
            result = await orchestrator.embedding_service.create_embedding(
                text=request.texts[0],
                provider=request.provider
            )
            
            return {
                "success": True,
                "message": "임베딩이 생성되었습니다",
                "data": {
                    "text": result.text,
                    "embedding": result.embedding,
                    "dimensions": result.dimensions,
                    "provider": result.provider.value,
                    "model": result.model
                }
            }
        else:
            # Batch embeddings
            results = await orchestrator.embedding_service.create_embeddings_batch(
                texts=request.texts,
                provider=request.provider
            )
            
            return {
                "success": True,
                "message": f"{len(results)}개의 임베딩이 생성되었습니다",
                "data": [
                    {
                        "text": result.text,
                        "embedding": result.embedding,
                        "dimensions": result.dimensions,
                        "provider": result.provider.value,
                        "model": result.model
                    }
                    for result in results
                ]
            }
        
    except ValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Embedding creation error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="임베딩 생성 중 오류가 발생했습니다"
        )


@router.post("/similarity")
async def compute_similarity(
    request: SimilarityRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Compute similarity between two texts"""
    try:
        orchestrator = AIOrchestrator(db)
        
        similarity_score = await orchestrator.embedding_service.compute_similarity(
            text1=request.text1,
            text2=request.text2,
            provider=request.provider
        )
        
        return {
            "success": True,
            "message": "유사도가 계산되었습니다",
            "data": {
                "text1": request.text1,
                "text2": request.text2,
                "similarity_score": similarity_score,
                "provider": request.provider.value if request.provider else "auto"
            }
        }
        
    except ValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Similarity computation error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="유사도 계산 중 오류가 발생했습니다"
        )


@router.get("/providers")
async def list_providers(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """List available AI providers"""
    try:
        orchestrator = AIOrchestrator(db)
        
        llm_providers = orchestrator.llm_service.get_available_providers()
        embedding_providers = orchestrator.embedding_service.get_available_providers()
        
        return {
            "success": True,
            "message": "사용 가능한 AI 프로바이더 목록입니다",
            "data": {
                "llm_providers": [
                    {
                        "name": provider.value,
                        "config": orchestrator.llm_service.get_provider_info(provider).__dict__
                    }
                    for provider in llm_providers
                ],
                "embedding_providers": [
                    {
                        "name": provider.value,
                        "config": orchestrator.embedding_service.get_provider_info(provider).__dict__
                    }
                    for provider in embedding_providers
                ]
            }
        }
        
    except Exception as e:
        logger.error(f"List providers error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="프로바이더 목록 조회 중 오류가 발생했습니다"
        )


@router.get("/tasks/{task_id}")
async def get_task_status(
    task_id: str,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Get AI task status"""
    try:
        orchestrator = AIOrchestrator(db)
        
        task_status = await orchestrator.get_task_status(task_id)
        
        if not task_status:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="작업을 찾을 수 없습니다"
            )
        
        return {
            "success": True,
            "message": "작업 상태를 조회했습니다",
            "data": task_status
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Get task status error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="작업 상태 조회 중 오류가 발생했습니다"
        )


@router.get("/metrics")
async def get_system_metrics(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Get AI system metrics"""
    try:
        orchestrator = AIOrchestrator(db)
        
        metrics = await orchestrator.get_system_metrics()
        
        return {
            "success": True,
            "message": "시스템 메트릭을 조회했습니다",
            "data": metrics
        }
        
    except Exception as e:
        logger.error(f"Get system metrics error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="시스템 메트릭 조회 중 오류가 발생했습니다"
        )


@router.get("/health", response_model=HealthCheckResponse)
async def health_check(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Comprehensive AI system health check"""
    try:
        orchestrator = AIOrchestrator(db)
        
        health_data = await orchestrator.health_check()
        
        return HealthCheckResponse(
            status=health_data.get("orchestrator", "unknown"),
            timestamp=health_data["timestamp"],
            services={
                k: v for k, v in health_data.items() 
                if k not in ["orchestrator", "timestamp", "metrics"]
            },
            metrics=health_data.get("metrics", {})
        )
        
    except Exception as e:
        logger.error(f"AI health check error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="AI 시스템 상태 확인 중 오류가 발생했습니다"
        )
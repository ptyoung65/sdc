from typing import Optional, List, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel, Field

from app.core.database import get_db
from app.core.database.hybrid_search import HybridSearchService, SearchStrategy, HybridSearchConfig
from app.core.exceptions import ValidationError, ResourceNotFoundError
from app.core.logging import logger
from app.models.user import User
from app.api.dependencies import get_current_active_user

router = APIRouter()


class HybridSearchRequest(BaseModel):
    query: str = Field(..., min_length=1, description="Search query")
    user_id: Optional[str] = Field(None, description="Filter by user ID")
    document_ids: Optional[List[str]] = Field(None, description="Filter by document IDs")
    content_types: Optional[List[str]] = Field(None, description="Filter by content types")
    tags: Optional[List[str]] = Field(None, description="Filter by tags")
    strategy: Optional[SearchStrategy] = Field(None, description="Search strategy to use")
    top_k: Optional[int] = Field(10, ge=1, le=100, description="Maximum results to return")


class SearchConfigRequest(BaseModel):
    vector_weight: Optional[float] = Field(0.6, ge=0.0, le=1.0)
    keyword_weight: Optional[float] = Field(0.4, ge=0.0, le=1.0)
    fusion_method: Optional[str] = Field("rrf", regex="^(rrf|linear|max)$")
    adaptive_weights: Optional[bool] = Field(True)
    query_expansion: Optional[bool] = Field(True)
    semantic_boost: Optional[float] = Field(1.2, ge=0.0, le=2.0)


class VectorSearchRequest(BaseModel):
    query: str = Field(..., min_length=1, description="Vector search query")
    collection_name: str = Field("documents", description="Collection to search in")
    top_k: int = Field(10, ge=1, le=100, description="Number of results to return")
    filter_expr: Optional[str] = Field(None, description="Filter expression")


class KeywordSearchRequest(BaseModel):
    query: str = Field(..., min_length=1, description="Keyword search query")
    index_name: str = Field("documents", description="Index to search in")
    user_id: Optional[str] = Field(None, description="Filter by user ID")
    document_ids: Optional[List[str]] = Field(None, description="Filter by document IDs")
    content_types: Optional[List[str]] = Field(None, description="Filter by content types")
    tags: Optional[List[str]] = Field(None, description="Filter by tags")
    size: int = Field(10, ge=1, le=100, description="Number of results")
    from_: int = Field(0, ge=0, description="Offset for pagination")
    highlight: bool = Field(True, description="Enable text highlighting")
    fuzzy: bool = Field(False, description="Enable fuzzy matching")


@router.post("/hybrid")
async def hybrid_search(
    request: HybridSearchRequest,
    config: Optional[SearchConfigRequest] = None,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Perform hybrid search combining vector and keyword search"""
    try:
        search_service = HybridSearchService()
        
        # Build search config if provided
        config_override = None
        if config:
            config_override = HybridSearchConfig(
                vector_weight=config.vector_weight,
                keyword_weight=config.keyword_weight,
                fusion_method=config.fusion_method,
                adaptive_weights=config.adaptive_weights,
                query_expansion=config.query_expansion,
                semantic_boost=config.semantic_boost
            )
        
        results = await search_service.search(
            query=request.query,
            user_id=request.user_id or current_user.id,
            document_ids=request.document_ids,
            content_types=request.content_types,
            tags=request.tags,
            strategy=request.strategy,
            top_k=request.top_k,
            config_override=config_override
        )
        
        return {
            "success": True,
            "message": f"하이브리드 검색이 완료되었습니다. {len(results)}개의 결과를 찾았습니다.",
            "data": {
                "query": request.query,
                "strategy": request.strategy.value if request.strategy else "adaptive",
                "total_results": len(results),
                "results": [
                    {
                        "chunk_id": result.chunk_id,
                        "document_id": result.document_id,
                        "content": result.content,
                        "metadata": result.metadata,
                        "combined_score": result.combined_score,
                        "vector_score": result.vector_score,
                        "keyword_score": result.keyword_score,
                        "rank": result.rank
                    }
                    for result in results
                ]
            }
        }
        
    except ValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Hybrid search error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="하이브리드 검색 중 오류가 발생했습니다"
        )


@router.post("/vector")
async def vector_search(
    request: VectorSearchRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Perform vector similarity search"""
    try:
        search_service = HybridSearchService()
        
        results = await search_service._vector_search(
            query=request.query,
            collection_name=request.collection_name,
            top_k=request.top_k,
            filter_expr=request.filter_expr
        )
        
        return {
            "success": True,
            "message": f"벡터 검색이 완료되었습니다. {len(results)}개의 결과를 찾았습니다.",
            "data": {
                "query": request.query,
                "collection": request.collection_name,
                "total_results": len(results),
                "results": [
                    {
                        "chunk_id": result.id,
                        "content": result.payload.get("content", ""),
                        "metadata": result.payload,
                        "score": result.score,
                        "distance": result.distance
                    }
                    for result in results
                ]
            }
        }
        
    except ValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Vector search error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="벡터 검색 중 오류가 발생했습니다"
        )


@router.post("/keyword")
async def keyword_search(
    request: KeywordSearchRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Perform keyword/full-text search"""
    try:
        search_service = HybridSearchService()
        
        results = await search_service._keyword_search(
            query=request.query,
            user_id=request.user_id or current_user.id,
            document_ids=request.document_ids,
            content_types=request.content_types,
            tags=request.tags,
            size=request.size,
            from_=request.from_,
            highlight=request.highlight,
            fuzzy=request.fuzzy,
            index_name=request.index_name
        )
        
        return {
            "success": True,
            "message": f"키워드 검색이 완료되었습니다. {len(results)}개의 결과를 찾았습니다.",
            "data": {
                "query": request.query,
                "index": request.index_name,
                "fuzzy_enabled": request.fuzzy,
                "highlight_enabled": request.highlight,
                "total_results": len(results),
                "results": [
                    {
                        "document_id": result.document_id,
                        "chunk_id": result.chunk_id,
                        "content": result.content,
                        "metadata": result.metadata,
                        "score": result.score,
                        "highlights": result.highlights
                    }
                    for result in results
                ]
            }
        }
        
    except ValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Keyword search error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="키워드 검색 중 오류가 발생했습니다"
        )


@router.get("/strategies")
async def list_search_strategies(
    current_user: User = Depends(get_current_active_user)
):
    """List available search strategies"""
    try:
        strategies = [
            {
                "name": strategy.value,
                "description": {
                    "adaptive": "시스템이 쿼리에 따라 최적 전략을 자동 선택",
                    "vector_only": "의미적 유사도 기반 벡터 검색만 사용",
                    "keyword_only": "키워드 매칭 기반 전체 텍스트 검색만 사용",
                    "balanced": "벡터와 키워드 검색을 균등하게 조합",
                    "vector_heavy": "벡터 검색에 더 높은 가중치 부여",
                    "keyword_heavy": "키워드 검색에 더 높은 가중치 부여"
                }.get(strategy.value, "")
            }
            for strategy in SearchStrategy
        ]
        
        return {
            "success": True,
            "message": "사용 가능한 검색 전략 목록입니다",
            "data": {
                "strategies": strategies,
                "default_strategy": "adaptive"
            }
        }
        
    except Exception as e:
        logger.error(f"List search strategies error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="검색 전략 목록 조회 중 오류가 발생했습니다"
        )


@router.get("/config")
async def get_search_config(
    current_user: User = Depends(get_current_active_user)
):
    """Get current search configuration"""
    try:
        search_service = HybridSearchService()
        config = search_service.config
        
        return {
            "success": True,
            "message": "현재 검색 설정입니다",
            "data": {
                "vector_weight": config.vector_weight,
                "keyword_weight": config.keyword_weight,
                "fusion_method": config.fusion_method,
                "adaptive_weights": config.adaptive_weights,
                "query_expansion": config.query_expansion,
                "semantic_boost": config.semantic_boost,
                "min_similarity_threshold": config.min_similarity_threshold,
                "max_results": config.max_results,
                "rerank_top_k": config.rerank_top_k
            }
        }
        
    except Exception as e:
        logger.error(f"Get search config error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="검색 설정 조회 중 오류가 발생했습니다"
        )


@router.post("/config")
async def update_search_config(
    config: SearchConfigRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Update search configuration"""
    try:
        search_service = HybridSearchService()
        
        # Update configuration
        new_config = HybridSearchConfig(
            vector_weight=config.vector_weight,
            keyword_weight=config.keyword_weight,
            fusion_method=config.fusion_method,
            adaptive_weights=config.adaptive_weights,
            query_expansion=config.query_expansion,
            semantic_boost=config.semantic_boost
        )
        
        search_service.config = new_config
        
        return {
            "success": True,
            "message": "검색 설정이 업데이트되었습니다",
            "data": {
                "vector_weight": new_config.vector_weight,
                "keyword_weight": new_config.keyword_weight,
                "fusion_method": new_config.fusion_method,
                "adaptive_weights": new_config.adaptive_weights,
                "query_expansion": new_config.query_expansion,
                "semantic_boost": new_config.semantic_boost
            }
        }
        
    except ValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Update search config error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="검색 설정 업데이트 중 오류가 발생했습니다"
        )


@router.get("/health")
async def search_health_check(
    current_user: User = Depends(get_current_active_user)
):
    """Check search services health"""
    try:
        search_service = HybridSearchService()
        
        # Check vector database health
        vector_health = await search_service.vector_client.health_check()
        
        # Check search database health
        search_health = await search_service.search_client.health_check()
        
        overall_status = "healthy" if vector_health and search_health else "degraded"
        
        return {
            "success": True,
            "message": "검색 서비스 상태를 확인했습니다",
            "data": {
                "overall_status": overall_status,
                "vector_database": {
                    "status": "healthy" if vector_health else "unhealthy",
                    "provider": search_service.vector_client.__class__.__name__
                },
                "search_database": {
                    "status": "healthy" if search_health else "unhealthy", 
                    "provider": search_service.search_client.__class__.__name__
                },
                "hybrid_search": {
                    "status": overall_status,
                    "strategies_available": len(SearchStrategy),
                    "config_adaptive": search_service.config.adaptive_weights
                }
            }
        }
        
    except Exception as e:
        logger.error(f"Search health check error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="검색 서비스 상태 확인 중 오류가 발생했습니다"
        )
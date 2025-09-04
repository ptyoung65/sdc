import pytest
from httpx import AsyncClient
import json
from unittest.mock import AsyncMock, patch

from app.main import app
from app.services.ai.llm_service import LLMService, LLMProvider
from app.services.ai.embedding_service import EmbeddingService, EmbeddingProvider
from app.services.ai.rag_service import RAGService, RAGStrategy


@pytest.mark.asyncio
class TestLLMService:
    """Test LLM service functionality"""
    
    async def test_llm_chat_completion(self, async_client: AsyncClient, auth_headers: dict):
        """Test LLM chat completion"""
        with patch.object(LLMService, 'generate') as mock_generate:
            mock_generate.return_value.content = "Test response"
            mock_generate.return_value.model = "gpt-3.5-turbo"
            mock_generate.return_value.usage = {"total_tokens": 100}
            
            response = await async_client.post(
                "/ai/test-conversation/chat",
                json={
                    "message": "Hello, how are you?",
                    "use_rag": False,
                    "llm_provider": "openai"
                },
                headers=auth_headers
            )
            
            assert response.status_code == 200
            data = response.json()
            assert data["success"] is True
            assert "message_id" in data["data"]
    
    async def test_llm_streaming(self, async_client: AsyncClient, auth_headers: dict):
        """Test LLM streaming response"""
        async def mock_stream():
            yield {"type": "token", "content": "Hello"}
            yield {"type": "token", "content": " world"}
            yield {"type": "done", "content": "Hello world"}
        
        with patch.object(LLMService, 'stream_generate') as mock_stream_generate:
            mock_stream_generate.return_value = mock_stream()
            
            async with async_client.stream(
                "POST",
                "/ai/test-conversation/chat/stream",
                json={
                    "message": "Test message",
                    "use_rag": False
                },
                headers=auth_headers
            ) as response:
                assert response.status_code == 200
                
                chunks = []
                async for line in response.aiter_lines():
                    if line.startswith("data: "):
                        chunk = line[6:]
                        if chunk != "[DONE]":
                            chunks.append(json.loads(chunk))
                
                assert len(chunks) > 0
    
    async def test_llm_provider_fallback(self, async_client: AsyncClient, auth_headers: dict):
        """Test LLM provider fallback mechanism"""
        with patch.object(LLMService, 'generate') as mock_generate:
            # First call fails
            mock_generate.side_effect = [
                Exception("Provider error"),
                AsyncMock(content="Fallback response", model="claude-3", usage={"total_tokens": 50})
            ]
            
            response = await async_client.post(
                "/ai/test-conversation/chat",
                json={
                    "message": "Test fallback",
                    "use_rag": False,
                    "llm_provider": "openai"
                },
                headers=auth_headers
            )
            
            # Should succeed with fallback
            assert response.status_code == 200
    
    async def test_llm_token_limit(self, async_client: AsyncClient, auth_headers: dict):
        """Test LLM token limit handling"""
        response = await async_client.post(
            "/ai/test-conversation/chat",
            json={
                "message": "Test" * 10000,  # Very long message
                "use_rag": False,
                "max_tokens": 100
            },
            headers=auth_headers
        )
        
        assert response.status_code in [200, 422]  # May reject or truncate


@pytest.mark.asyncio
class TestEmbeddingService:
    """Test embedding service functionality"""
    
    async def test_create_embedding(self, async_client: AsyncClient, auth_headers: dict):
        """Test creating text embeddings"""
        with patch.object(EmbeddingService, 'create_embedding') as mock_embed:
            mock_embed.return_value.embedding = [0.1] * 768
            mock_embed.return_value.dimensions = 768
            mock_embed.return_value.provider = EmbeddingProvider.OPENAI
            
            response = await async_client.post(
                "/ai/embeddings",
                json={
                    "texts": ["Hello world"],
                    "provider": "openai"
                },
                headers=auth_headers
            )
            
            assert response.status_code == 200
            data = response.json()
            assert data["success"] is True
            assert len(data["data"]["embedding"]) == 768
    
    async def test_batch_embeddings(self, async_client: AsyncClient, auth_headers: dict):
        """Test batch embedding creation"""
        with patch.object(EmbeddingService, 'create_embeddings_batch') as mock_batch_embed:
            mock_batch_embed.return_value = [
                AsyncMock(embedding=[0.1] * 768, dimensions=768, text="Text 1"),
                AsyncMock(embedding=[0.2] * 768, dimensions=768, text="Text 2")
            ]
            
            response = await async_client.post(
                "/ai/embeddings",
                json={
                    "texts": ["Text 1", "Text 2"],
                    "provider": "openai"
                },
                headers=auth_headers
            )
            
            assert response.status_code == 200
            data = response.json()
            assert len(data["data"]) == 2
    
    async def test_similarity_computation(self, async_client: AsyncClient, auth_headers: dict):
        """Test text similarity computation"""
        with patch.object(EmbeddingService, 'compute_similarity') as mock_similarity:
            mock_similarity.return_value = 0.85
            
            response = await async_client.post(
                "/ai/similarity",
                json={
                    "text1": "Hello world",
                    "text2": "Hi world",
                    "provider": "openai"
                },
                headers=auth_headers
            )
            
            assert response.status_code == 200
            data = response.json()
            assert data["data"]["similarity_score"] == 0.85


@pytest.mark.asyncio
class TestRAGService:
    """Test RAG service functionality"""
    
    async def test_rag_query(self, async_client: AsyncClient, auth_headers: dict, test_document):
        """Test RAG query with document context"""
        with patch.object(RAGService, 'query') as mock_query:
            mock_query.return_value.answer = "Based on the documents..."
            mock_query.return_value.sources = []
            mock_query.return_value.retrieval_time = 0.5
            mock_query.return_value.generation_time = 1.0
            
            response = await async_client.post(
                "/ai/document-qa",
                json={
                    "question": "What is the main topic?",
                    "document_ids": [str(test_document.id)],
                    "rag_strategy": "hybrid"
                },
                headers=auth_headers
            )
            
            assert response.status_code == 200
            data = response.json()
            assert data["success"] is True
    
    async def test_rag_strategies(self, async_client: AsyncClient, auth_headers: dict, test_document):
        """Test different RAG strategies"""
        strategies = ["similarity", "keyword", "hybrid", "contextual"]
        
        for strategy in strategies:
            with patch.object(RAGService, 'query') as mock_query:
                mock_query.return_value.answer = f"Answer using {strategy}"
                mock_query.return_value.sources = []
                
                response = await async_client.post(
                    "/ai/document-qa",
                    json={
                        "question": "Test question",
                        "document_ids": [str(test_document.id)],
                        "rag_strategy": strategy
                    },
                    headers=auth_headers
                )
                
                assert response.status_code == 200


@pytest.mark.asyncio
class TestSearchServices:
    """Test search service functionality"""
    
    async def test_hybrid_search(self, async_client: AsyncClient, auth_headers: dict):
        """Test hybrid search endpoint"""
        response = await async_client.post(
            "/search/hybrid",
            json={
                "query": "test query",
                "strategy": "balanced",
                "top_k": 10
            },
            headers=auth_headers
        )
        
        assert response.status_code == 200
        data = response.json()
        assert "results" in data["data"]
    
    async def test_vector_search(self, async_client: AsyncClient, auth_headers: dict):
        """Test vector similarity search"""
        response = await async_client.post(
            "/search/vector",
            json={
                "query": "test query",
                "collection_name": "documents",
                "top_k": 5
            },
            headers=auth_headers
        )
        
        assert response.status_code == 200
    
    async def test_keyword_search(self, async_client: AsyncClient, auth_headers: dict):
        """Test keyword/full-text search"""
        response = await async_client.post(
            "/search/keyword",
            json={
                "query": "test keyword",
                "index_name": "documents",
                "fuzzy": True,
                "highlight": True
            },
            headers=auth_headers
        )
        
        assert response.status_code == 200
    
    async def test_search_strategies(self, async_client: AsyncClient, auth_headers: dict):
        """Test listing available search strategies"""
        response = await async_client.get(
            "/search/strategies",
            headers=auth_headers
        )
        
        assert response.status_code == 200
        data = response.json()
        assert "strategies" in data["data"]
        assert len(data["data"]["strategies"]) > 0


@pytest.mark.asyncio
class TestAIProviders:
    """Test AI provider management"""
    
    async def test_list_providers(self, async_client: AsyncClient, auth_headers: dict):
        """Test listing available AI providers"""
        response = await async_client.get(
            "/ai/providers",
            headers=auth_headers
        )
        
        assert response.status_code == 200
        data = response.json()
        assert "llm_providers" in data["data"]
        assert "embedding_providers" in data["data"]
    
    async def test_provider_health_check(self, async_client: AsyncClient, auth_headers: dict):
        """Test AI system health check"""
        response = await async_client.get(
            "/ai/health",
            headers=auth_headers
        )
        
        assert response.status_code == 200
        data = response.json()
        assert "status" in data
        assert "services" in data
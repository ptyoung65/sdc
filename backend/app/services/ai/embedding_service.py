from typing import Optional, List, Dict, Any, Union, Tuple
from datetime import datetime, timezone
import asyncio
import numpy as np
from dataclasses import dataclass
from enum import Enum
import hashlib
import json

from app.core.config import settings
from app.core.logging import logger
from app.core.exceptions import ValidationError


class EmbeddingProvider(str, Enum):
    """Supported embedding providers"""
    OPENAI = "openai"
    HUGGINGFACE = "huggingface" 
    SENTENCE_TRANSFORMERS = "sentence-transformers"
    COHERE = "cohere"
    GOOGLE = "google"
    KURE = "kure-v1"  # Korean Universal Representation Encoder as specified in webconfig.md


@dataclass
class EmbeddingConfig:
    """Embedding configuration"""
    provider: EmbeddingProvider
    model_name: str
    api_key: Optional[str] = None
    api_base: Optional[str] = None
    dimensions: int = 768
    max_batch_size: int = 100
    max_text_length: int = 8192
    cost_per_1k_tokens: float = 0.0001
    supports_batching: bool = True
    normalize: bool = True
    timeout: int = 30


@dataclass 
class EmbeddingResult:
    """Embedding result"""
    text: str
    embedding: List[float]
    provider: EmbeddingProvider
    model: str
    dimensions: int
    metadata: Dict[str, Any]
    created_at: datetime
    token_count: int


class EmbeddingService:
    """Multi-provider embedding service with caching and optimization"""
    
    def __init__(self):
        self.providers = {}
        self.default_configs = self._load_default_configs()
        self._initialize_providers()
        self._embedding_cache = {}  # Simple in-memory cache
    
    def _load_default_configs(self) -> Dict[EmbeddingProvider, EmbeddingConfig]:
        """Load default configurations for each provider"""
        return {
            EmbeddingProvider.OPENAI: EmbeddingConfig(
                provider=EmbeddingProvider.OPENAI,
                model_name="text-embedding-3-small",
                api_key=getattr(settings, 'OPENAI_API_KEY', None),
                dimensions=1536,
                max_batch_size=100,
                cost_per_1k_tokens=0.00002,
                supports_batching=True
            ),
            EmbeddingProvider.HUGGINGFACE: EmbeddingConfig(
                provider=EmbeddingProvider.HUGGINGFACE,
                model_name="sentence-transformers/all-MiniLM-L6-v2",
                dimensions=384,
                max_batch_size=32,
                cost_per_1k_tokens=0.0,  # Free for self-hosted
                supports_batching=True
            ),
            EmbeddingProvider.SENTENCE_TRANSFORMERS: EmbeddingConfig(
                provider=EmbeddingProvider.SENTENCE_TRANSFORMERS,
                model_name="all-MiniLM-L6-v2",
                dimensions=384,
                max_batch_size=64,
                cost_per_1k_tokens=0.0,  # Local model
                supports_batching=True
            ),
            EmbeddingProvider.KURE: EmbeddingConfig(
                provider=EmbeddingProvider.KURE,
                model_name="kure-v1",
                api_base="http://localhost:8080",  # Local KURE service
                dimensions=768,
                max_batch_size=50,
                cost_per_1k_tokens=0.0,  # Local model
                supports_batching=True
            ),
            EmbeddingProvider.COHERE: EmbeddingConfig(
                provider=EmbeddingProvider.COHERE,
                model_name="embed-multilingual-v3.0",
                api_key=getattr(settings, 'COHERE_API_KEY', None),
                dimensions=1024,
                max_batch_size=96,
                cost_per_1k_tokens=0.0001,
                supports_batching=True
            )
        }
    
    def _initialize_providers(self):
        """Initialize available providers based on configuration"""
        for provider, config in self.default_configs.items():
            try:
                if provider == EmbeddingProvider.OPENAI and config.api_key:
                    self.providers[provider] = self._create_openai_client(config)
                elif provider == EmbeddingProvider.SENTENCE_TRANSFORMERS:
                    self.providers[provider] = self._create_sentence_transformers_client(config)
                elif provider == EmbeddingProvider.KURE:
                    self.providers[provider] = self._create_kure_client(config)
                elif provider == EmbeddingProvider.COHERE and config.api_key:
                    self.providers[provider] = self._create_cohere_client(config)
                else:
                    # For development, create mock clients for all providers
                    self.providers[provider] = MockEmbeddingClient(config)
                    
                logger.info(f"Initialized {provider.value} embedding provider")
                
            except Exception as e:
                logger.warning(f"Failed to initialize {provider.value} embedding provider: {e}")
                # Create mock client as fallback
                self.providers[provider] = MockEmbeddingClient(config)
    
    def _create_openai_client(self, config: EmbeddingConfig):
        """Create OpenAI embedding client"""
        return MockEmbeddingClient(config)  # Mock for now
    
    def _create_sentence_transformers_client(self, config: EmbeddingConfig):
        """Create Sentence Transformers client"""
        return MockEmbeddingClient(config)  # Mock for now
    
    def _create_kure_client(self, config: EmbeddingConfig):
        """Create KURE-v1 client"""
        return MockEmbeddingClient(config)  # Mock for now
    
    def _create_cohere_client(self, config: EmbeddingConfig):
        """Create Cohere client"""
        return MockEmbeddingClient(config)  # Mock for now
    
    async def create_embedding(
        self,
        text: str,
        provider: Optional[EmbeddingProvider] = None,
        model_override: Optional[str] = None,
        use_cache: bool = True
    ) -> EmbeddingResult:
        """Create embedding for single text"""
        
        # Check cache first
        if use_cache:
            cache_key = self._get_cache_key(text, provider, model_override)
            cached_result = self._embedding_cache.get(cache_key)
            if cached_result:
                logger.debug(f"Cache hit for embedding: {text[:50]}...")
                return cached_result
        
        # Select provider
        selected_provider = provider or self._select_best_provider([text])
        
        if selected_provider not in self.providers:
            raise ValidationError(f"Embedding provider {selected_provider.value} is not available")
        
        client = self.providers[selected_provider]
        config = self.default_configs[selected_provider]
        
        # Override model if specified
        if model_override:
            config.model_name = model_override
        
        # Validate text length
        if len(text) > config.max_text_length:
            raise ValidationError(f"Text length ({len(text)}) exceeds maximum ({config.max_text_length})")
        
        start_time = datetime.now(timezone.utc)
        
        try:
            embedding = await client.create_embedding([text])
            
            result = EmbeddingResult(
                text=text,
                embedding=embedding[0],  # First (and only) embedding
                provider=selected_provider,
                model=config.model_name,
                dimensions=len(embedding[0]),
                metadata={
                    "provider": selected_provider.value,
                    "model": config.model_name,
                    "created_at": start_time.isoformat(),
                    "normalized": config.normalize
                },
                created_at=start_time,
                token_count=len(text.split())  # Rough token count
            )
            
            # Cache result
            if use_cache:
                self._embedding_cache[cache_key] = result
            
            return result
            
        except Exception as e:
            logger.error(f"Embedding creation failed for {selected_provider.value}: {e}")
            raise ValidationError(f"Failed to create embedding: {str(e)}")
    
    async def create_embeddings_batch(
        self,
        texts: List[str],
        provider: Optional[EmbeddingProvider] = None,
        model_override: Optional[str] = None,
        use_cache: bool = True
    ) -> List[EmbeddingResult]:
        """Create embeddings for multiple texts efficiently"""
        
        if not texts:
            return []
        
        # Select provider
        selected_provider = provider or self._select_best_provider(texts)
        
        if selected_provider not in self.providers:
            raise ValidationError(f"Embedding provider {selected_provider.value} is not available")
        
        client = self.providers[selected_provider]
        config = self.default_configs[selected_provider]
        
        # Override model if specified
        if model_override:
            config.model_name = model_override
        
        results = []
        
        # Process in batches if provider supports it
        if config.supports_batching and len(texts) > 1:
            batch_size = min(config.max_batch_size, len(texts))
            
            for i in range(0, len(texts), batch_size):
                batch_texts = texts[i:i + batch_size]
                
                # Check cache for each text
                cached_results = []
                uncached_texts = []
                uncached_indices = []
                
                if use_cache:
                    for j, text in enumerate(batch_texts):
                        cache_key = self._get_cache_key(text, selected_provider, model_override)
                        cached_result = self._embedding_cache.get(cache_key)
                        if cached_result:
                            cached_results.append((i + j, cached_result))
                        else:
                            uncached_texts.append(text)
                            uncached_indices.append(i + j)
                
                # Process uncached texts
                if uncached_texts:
                    start_time = datetime.now(timezone.utc)
                    embeddings = await client.create_embedding(uncached_texts)
                    
                    for k, (text, embedding) in enumerate(zip(uncached_texts, embeddings)):
                        result = EmbeddingResult(
                            text=text,
                            embedding=embedding,
                            provider=selected_provider,
                            model=config.model_name,
                            dimensions=len(embedding),
                            metadata={
                                "provider": selected_provider.value,
                                "model": config.model_name,
                                "created_at": start_time.isoformat(),
                                "normalized": config.normalize,
                                "batch_index": uncached_indices[k]
                            },
                            created_at=start_time,
                            token_count=len(text.split())
                        )
                        
                        # Cache result
                        if use_cache:
                            cache_key = self._get_cache_key(text, selected_provider, model_override)
                            self._embedding_cache[cache_key] = result
                        
                        results.append((uncached_indices[k], result))
                
                # Add cached results
                results.extend(cached_results)
        
        else:
            # Process individually
            for i, text in enumerate(texts):
                result = await self.create_embedding(
                    text=text,
                    provider=selected_provider,
                    model_override=model_override,
                    use_cache=use_cache
                )
                results.append((i, result))
        
        # Sort by original order
        results.sort(key=lambda x: x[0])
        return [result for _, result in results]
    
    async def compute_similarity(
        self,
        text1: str,
        text2: str,
        provider: Optional[EmbeddingProvider] = None
    ) -> float:
        """Compute cosine similarity between two texts"""
        
        # Get embeddings for both texts
        embeddings = await self.create_embeddings_batch(
            texts=[text1, text2],
            provider=provider
        )
        
        if len(embeddings) != 2:
            raise ValidationError("Failed to create embeddings for similarity computation")
        
        # Compute cosine similarity
        vec1 = np.array(embeddings[0].embedding)
        vec2 = np.array(embeddings[1].embedding)
        
        # Normalize vectors
        vec1_norm = vec1 / np.linalg.norm(vec1)
        vec2_norm = vec2 / np.linalg.norm(vec2)
        
        # Compute cosine similarity
        similarity = np.dot(vec1_norm, vec2_norm)
        
        return float(similarity)
    
    async def find_similar_texts(
        self,
        query_text: str,
        candidate_texts: List[str],
        provider: Optional[EmbeddingProvider] = None,
        top_k: int = 10,
        similarity_threshold: float = 0.5
    ) -> List[Tuple[str, float]]:
        """Find most similar texts to query"""
        
        if not candidate_texts:
            return []
        
        # Get embeddings for query and candidates
        all_texts = [query_text] + candidate_texts
        embeddings = await self.create_embeddings_batch(
            texts=all_texts,
            provider=provider
        )
        
        if len(embeddings) != len(all_texts):
            raise ValidationError("Failed to create embeddings for similarity search")
        
        query_embedding = np.array(embeddings[0].embedding)
        candidate_embeddings = [np.array(emb.embedding) for emb in embeddings[1:]]
        
        # Normalize query embedding
        query_norm = query_embedding / np.linalg.norm(query_embedding)
        
        # Compute similarities
        similarities = []
        for i, candidate_emb in enumerate(candidate_embeddings):
            candidate_norm = candidate_emb / np.linalg.norm(candidate_emb)
            similarity = float(np.dot(query_norm, candidate_norm))
            
            if similarity >= similarity_threshold:
                similarities.append((candidate_texts[i], similarity))
        
        # Sort by similarity (descending)
        similarities.sort(key=lambda x: x[1], reverse=True)
        
        return similarities[:top_k]
    
    def _select_best_provider(self, texts: List[str]) -> EmbeddingProvider:
        """Select the best embedding provider based on text characteristics"""
        
        available_providers = list(self.providers.keys())
        
        if not available_providers:
            raise ValidationError("No embedding providers are available")
        
        # Check for Korean text (prefer KURE for Korean content)
        has_korean = any(self._contains_korean(text) for text in texts)
        
        if has_korean and EmbeddingProvider.KURE in available_providers:
            return EmbeddingProvider.KURE
        
        # Preference order for general text
        preference_order = [
            EmbeddingProvider.OPENAI,
            EmbeddingProvider.COHERE,
            EmbeddingProvider.SENTENCE_TRANSFORMERS,
            EmbeddingProvider.HUGGINGFACE,
            EmbeddingProvider.KURE
        ]
        
        for preferred in preference_order:
            if preferred in available_providers:
                return preferred
        
        # Fallback to first available
        return available_providers[0]
    
    def _contains_korean(self, text: str) -> bool:
        """Check if text contains Korean characters"""
        for char in text:
            if '\uac00' <= char <= '\ud7af':  # Hangul syllables
                return True
        return False
    
    def _get_cache_key(
        self, 
        text: str, 
        provider: Optional[EmbeddingProvider], 
        model_override: Optional[str]
    ) -> str:
        """Generate cache key for embedding"""
        key_data = {
            "text": text,
            "provider": provider.value if provider else "auto",
            "model": model_override or "default"
        }
        
        key_string = json.dumps(key_data, sort_keys=True)
        return hashlib.md5(key_string.encode()).hexdigest()
    
    def get_available_providers(self) -> List[EmbeddingProvider]:
        """Get list of available providers"""
        return list(self.providers.keys())
    
    def get_provider_info(self, provider: EmbeddingProvider) -> Optional[EmbeddingConfig]:
        """Get configuration info for a provider"""
        return self.default_configs.get(provider)
    
    def clear_cache(self):
        """Clear embedding cache"""
        self._embedding_cache.clear()
        logger.info("Embedding cache cleared")
    
    async def health_check(self) -> Dict[str, Any]:
        """Check health of all embedding providers"""
        health_status = {}
        
        for provider, client in self.providers.items():
            try:
                # Simple health check with minimal text
                test_text = "Hello world"
                start_time = datetime.now(timezone.utc)
                
                embeddings = await client.create_embedding([test_text])
                response_time = (datetime.now(timezone.utc) - start_time).total_seconds()
                
                health_status[provider.value] = {
                    "status": "healthy",
                    "response_time": response_time,
                    "dimensions": len(embeddings[0]) if embeddings else 0,
                    "model": self.default_configs[provider].model_name
                }
                
            except Exception as e:
                health_status[provider.value] = {
                    "status": "unhealthy",
                    "error": str(e),
                    "model": self.default_configs[provider].model_name
                }
        
        return health_status


class MockEmbeddingClient:
    """Mock embedding client for development/testing"""
    
    def __init__(self, config: EmbeddingConfig):
        self.config = config
    
    async def create_embedding(self, texts: List[str]) -> List[List[float]]:
        """Create mock embeddings"""
        await asyncio.sleep(0.1 * len(texts))  # Simulate API delay
        
        embeddings = []
        for text in texts:
            # Generate deterministic mock embedding based on text hash
            text_hash = hashlib.md5(text.encode()).digest()
            
            # Convert hash to normalized float vector
            embedding = []
            for i in range(0, min(len(text_hash), 16)):  # Use first 16 bytes
                for j in range(4):  # Create 4 values per byte
                    val = ((text_hash[i] >> (j * 2)) & 0x3) / 3.0  # Normalize to [0,1]
                    embedding.append(val - 0.5)  # Center around 0
            
            # Pad or truncate to desired dimensions
            while len(embedding) < self.config.dimensions:
                embedding.append(0.0)
            
            embedding = embedding[:self.config.dimensions]
            
            # Normalize if required
            if self.config.normalize:
                norm = sum(x * x for x in embedding) ** 0.5
                if norm > 0:
                    embedding = [x / norm for x in embedding]
            
            embeddings.append(embedding)
        
        logger.debug(f"Created {len(embeddings)} mock embeddings with {self.config.dimensions} dimensions")
        return embeddings
from typing import Optional, List, Dict, Any, Tuple
from datetime import datetime, timezone
import asyncio
import json
from dataclasses import dataclass
from enum import Enum
import uuid
from abc import ABC, abstractmethod

from app.core.config import settings
from app.core.logging import logger
from app.core.exceptions import ValidationError, ResourceNotFoundError


class VectorDBProvider(str, Enum):
    """Supported vector database providers"""
    MILVUS = "milvus"
    PINECONE = "pinecone"
    WEAVIATE = "weaviate"
    QDRANT = "qdrant"
    CHROMA = "chroma"


@dataclass
class VectorSearchResult:
    """Vector search result"""
    id: str
    score: float
    metadata: Dict[str, Any]
    vector: Optional[List[float]] = None


@dataclass
class VectorDBConfig:
    """Vector database configuration"""
    provider: VectorDBProvider
    host: str = "localhost"
    port: int = 19530
    username: Optional[str] = None
    password: Optional[str] = None
    database: str = "default"
    collection_name: str = "embeddings"
    dimension: int = 768
    metric_type: str = "L2"  # L2, IP, COSINE
    index_type: str = "IVF_FLAT"
    index_params: Dict[str, Any] = None
    timeout: int = 30
    
    def __post_init__(self):
        if self.index_params is None:
            self.index_params = {"nlist": 128}


class VectorDBClient(ABC):
    """Abstract vector database client"""
    
    @abstractmethod
    async def create_collection(self, collection_name: str, dimension: int, **kwargs) -> bool:
        """Create a collection"""
        pass
    
    @abstractmethod
    async def insert_vectors(
        self, 
        collection_name: str, 
        vectors: List[List[float]], 
        ids: List[str],
        metadata: Optional[List[Dict[str, Any]]] = None
    ) -> bool:
        """Insert vectors into collection"""
        pass
    
    @abstractmethod
    async def search_vectors(
        self,
        collection_name: str,
        query_vector: List[float],
        top_k: int = 10,
        filter_expr: Optional[str] = None
    ) -> List[VectorSearchResult]:
        """Search for similar vectors"""
        pass
    
    @abstractmethod
    async def delete_vectors(self, collection_name: str, ids: List[str]) -> bool:
        """Delete vectors by IDs"""
        pass
    
    @abstractmethod
    async def get_collection_stats(self, collection_name: str) -> Dict[str, Any]:
        """Get collection statistics"""
        pass
    
    @abstractmethod
    async def health_check(self) -> Dict[str, Any]:
        """Check database health"""
        pass


class MilvusClient(VectorDBClient):
    """Milvus vector database client"""
    
    def __init__(self, config: VectorDBConfig):
        self.config = config
        self.client = None
        self._connected = False
    
    async def connect(self):
        """Connect to Milvus"""
        try:
            # In a real implementation, use pymilvus
            # from pymilvus import connections, Collection, FieldSchema, CollectionSchema, DataType
            
            logger.info(f"Connecting to Milvus at {self.config.host}:{self.config.port}")
            
            # Mock connection for development
            self._connected = True
            logger.info("Connected to Milvus (mock)")
            
        except Exception as e:
            logger.error(f"Failed to connect to Milvus: {e}")
            raise ValidationError(f"Milvus connection failed: {e}")
    
    async def create_collection(self, collection_name: str, dimension: int, **kwargs) -> bool:
        """Create Milvus collection"""
        if not self._connected:
            await self.connect()
        
        try:
            # Mock collection creation
            logger.info(f"Creating Milvus collection: {collection_name} with dimension: {dimension}")
            
            # In real implementation:
            # fields = [
            #     FieldSchema(name="id", dtype=DataType.VARCHAR, max_length=64, is_primary=True),
            #     FieldSchema(name="embedding", dtype=DataType.FLOAT_VECTOR, dim=dimension),
            #     FieldSchema(name="metadata", dtype=DataType.JSON)
            # ]
            # schema = CollectionSchema(fields, description=f"Collection for {collection_name}")
            # collection = Collection(collection_name, schema)
            
            return True
            
        except Exception as e:
            logger.error(f"Failed to create Milvus collection {collection_name}: {e}")
            return False
    
    async def insert_vectors(
        self, 
        collection_name: str, 
        vectors: List[List[float]], 
        ids: List[str],
        metadata: Optional[List[Dict[str, Any]]] = None
    ) -> bool:
        """Insert vectors into Milvus collection"""
        if not self._connected:
            await self.connect()
        
        try:
            logger.debug(f"Inserting {len(vectors)} vectors into {collection_name}")
            
            # Mock insertion
            await asyncio.sleep(0.1)  # Simulate database operation
            
            # In real implementation:
            # collection = Collection(collection_name)
            # data = [ids, vectors, metadata or [{}] * len(vectors)]
            # collection.insert(data)
            # collection.flush()
            
            return True
            
        except Exception as e:
            logger.error(f"Failed to insert vectors into {collection_name}: {e}")
            return False
    
    async def search_vectors(
        self,
        collection_name: str,
        query_vector: List[float],
        top_k: int = 10,
        filter_expr: Optional[str] = None
    ) -> List[VectorSearchResult]:
        """Search vectors in Milvus collection"""
        if not self._connected:
            await self.connect()
        
        try:
            logger.debug(f"Searching {collection_name} for top {top_k} vectors")
            
            # Mock search results
            await asyncio.sleep(0.05)  # Simulate search time
            
            results = []
            for i in range(min(top_k, 5)):  # Return up to 5 mock results
                results.append(VectorSearchResult(
                    id=f"mock_id_{i}",
                    score=0.9 - (i * 0.1),  # Decreasing similarity scores
                    metadata={
                        "collection": collection_name,
                        "rank": i + 1,
                        "mock": True,
                        "filter_applied": filter_expr is not None
                    }
                ))
            
            # In real implementation:
            # collection = Collection(collection_name)
            # search_params = {"metric_type": self.config.metric_type, "params": {"nprobe": 10}}
            # results = collection.search([query_vector], "embedding", search_params, top_k, expr=filter_expr)
            
            return results
            
        except Exception as e:
            logger.error(f"Failed to search vectors in {collection_name}: {e}")
            return []
    
    async def delete_vectors(self, collection_name: str, ids: List[str]) -> bool:
        """Delete vectors from Milvus collection"""
        if not self._connected:
            await self.connect()
        
        try:
            logger.debug(f"Deleting {len(ids)} vectors from {collection_name}")
            
            # Mock deletion
            await asyncio.sleep(0.05)
            
            # In real implementation:
            # collection = Collection(collection_name)
            # expr = f"id in {ids}"
            # collection.delete(expr)
            
            return True
            
        except Exception as e:
            logger.error(f"Failed to delete vectors from {collection_name}: {e}")
            return False
    
    async def get_collection_stats(self, collection_name: str) -> Dict[str, Any]:
        """Get Milvus collection statistics"""
        if not self._connected:
            await self.connect()
        
        try:
            # Mock statistics
            return {
                "collection_name": collection_name,
                "entity_count": 1000,  # Mock count
                "dimension": self.config.dimension,
                "index_type": self.config.index_type,
                "metric_type": self.config.metric_type,
                "status": "loaded",
                "size_mb": 150.5
            }
            
        except Exception as e:
            logger.error(f"Failed to get stats for collection {collection_name}: {e}")
            return {}
    
    async def health_check(self) -> Dict[str, Any]:
        """Check Milvus health"""
        try:
            if not self._connected:
                await self.connect()
            
            return {
                "status": "healthy",
                "provider": "milvus",
                "host": self.config.host,
                "port": self.config.port,
                "database": self.config.database,
                "connected": self._connected,
                "timestamp": datetime.now(timezone.utc).isoformat()
            }
            
        except Exception as e:
            return {
                "status": "unhealthy",
                "provider": "milvus",
                "error": str(e),
                "timestamp": datetime.now(timezone.utc).isoformat()
            }


class VectorDBService:
    """Vector database service managing multiple providers"""
    
    def __init__(self):
        self.providers = {}
        self.default_configs = self._load_default_configs()
        self._initialize_providers()
    
    def _load_default_configs(self) -> Dict[VectorDBProvider, VectorDBConfig]:
        """Load default configurations for vector databases"""
        return {
            VectorDBProvider.MILVUS: VectorDBConfig(
                provider=VectorDBProvider.MILVUS,
                host=getattr(settings, 'MILVUS_HOST', 'localhost'),
                port=getattr(settings, 'MILVUS_PORT', 19530),
                username=getattr(settings, 'MILVUS_USERNAME', None),
                password=getattr(settings, 'MILVUS_PASSWORD', None),
                database=getattr(settings, 'MILVUS_DATABASE', 'default'),
                collection_name="document_embeddings",
                dimension=768,
                metric_type="COSINE",
                index_type="IVF_FLAT"
            ),
            VectorDBProvider.CHROMA: VectorDBConfig(
                provider=VectorDBProvider.CHROMA,
                host=getattr(settings, 'CHROMA_HOST', 'localhost'),
                port=getattr(settings, 'CHROMA_PORT', 8000),
                collection_name="document_embeddings",
                dimension=768,
                metric_type="cosine"
            )
        }
    
    def _initialize_providers(self):
        """Initialize available vector database providers"""
        for provider, config in self.default_configs.items():
            try:
                if provider == VectorDBProvider.MILVUS:
                    self.providers[provider] = MilvusClient(config)
                else:
                    # For other providers, create mock clients for development
                    self.providers[provider] = MockVectorDBClient(config)
                
                logger.info(f"Initialized vector DB provider: {provider.value}")
                
            except Exception as e:
                logger.warning(f"Failed to initialize vector DB provider {provider.value}: {e}")
    
    async def create_collection(
        self, 
        collection_name: str, 
        dimension: int,
        provider: Optional[VectorDBProvider] = None,
        **kwargs
    ) -> bool:
        """Create vector collection"""
        
        selected_provider = provider or VectorDBProvider.MILVUS
        
        if selected_provider not in self.providers:
            raise ValidationError(f"Vector DB provider {selected_provider.value} is not available")
        
        client = self.providers[selected_provider]
        return await client.create_collection(collection_name, dimension, **kwargs)
    
    async def store_embeddings(
        self,
        collection_name: str,
        embeddings: List[Tuple[str, List[float], Dict[str, Any]]],
        provider: Optional[VectorDBProvider] = None
    ) -> bool:
        """Store embeddings in vector database"""
        
        selected_provider = provider or VectorDBProvider.MILVUS
        
        if selected_provider not in self.providers:
            raise ValidationError(f"Vector DB provider {selected_provider.value} is not available")
        
        if not embeddings:
            return True
        
        # Separate IDs, vectors, and metadata
        ids = [item[0] for item in embeddings]
        vectors = [item[1] for item in embeddings]
        metadata = [item[2] for item in embeddings]
        
        client = self.providers[selected_provider]
        return await client.insert_vectors(collection_name, vectors, ids, metadata)
    
    async def search_similar(
        self,
        collection_name: str,
        query_vector: List[float],
        top_k: int = 10,
        filter_conditions: Optional[Dict[str, Any]] = None,
        provider: Optional[VectorDBProvider] = None
    ) -> List[VectorSearchResult]:
        """Search for similar vectors"""
        
        selected_provider = provider or VectorDBProvider.MILVUS
        
        if selected_provider not in self.providers:
            raise ValidationError(f"Vector DB provider {selected_provider.value} is not available")
        
        # Build filter expression
        filter_expr = None
        if filter_conditions:
            conditions = []
            for key, value in filter_conditions.items():
                if isinstance(value, str):
                    conditions.append(f'metadata["{key}"] == "{value}"')
                elif isinstance(value, (int, float)):
                    conditions.append(f'metadata["{key}"] == {value}')
                elif isinstance(value, list):
                    value_str = ", ".join([f'"{v}"' if isinstance(v, str) else str(v) for v in value])
                    conditions.append(f'metadata["{key}"] in [{value_str}]')
            
            filter_expr = " and ".join(conditions) if conditions else None
        
        client = self.providers[selected_provider]
        return await client.search_vectors(collection_name, query_vector, top_k, filter_expr)
    
    async def delete_embeddings(
        self,
        collection_name: str,
        ids: List[str],
        provider: Optional[VectorDBProvider] = None
    ) -> bool:
        """Delete embeddings by IDs"""
        
        selected_provider = provider or VectorDBProvider.MILVUS
        
        if selected_provider not in self.providers:
            raise ValidationError(f"Vector DB provider {selected_provider.value} is not available")
        
        client = self.providers[selected_provider]
        return await client.delete_vectors(collection_name, ids)
    
    async def get_collection_info(
        self,
        collection_name: str,
        provider: Optional[VectorDBProvider] = None
    ) -> Dict[str, Any]:
        """Get collection information"""
        
        selected_provider = provider or VectorDBProvider.MILVUS
        
        if selected_provider not in self.providers:
            raise ValidationError(f"Vector DB provider {selected_provider.value} is not available")
        
        client = self.providers[selected_provider]
        return await client.get_collection_stats(collection_name)
    
    def get_available_providers(self) -> List[VectorDBProvider]:
        """Get list of available providers"""
        return list(self.providers.keys())
    
    async def health_check(self) -> Dict[str, Any]:
        """Check health of all vector database providers"""
        
        health_status = {}
        
        for provider, client in self.providers.items():
            try:
                status = await client.health_check()
                health_status[provider.value] = status
                
            except Exception as e:
                health_status[provider.value] = {
                    "status": "unhealthy",
                    "error": str(e),
                    "provider": provider.value,
                    "timestamp": datetime.now(timezone.utc).isoformat()
                }
        
        return health_status


class MockVectorDBClient(VectorDBClient):
    """Mock vector database client for development"""
    
    def __init__(self, config: VectorDBConfig):
        self.config = config
        self._collections = {}
        self._data = {}
    
    async def create_collection(self, collection_name: str, dimension: int, **kwargs) -> bool:
        """Create mock collection"""
        self._collections[collection_name] = {
            "dimension": dimension,
            "created_at": datetime.now(timezone.utc),
            "count": 0
        }
        self._data[collection_name] = []
        logger.info(f"Created mock vector collection: {collection_name}")
        return True
    
    async def insert_vectors(
        self, 
        collection_name: str, 
        vectors: List[List[float]], 
        ids: List[str],
        metadata: Optional[List[Dict[str, Any]]] = None
    ) -> bool:
        """Insert mock vectors"""
        if collection_name not in self._collections:
            await self.create_collection(collection_name, len(vectors[0]) if vectors else 768)
        
        if collection_name not in self._data:
            self._data[collection_name] = []
        
        for i, (vector_id, vector) in enumerate(zip(ids, vectors)):
            self._data[collection_name].append({
                "id": vector_id,
                "vector": vector,
                "metadata": metadata[i] if metadata and i < len(metadata) else {}
            })
        
        self._collections[collection_name]["count"] = len(self._data[collection_name])
        logger.debug(f"Inserted {len(vectors)} vectors into mock collection {collection_name}")
        return True
    
    async def search_vectors(
        self,
        collection_name: str,
        query_vector: List[float],
        top_k: int = 10,
        filter_expr: Optional[str] = None
    ) -> List[VectorSearchResult]:
        """Search mock vectors"""
        if collection_name not in self._data:
            return []
        
        # Simple mock search - return some results with decreasing scores
        results = []
        data = self._data[collection_name]
        
        for i, item in enumerate(data[:top_k]):
            score = 0.95 - (i * 0.05)  # Mock similarity scores
            results.append(VectorSearchResult(
                id=item["id"],
                score=score,
                metadata=item["metadata"],
                vector=item["vector"]
            ))
        
        return results
    
    async def delete_vectors(self, collection_name: str, ids: List[str]) -> bool:
        """Delete mock vectors"""
        if collection_name not in self._data:
            return True
        
        self._data[collection_name] = [
            item for item in self._data[collection_name] 
            if item["id"] not in ids
        ]
        
        if collection_name in self._collections:
            self._collections[collection_name]["count"] = len(self._data[collection_name])
        
        return True
    
    async def get_collection_stats(self, collection_name: str) -> Dict[str, Any]:
        """Get mock collection stats"""
        if collection_name not in self._collections:
            return {}
        
        return {
            "collection_name": collection_name,
            "entity_count": self._collections[collection_name]["count"],
            "dimension": self._collections[collection_name]["dimension"],
            "provider": self.config.provider.value,
            "mock": True
        }
    
    async def health_check(self) -> Dict[str, Any]:
        """Mock health check"""
        return {
            "status": "healthy",
            "provider": self.config.provider.value,
            "collections": len(self._collections),
            "mock": True,
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
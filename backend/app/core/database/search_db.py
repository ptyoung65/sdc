from typing import Optional, List, Dict, Any, Union
from datetime import datetime, timezone
import asyncio
import json
from dataclasses import dataclass, field
from enum import Enum
from abc import ABC, abstractmethod

from app.core.config import settings
from app.core.logging import logger
from app.core.exceptions import ValidationError, ResourceNotFoundError


class SearchDBProvider(str, Enum):
    """Supported search database providers"""
    ELASTICSEARCH = "elasticsearch"
    OPENSEARCH = "opensearch"
    SOLR = "solr"
    TYPESENSE = "typesense"


@dataclass
class SearchResult:
    """Search result"""
    id: str
    score: float
    source: Dict[str, Any]
    highlights: Optional[Dict[str, List[str]]] = None
    explanation: Optional[Dict[str, Any]] = None


@dataclass
class SearchQuery:
    """Search query configuration"""
    query: str
    fields: Optional[List[str]] = None
    filters: Optional[Dict[str, Any]] = None
    sort: Optional[List[Dict[str, str]]] = None
    size: int = 10
    from_: int = 0
    highlight: bool = True
    explain: bool = False
    fuzzy: bool = False
    boost_fields: Optional[Dict[str, float]] = None


@dataclass
class IndexConfig:
    """Search index configuration"""
    name: str
    mappings: Dict[str, Any]
    settings: Dict[str, Any] = field(default_factory=dict)
    aliases: Optional[List[str]] = None


class SearchDBClient(ABC):
    """Abstract search database client"""
    
    @abstractmethod
    async def create_index(self, config: IndexConfig) -> bool:
        """Create search index"""
        pass
    
    @abstractmethod
    async def index_document(
        self, 
        index: str, 
        doc_id: str, 
        document: Dict[str, Any]
    ) -> bool:
        """Index a document"""
        pass
    
    @abstractmethod
    async def index_documents_bulk(
        self,
        index: str,
        documents: List[Tuple[str, Dict[str, Any]]]
    ) -> Dict[str, Any]:
        """Index multiple documents in bulk"""
        pass
    
    @abstractmethod
    async def search(self, index: str, query: SearchQuery) -> List[SearchResult]:
        """Search documents"""
        pass
    
    @abstractmethod
    async def delete_document(self, index: str, doc_id: str) -> bool:
        """Delete document by ID"""
        pass
    
    @abstractmethod
    async def delete_documents(
        self, 
        index: str, 
        query: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Delete documents by query"""
        pass
    
    @abstractmethod
    async def get_index_stats(self, index: str) -> Dict[str, Any]:
        """Get index statistics"""
        pass
    
    @abstractmethod
    async def health_check(self) -> Dict[str, Any]:
        """Check database health"""
        pass


class ElasticsearchClient(SearchDBClient):
    """Elasticsearch client implementation"""
    
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.client = None
        self._connected = False
    
    async def connect(self):
        """Connect to Elasticsearch"""
        try:
            # In a real implementation, use elasticsearch-py async client
            # from elasticsearch import AsyncElasticsearch
            
            logger.info(f"Connecting to Elasticsearch at {self.config.get('host', 'localhost')}")
            
            # Mock connection for development
            self._connected = True
            logger.info("Connected to Elasticsearch (mock)")
            
        except Exception as e:
            logger.error(f"Failed to connect to Elasticsearch: {e}")
            raise ValidationError(f"Elasticsearch connection failed: {e}")
    
    async def create_index(self, config: IndexConfig) -> bool:
        """Create Elasticsearch index"""
        if not self._connected:
            await self.connect()
        
        try:
            logger.info(f"Creating Elasticsearch index: {config.name}")
            
            # Mock index creation
            await asyncio.sleep(0.1)
            
            # In real implementation:
            # body = {
            #     "mappings": config.mappings,
            #     "settings": config.settings
            # }
            # if config.aliases:
            #     body["aliases"] = {alias: {} for alias in config.aliases}
            # 
            # await self.client.indices.create(index=config.name, body=body)
            
            return True
            
        except Exception as e:
            logger.error(f"Failed to create Elasticsearch index {config.name}: {e}")
            return False
    
    async def index_document(
        self, 
        index: str, 
        doc_id: str, 
        document: Dict[str, Any]
    ) -> bool:
        """Index document in Elasticsearch"""
        if not self._connected:
            await self.connect()
        
        try:
            logger.debug(f"Indexing document {doc_id} in {index}")
            
            # Mock indexing
            await asyncio.sleep(0.01)
            
            # In real implementation:
            # await self.client.index(
            #     index=index,
            #     id=doc_id,
            #     body=document
            # )
            
            return True
            
        except Exception as e:
            logger.error(f"Failed to index document {doc_id} in {index}: {e}")
            return False
    
    async def index_documents_bulk(
        self,
        index: str,
        documents: List[Tuple[str, Dict[str, Any]]]
    ) -> Dict[str, Any]:
        """Bulk index documents in Elasticsearch"""
        if not self._connected:
            await self.connect()
        
        try:
            logger.debug(f"Bulk indexing {len(documents)} documents in {index}")
            
            # Mock bulk indexing
            await asyncio.sleep(0.1 * len(documents) / 100)
            
            # In real implementation:
            # actions = []
            # for doc_id, document in documents:
            #     actions.append({"index": {"_index": index, "_id": doc_id}})
            #     actions.append(document)
            # 
            # response = await self.client.bulk(body=actions)
            
            return {
                "indexed": len(documents),
                "errors": 0,
                "took": 50,  # Mock response time
                "items": []
            }
            
        except Exception as e:
            logger.error(f"Failed to bulk index documents in {index}: {e}")
            return {"indexed": 0, "errors": len(documents)}
    
    async def search(self, index: str, query: SearchQuery) -> List[SearchResult]:
        """Search documents in Elasticsearch"""
        if not self._connected:
            await self.connect()
        
        try:
            logger.debug(f"Searching {index} with query: {query.query[:50]}...")
            
            # Mock search
            await asyncio.sleep(0.05)
            
            # Generate mock results
            results = []
            for i in range(min(query.size, 5)):  # Return up to 5 mock results
                result = SearchResult(
                    id=f"doc_{i}",
                    score=10.5 - i,  # Mock decreasing scores
                    source={
                        "title": f"Mock Document {i + 1}",
                        "content": f"This is mock content for document {i + 1} matching '{query.query}'",
                        "indexed_at": datetime.now(timezone.utc).isoformat(),
                        "mock": True
                    }
                )
                
                if query.highlight:
                    result.highlights = {
                        "content": [f"This is <em>{query.query}</em> content..."]
                    }
                
                results.append(result)
            
            # In real implementation:
            # body = self._build_search_body(query)
            # response = await self.client.search(
            #     index=index,
            #     body=body,
            #     from_=query.from_,
            #     size=query.size
            # )
            # results = self._parse_search_response(response)
            
            return results
            
        except Exception as e:
            logger.error(f"Failed to search {index}: {e}")
            return []
    
    async def delete_document(self, index: str, doc_id: str) -> bool:
        """Delete document from Elasticsearch"""
        if not self._connected:
            await self.connect()
        
        try:
            logger.debug(f"Deleting document {doc_id} from {index}")
            
            # Mock deletion
            await asyncio.sleep(0.01)
            
            # In real implementation:
            # await self.client.delete(index=index, id=doc_id)
            
            return True
            
        except Exception as e:
            logger.error(f"Failed to delete document {doc_id} from {index}: {e}")
            return False
    
    async def delete_documents(
        self, 
        index: str, 
        query: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Delete documents by query from Elasticsearch"""
        if not self._connected:
            await self.connect()
        
        try:
            logger.debug(f"Deleting documents from {index} with query")
            
            # Mock deletion
            await asyncio.sleep(0.05)
            
            # In real implementation:
            # body = {"query": query} if query else {"query": {"match_all": {}}}
            # response = await self.client.delete_by_query(index=index, body=body)
            
            return {
                "deleted": 10,  # Mock count
                "took": 45,
                "timed_out": False
            }
            
        except Exception as e:
            logger.error(f"Failed to delete documents from {index}: {e}")
            return {"deleted": 0}
    
    async def get_index_stats(self, index: str) -> Dict[str, Any]:
        """Get Elasticsearch index statistics"""
        if not self._connected:
            await self.connect()
        
        try:
            # Mock statistics
            return {
                "index": index,
                "docs_count": 1500,
                "docs_deleted": 5,
                "store_size_bytes": 2048576,
                "segments_count": 3,
                "status": "green",
                "provider": "elasticsearch"
            }
            
        except Exception as e:
            logger.error(f"Failed to get stats for index {index}: {e}")
            return {}
    
    async def health_check(self) -> Dict[str, Any]:
        """Check Elasticsearch health"""
        try:
            if not self._connected:
                await self.connect()
            
            return {
                "status": "green",
                "provider": "elasticsearch",
                "cluster_name": "mock-cluster",
                "node_count": 1,
                "connected": self._connected,
                "timestamp": datetime.now(timezone.utc).isoformat()
            }
            
        except Exception as e:
            return {
                "status": "red",
                "provider": "elasticsearch",
                "error": str(e),
                "timestamp": datetime.now(timezone.utc).isoformat()
            }
    
    def _build_search_body(self, query: SearchQuery) -> Dict[str, Any]:
        """Build Elasticsearch query body"""
        body = {}
        
        # Main query
        if query.fuzzy:
            body["query"] = {
                "fuzzy": {
                    "_all": {
                        "value": query.query,
                        "fuzziness": "AUTO"
                    }
                }
            }
        else:
            if query.fields:
                body["query"] = {
                    "multi_match": {
                        "query": query.query,
                        "fields": query.fields
                    }
                }
            else:
                body["query"] = {
                    "match": {
                        "_all": query.query
                    }
                }
        
        # Filters
        if query.filters:
            body["post_filter"] = {
                "bool": {
                    "must": [
                        {"term": {key: value}} for key, value in query.filters.items()
                    ]
                }
            }
        
        # Sorting
        if query.sort:
            body["sort"] = query.sort
        
        # Highlighting
        if query.highlight:
            body["highlight"] = {
                "fields": {
                    "*": {}
                }
            }
        
        return body


class SearchDBService:
    """Search database service managing multiple providers"""
    
    def __init__(self):
        self.providers = {}
        self.default_configs = self._load_default_configs()
        self._initialize_providers()
    
    def _load_default_configs(self) -> Dict[SearchDBProvider, Dict[str, Any]]:
        """Load default configurations for search databases"""
        return {
            SearchDBProvider.ELASTICSEARCH: {
                "host": getattr(settings, 'ELASTICSEARCH_HOST', 'localhost'),
                "port": getattr(settings, 'ELASTICSEARCH_PORT', 9200),
                "username": getattr(settings, 'ELASTICSEARCH_USERNAME', None),
                "password": getattr(settings, 'ELASTICSEARCH_PASSWORD', None),
                "use_ssl": getattr(settings, 'ELASTICSEARCH_SSL', False),
                "verify_certs": False,
                "timeout": 30
            }
        }
    
    def _initialize_providers(self):
        """Initialize available search database providers"""
        for provider, config in self.default_configs.items():
            try:
                if provider == SearchDBProvider.ELASTICSEARCH:
                    self.providers[provider] = ElasticsearchClient(config)
                else:
                    # For other providers, create mock clients for development
                    self.providers[provider] = MockSearchDBClient(provider, config)
                
                logger.info(f"Initialized search DB provider: {provider.value}")
                
            except Exception as e:
                logger.warning(f"Failed to initialize search DB provider {provider.value}: {e}")
    
    async def create_document_index(
        self,
        index_name: str = "documents",
        provider: Optional[SearchDBProvider] = None
    ) -> bool:
        """Create document search index"""
        
        selected_provider = provider or SearchDBProvider.ELASTICSEARCH
        
        if selected_provider not in self.providers:
            raise ValidationError(f"Search DB provider {selected_provider.value} is not available")
        
        # Document index mapping
        mappings = {
            "properties": {
                "title": {
                    "type": "text",
                    "analyzer": "standard",
                    "boost": 2.0
                },
                "content": {
                    "type": "text",
                    "analyzer": "standard"
                },
                "summary": {
                    "type": "text",
                    "analyzer": "standard"
                },
                "user_id": {
                    "type": "keyword"
                },
                "document_id": {
                    "type": "keyword"
                },
                "chunk_id": {
                    "type": "keyword"
                },
                "content_type": {
                    "type": "keyword"
                },
                "tags": {
                    "type": "keyword"
                },
                "created_at": {
                    "type": "date"
                },
                "updated_at": {
                    "type": "date"
                },
                "file_size": {
                    "type": "integer"
                },
                "chunk_index": {
                    "type": "integer"
                },
                "metadata": {
                    "type": "object",
                    "dynamic": True
                }
            }
        }
        
        settings = {
            "number_of_shards": 1,
            "number_of_replicas": 0,
            "analysis": {
                "analyzer": {
                    "korean": {
                        "type": "custom",
                        "tokenizer": "nori_tokenizer",
                        "filter": ["lowercase", "nori_part_of_speech"]
                    }
                }
            }
        }
        
        config = IndexConfig(
            name=index_name,
            mappings=mappings,
            settings=settings,
            aliases=["docs", "search"]
        )
        
        client = self.providers[selected_provider]
        return await client.create_index(config)
    
    async def index_document(
        self,
        doc_id: str,
        title: str,
        content: str,
        user_id: str,
        document_id: Optional[str] = None,
        chunk_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        index_name: str = "documents",
        provider: Optional[SearchDBProvider] = None
    ) -> bool:
        """Index a document for search"""
        
        selected_provider = provider or SearchDBProvider.ELASTICSEARCH
        
        if selected_provider not in self.providers:
            raise ValidationError(f"Search DB provider {selected_provider.value} is not available")
        
        document = {
            "title": title,
            "content": content,
            "user_id": user_id,
            "document_id": document_id,
            "chunk_id": chunk_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "metadata": metadata or {}
        }
        
        client = self.providers[selected_provider]
        return await client.index_document(index_name, doc_id, document)
    
    async def index_documents_bulk(
        self,
        documents: List[Dict[str, Any]],
        index_name: str = "documents",
        provider: Optional[SearchDBProvider] = None
    ) -> Dict[str, Any]:
        """Bulk index multiple documents"""
        
        selected_provider = provider or SearchDBProvider.ELASTICSEARCH
        
        if selected_provider not in self.providers:
            raise ValidationError(f"Search DB provider {selected_provider.value} is not available")
        
        # Prepare documents for bulk indexing
        bulk_documents = []
        for doc in documents:
            doc_id = doc.pop("id")
            doc["created_at"] = datetime.now(timezone.utc).isoformat()
            bulk_documents.append((doc_id, doc))
        
        client = self.providers[selected_provider]
        return await client.index_documents_bulk(index_name, bulk_documents)
    
    async def search_documents(
        self,
        query: str,
        user_id: Optional[str] = None,
        document_ids: Optional[List[str]] = None,
        content_types: Optional[List[str]] = None,
        tags: Optional[List[str]] = None,
        size: int = 10,
        from_: int = 0,
        highlight: bool = True,
        fuzzy: bool = False,
        index_name: str = "documents",
        provider: Optional[SearchDBProvider] = None
    ) -> List[SearchResult]:
        """Search documents"""
        
        selected_provider = provider or SearchDBProvider.ELASTICSEARCH
        
        if selected_provider not in self.providers:
            raise ValidationError(f"Search DB provider {selected_provider.value} is not available")
        
        # Build search query
        search_query = SearchQuery(
            query=query,
            fields=["title^2", "content", "summary"],
            size=size,
            from_=from_,
            highlight=highlight,
            fuzzy=fuzzy
        )
        
        # Add filters
        filters = {}
        if user_id:
            filters["user_id"] = user_id
        if document_ids:
            filters["document_id"] = document_ids
        if content_types:
            filters["content_type"] = content_types
        if tags:
            filters["tags"] = tags
        
        if filters:
            search_query.filters = filters
        
        client = self.providers[selected_provider]
        return await client.search(index_name, search_query)
    
    async def delete_document(
        self,
        doc_id: str,
        index_name: str = "documents",
        provider: Optional[SearchDBProvider] = None
    ) -> bool:
        """Delete document from search index"""
        
        selected_provider = provider or SearchDBProvider.ELASTICSEARCH
        
        if selected_provider not in self.providers:
            raise ValidationError(f"Search DB provider {selected_provider.value} is not available")
        
        client = self.providers[selected_provider]
        return await client.delete_document(index_name, doc_id)
    
    async def delete_user_documents(
        self,
        user_id: str,
        index_name: str = "documents",
        provider: Optional[SearchDBProvider] = None
    ) -> Dict[str, Any]:
        """Delete all documents for a user"""
        
        selected_provider = provider or SearchDBProvider.ELASTICSEARCH
        
        if selected_provider not in self.providers:
            raise ValidationError(f"Search DB provider {selected_provider.value} is not available")
        
        query = {"term": {"user_id": user_id}}
        
        client = self.providers[selected_provider]
        return await client.delete_documents(index_name, query)
    
    async def get_index_statistics(
        self,
        index_name: str = "documents",
        provider: Optional[SearchDBProvider] = None
    ) -> Dict[str, Any]:
        """Get search index statistics"""
        
        selected_provider = provider or SearchDBProvider.ELASTICSEARCH
        
        if selected_provider not in self.providers:
            raise ValidationError(f"Search DB provider {selected_provider.value} is not available")
        
        client = self.providers[selected_provider]
        return await client.get_index_stats(index_name)
    
    def get_available_providers(self) -> List[SearchDBProvider]:
        """Get list of available providers"""
        return list(self.providers.keys())
    
    async def health_check(self) -> Dict[str, Any]:
        """Check health of all search database providers"""
        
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


class MockSearchDBClient(SearchDBClient):
    """Mock search database client for development"""
    
    def __init__(self, provider: SearchDBProvider, config: Dict[str, Any]):
        self.provider = provider
        self.config = config
        self._indexes = {}
        self._documents = {}
    
    async def create_index(self, config: IndexConfig) -> bool:
        """Create mock index"""
        self._indexes[config.name] = {
            "mappings": config.mappings,
            "settings": config.settings,
            "created_at": datetime.now(timezone.utc)
        }
        self._documents[config.name] = {}
        logger.info(f"Created mock search index: {config.name}")
        return True
    
    async def index_document(self, index: str, doc_id: str, document: Dict[str, Any]) -> bool:
        """Index mock document"""
        if index not in self._documents:
            self._documents[index] = {}
        
        self._documents[index][doc_id] = {
            **document,
            "indexed_at": datetime.now(timezone.utc).isoformat()
        }
        
        logger.debug(f"Indexed mock document {doc_id} in {index}")
        return True
    
    async def index_documents_bulk(
        self,
        index: str,
        documents: List[Tuple[str, Dict[str, Any]]]
    ) -> Dict[str, Any]:
        """Bulk index mock documents"""
        if index not in self._documents:
            self._documents[index] = {}
        
        indexed = 0
        for doc_id, document in documents:
            self._documents[index][doc_id] = {
                **document,
                "indexed_at": datetime.now(timezone.utc).isoformat()
            }
            indexed += 1
        
        return {
            "indexed": indexed,
            "errors": 0,
            "took": 25
        }
    
    async def search(self, index: str, query: SearchQuery) -> List[SearchResult]:
        """Search mock documents"""
        if index not in self._documents:
            return []
        
        # Simple mock search
        results = []
        docs = list(self._documents[index].items())
        
        # Filter by query (simple text matching)
        matching_docs = []
        for doc_id, doc in docs:
            content = f"{doc.get('title', '')} {doc.get('content', '')}".lower()
            if query.query.lower() in content:
                matching_docs.append((doc_id, doc))
        
        # Apply pagination
        start = query.from_
        end = start + query.size
        paginated_docs = matching_docs[start:end]
        
        # Build results
        for i, (doc_id, doc) in enumerate(paginated_docs):
            result = SearchResult(
                id=doc_id,
                score=10.0 - i,  # Mock decreasing scores
                source=doc
            )
            
            if query.highlight:
                result.highlights = {
                    "content": [f"...{query.query}..."]
                }
            
            results.append(result)
        
        return results
    
    async def delete_document(self, index: str, doc_id: str) -> bool:
        """Delete mock document"""
        if index in self._documents and doc_id in self._documents[index]:
            del self._documents[index][doc_id]
        return True
    
    async def delete_documents(
        self, 
        index: str, 
        query: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Delete mock documents by query"""
        if index not in self._documents:
            return {"deleted": 0}
        
        deleted_count = len(self._documents[index])
        self._documents[index] = {}
        
        return {"deleted": deleted_count, "took": 15}
    
    async def get_index_stats(self, index: str) -> Dict[str, Any]:
        """Get mock index statistics"""
        doc_count = len(self._documents.get(index, {}))
        return {
            "index": index,
            "docs_count": doc_count,
            "provider": self.provider.value,
            "mock": True
        }
    
    async def health_check(self) -> Dict[str, Any]:
        """Mock health check"""
        return {
            "status": "green",
            "provider": self.provider.value,
            "indexes": len(self._indexes),
            "documents": sum(len(docs) for docs in self._documents.values()),
            "mock": True,
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
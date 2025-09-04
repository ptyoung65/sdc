from typing import List, Optional, Any, Dict
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings
import secrets


class Settings(BaseSettings):
    # Application Settings
    APP_NAME: str = "SDC Multi-LLM AI Service"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False
    ENVIRONMENT: str = "production"
    API_V1_STR: str = "/api/v1"

    # Server Configuration
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    RELOAD: bool = False

    # Database Configuration
    DATABASE_URL: str = Field(
        ..., 
        description="PostgreSQL database URL"
    )
    DATABASE_POOL_SIZE: int = 20
    DATABASE_MAX_OVERFLOW: int = 30
    DATABASE_POOL_TIMEOUT: int = 30
    DATABASE_POOL_RECYCLE: int = 3600

    # Redis Configuration
    REDIS_URL: str = "redis://localhost:6379/0"
    REDIS_PASSWORD: Optional[str] = None
    REDIS_DB: int = 0

    # JWT and Security Configuration
    SECRET_KEY: str = Field(
        default_factory=lambda: secrets.token_urlsafe(32),
        description="Secret key for JWT token generation"
    )
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # Password Settings
    PASSWORD_MIN_LENGTH: int = 8
    PASSWORD_HASH_ROUNDS: int = 12

    # OpenAI Configuration
    OPENAI_API_KEY: Optional[str] = None
    OPENAI_MODEL: str = "gpt-4-turbo-preview"
    OPENAI_TEMPERATURE: float = 0.7
    OPENAI_MAX_TOKENS: int = 4096
    OPENAI_TIMEOUT: int = 60

    # Anthropic Configuration
    ANTHROPIC_API_KEY: Optional[str] = None
    ANTHROPIC_MODEL: str = "claude-3-sonnet-20240229"
    ANTHROPIC_TEMPERATURE: float = 0.7
    ANTHROPIC_MAX_TOKENS: int = 4096
    ANTHROPIC_TIMEOUT: int = 60

    # Google Gemini Configuration
    GEMINI_API_KEY: Optional[str] = None
    GEMINI_MODEL: str = "gemini-pro"
    GEMINI_TEMPERATURE: float = 0.7
    GEMINI_MAX_TOKENS: int = 4096
    GEMINI_TIMEOUT: int = 60

    # Korean Language Model Configuration
    KURE_MODEL_NAME: str = "KURE-v1"
    KURE_MODEL_PATH: Optional[str] = None
    EMBEDDING_DIMENSION: int = 768
    EMBEDDING_BATCH_SIZE: int = 32

    # Vector Database Configuration (Milvus)
    MILVUS_HOST: str = "localhost"
    MILVUS_PORT: int = 19530
    MILVUS_USER: Optional[str] = None
    MILVUS_PASSWORD: Optional[str] = None
    MILVUS_DATABASE: str = "sdc_vectors"
    MILVUS_COLLECTION: str = "documents"
    MILVUS_INDEX_TYPE: str = "IVF_FLAT"
    MILVUS_METRIC_TYPE: str = "COSINE"

    # Elasticsearch Configuration
    ELASTICSEARCH_URL: str = "http://localhost:9200"
    ELASTICSEARCH_USERNAME: Optional[str] = None
    ELASTICSEARCH_PASSWORD: Optional[str] = None
    ELASTICSEARCH_INDEX: str = "sdc_documents"
    ELASTICSEARCH_TIMEOUT: int = 30

    # File Upload Configuration
    MAX_FILE_SIZE_MB: int = 100
    ALLOWED_FILE_TYPES: List[str] = ["pdf", "docx", "doc", "txt", "md", "html"]
    UPLOAD_DIRECTORY: str = "/app/uploads"
    TEMP_DIRECTORY: str = "/app/temp"

    # Document Processing Configuration
    CHUNK_SIZE: int = 1000
    CHUNK_OVERLAP: int = 100
    CHUNK_STRATEGY: str = "recursive"
    ENABLE_OCR: bool = True
    OCR_LANGUAGES: str = "kor+eng"
    MAX_PROCESSING_TIME: int = 300  # seconds

    # LangGraph Configuration
    LANGGRAPH_CHECKPOINT_URL: Optional[str] = None
    LANGGRAPH_MAX_ITERATIONS: int = 10
    LANGGRAPH_TIMEOUT_SECONDS: int = 300

    # Search Configuration
    SEARCH_RESULT_LIMIT: int = 20
    SEMANTIC_SEARCH_THRESHOLD: float = 0.7
    HYBRID_SEARCH_SEMANTIC_WEIGHT: float = 0.7
    HYBRID_SEARCH_KEYWORD_WEIGHT: float = 0.3

    # Celery Configuration (Background Tasks)
    CELERY_BROKER_URL: str = "redis://localhost:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/2"
    CELERY_TASK_SERIALIZER: str = "json"
    CELERY_RESULT_SERIALIZER: str = "json"
    CELERY_ACCEPT_CONTENT: List[str] = ["json"]
    CELERY_TIMEZONE: str = "Asia/Seoul"

    # Monitoring Configuration
    ENABLE_METRICS: bool = True
    METRICS_PORT: int = 9090
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: str = "json"

    # CORS Configuration
    CORS_ORIGINS: List[str] = ["http://localhost:3000"]
    CORS_METHODS: List[str] = ["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"]
    CORS_HEADERS: List[str] = ["*"]

    # Rate Limiting
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_PER_MINUTE: int = 100
    RATE_LIMIT_BURST: int = 10

    # WebSocket Configuration
    WS_HEARTBEAT_INTERVAL: int = 30
    WS_MAX_CONNECTIONS: int = 1000

    # Cache Configuration
    CACHE_TTL: int = 3600  # 1 hour
    CACHE_ENABLED: bool = True

    # Testing Configuration
    TEST_DATABASE_URL: Optional[str] = None
    TEST_REDIS_URL: str = "redis://localhost:6379/15"

    # Development Configuration
    AUTO_RELOAD: bool = False
    DEBUG_SQL: bool = False
    ENABLE_PROFILER: bool = False

    @field_validator("CORS_ORIGINS", mode="before")
    def assemble_cors_origins(cls, v: str | List[str]) -> List[str]:
        if isinstance(v, str):
            return [i.strip() for i in v.split(",")]
        elif isinstance(v, list):
            return v
        raise ValueError(v)

    @field_validator("ALLOWED_FILE_TYPES", mode="before")
    def assemble_file_types(cls, v: str | List[str]) -> List[str]:
        if isinstance(v, str):
            return [i.strip().lower() for i in v.split(",")]
        elif isinstance(v, list):
            return [i.lower() for i in v]
        raise ValueError(v)

    @field_validator("SECRET_KEY", mode="before")
    def validate_secret_key(cls, v: str) -> str:
        if not v:
            return secrets.token_urlsafe(32)
        if len(v) < 32:
            raise ValueError("SECRET_KEY must be at least 32 characters long")
        return v

    @field_validator("DATABASE_URL", mode="before")
    def validate_database_url(cls, v: str) -> str:
        if not v:
            raise ValueError("DATABASE_URL is required")
        if not v.startswith(("postgresql://", "postgresql+asyncpg://")):
            raise ValueError("DATABASE_URL must be a PostgreSQL URL")
        return v

    @field_validator("OPENAI_TEMPERATURE")
    def validate_openai_temperature(cls, v: float) -> float:
        if not 0.0 <= v <= 2.0:
            raise ValueError("OPENAI_TEMPERATURE must be between 0.0 and 2.0")
        return v

    @field_validator("SEMANTIC_SEARCH_THRESHOLD")
    def validate_search_threshold(cls, v: float) -> float:
        if not 0.0 <= v <= 1.0:
            raise ValueError("SEMANTIC_SEARCH_THRESHOLD must be between 0.0 and 1.0")
        return v

    @field_validator("HYBRID_SEARCH_SEMANTIC_WEIGHT", "HYBRID_SEARCH_KEYWORD_WEIGHT")
    def validate_search_weights(cls, v: float) -> float:
        if not 0.0 <= v <= 1.0:
            raise ValueError("Search weights must be between 0.0 and 1.0")
        return v

    @property
    def max_file_size_bytes(self) -> int:
        return self.MAX_FILE_SIZE_MB * 1024 * 1024

    @property
    def is_development(self) -> bool:
        return self.ENVIRONMENT == "development"

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"

    @property
    def is_testing(self) -> bool:
        return self.ENVIRONMENT == "testing"

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = True


# Create settings instance
settings = Settings()


# Validate configuration on import
def validate_configuration():
    """Validate critical configuration settings"""
    errors = []
    
    # Check required settings for production
    if settings.is_production:
        if not settings.SECRET_KEY or len(settings.SECRET_KEY) < 32:
            errors.append("SECRET_KEY must be set and at least 32 characters in production")
        
        if not settings.DATABASE_URL:
            errors.append("DATABASE_URL must be set in production")
        
        if settings.DEBUG:
            errors.append("DEBUG should be False in production")
    
    # Check AI service configuration - at least one provider must be configured
    if not any([settings.OPENAI_API_KEY, settings.ANTHROPIC_API_KEY, settings.GEMINI_API_KEY]):
        errors.append("At least one AI provider API key (OPENAI, ANTHROPIC, or GEMINI) is required")
    
    # Validate search weights sum to approximately 1
    if abs((settings.HYBRID_SEARCH_SEMANTIC_WEIGHT + settings.HYBRID_SEARCH_KEYWORD_WEIGHT) - 1.0) > 0.01:
        errors.append("Hybrid search weights should sum to 1.0")
    
    if errors:
        raise ValueError(f"Configuration validation failed:\n" + "\n".join(f"- {error}" for error in errors))


# Validate on import
validate_configuration()
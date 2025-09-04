import pytest
import asyncio
from typing import AsyncGenerator, Generator
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from datetime import datetime, timezone
import jwt

from app.main import app
from app.core.database import Base, get_db
from app.core.config import settings
from app.models.user import User
from app.models.document import Document
from app.models.conversation import Conversation
from app.services.auth import AuthService


# Test database URL
TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"


@pytest.fixture(scope="session")
def event_loop() -> Generator:
    """Create event loop for async tests"""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture(scope="function")
async def async_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Create async database session for tests"""
    engine = create_async_engine(TEST_DATABASE_URL, echo=False)
    
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    
    async_session_maker = async_sessionmaker(
        engine, class_=AsyncSession, expire_on_commit=False
    )
    
    async with async_session_maker() as session:
        yield session
    
    await engine.dispose()


@pytest.fixture(scope="function")
async def async_client(async_db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    """Create async HTTP client for tests"""
    
    def override_get_db():
        return async_db_session
    
    app.dependency_overrides[get_db] = override_get_db
    
    async with AsyncClient(app=app, base_url="http://test") as client:
        yield client
    
    app.dependency_overrides.clear()


@pytest.fixture(scope="function")
async def test_user(async_db_session: AsyncSession) -> User:
    """Create test user"""
    auth_service = AuthService(async_db_session)
    
    user = await auth_service.create_user(
        email="testuser@example.com",
        username="testuser",
        password="testpassword123",
        full_name="Test User"
    )
    
    await async_db_session.commit()
    return user


@pytest.fixture(scope="function")
async def test_admin_user(async_db_session: AsyncSession) -> User:
    """Create test admin user"""
    auth_service = AuthService(async_db_session)
    
    user = await auth_service.create_user(
        email="admin@example.com",
        username="adminuser",
        password="adminpassword123",
        full_name="Admin User"
    )
    
    user.role = "admin"
    await async_db_session.commit()
    return user


@pytest.fixture(scope="function")
async def auth_headers(test_user: User) -> dict:
    """Create authentication headers with JWT token"""
    # Create JWT token
    payload = {
        "sub": str(test_user.id),
        "email": test_user.email,
        "username": test_user.username,
        "exp": datetime.now(timezone.utc).timestamp() + 3600
    }
    
    token = jwt.encode(
        payload,
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM
    )
    
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="function")
async def admin_auth_headers(test_admin_user: User) -> dict:
    """Create admin authentication headers"""
    payload = {
        "sub": str(test_admin_user.id),
        "email": test_admin_user.email,
        "username": test_admin_user.username,
        "role": "admin",
        "exp": datetime.now(timezone.utc).timestamp() + 3600
    }
    
    token = jwt.encode(
        payload,
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM
    )
    
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="function")
async def test_conversation(async_db_session: AsyncSession, test_user: User) -> Conversation:
    """Create test conversation"""
    conversation = Conversation(
        user_id=test_user.id,
        title="Test Conversation",
        description="Test conversation for unit tests",
        metadata={"test": True}
    )
    
    async_db_session.add(conversation)
    await async_db_session.commit()
    await async_db_session.refresh(conversation)
    
    return conversation


@pytest.fixture(scope="function")
async def test_document(async_db_session: AsyncSession, test_user: User) -> Document:
    """Create test document"""
    document = Document(
        user_id=test_user.id,
        title="Test Document",
        content="This is a test document with some content for testing purposes.",
        content_type="text",
        file_size=1024,
        tags=["test", "sample"],
        metadata={"test": True}
    )
    
    async_db_session.add(document)
    await async_db_session.commit()
    await async_db_session.refresh(document)
    
    return document


@pytest.fixture(scope="function")
def mock_llm_response():
    """Mock LLM response for testing"""
    return {
        "content": "This is a mock LLM response",
        "model": "mock-model",
        "usage": {
            "prompt_tokens": 10,
            "completion_tokens": 20,
            "total_tokens": 30
        },
        "finish_reason": "stop"
    }


@pytest.fixture(scope="function")
def mock_embedding_response():
    """Mock embedding response for testing"""
    return {
        "embedding": [0.1] * 768,
        "dimensions": 768,
        "model": "mock-embedding-model"
    }


# Environment variable overrides for testing
@pytest.fixture(autouse=True)
def override_settings():
    """Override settings for testing"""
    settings.ENVIRONMENT = "testing"
    settings.DEBUG = True
    settings.DATABASE_URL = TEST_DATABASE_URL
    settings.SECRET_KEY = "test-secret-key-for-testing-only"
    settings.REDIS_URL = "redis://localhost:6379/15"  # Use different Redis DB for tests
    yield
    # Cleanup if needed
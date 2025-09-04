from typing import AsyncGenerator
import asyncio
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.pool import NullPool
from sqlalchemy import event, text
import redis.asyncio as redis

from app.core.config import settings
from app.core.logging import logger


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy models"""
    pass


# Database Engine Configuration
engine = create_async_engine(
    settings.DATABASE_URL,
    echo=settings.DEBUG_SQL,
    pool_size=settings.DATABASE_POOL_SIZE,
    max_overflow=settings.DATABASE_MAX_OVERFLOW,
    pool_timeout=settings.DATABASE_POOL_TIMEOUT,
    pool_recycle=settings.DATABASE_POOL_RECYCLE,
    # Use NullPool for testing to avoid connection issues
    poolclass=NullPool if settings.is_testing else None,
)

# Session Factory
AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


# Redis Configuration
redis_client: redis.Redis = None


async def get_redis() -> redis.Redis:
    """Get Redis client instance"""
    global redis_client
    if redis_client is None:
        redis_client = redis.from_url(
            settings.REDIS_URL,
            password=settings.REDIS_PASSWORD,
            db=settings.REDIS_DB,
            encoding="utf-8",
            decode_responses=True,
            socket_timeout=5,
            socket_connect_timeout=5,
            retry_on_timeout=True,
        )
        
        # Test connection
        try:
            await redis_client.ping()
            logger.info("Redis connection established")
        except Exception as e:
            logger.error(f"Failed to connect to Redis: {e}")
            raise
    
    return redis_client


# Database Session Dependency
async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Database session dependency for FastAPI"""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


# Database Utilities
async def create_tables():
    """Create all database tables"""
    try:
        async with engine.begin() as conn:
            # Import all models to ensure they're registered
            from app.models import user, conversation, document, message, chunk
            
            # Create all tables
            await conn.run_sync(Base.metadata.create_all)
            logger.info("Database tables created successfully")
            
    except Exception as e:
        logger.error(f"Failed to create database tables: {e}")
        raise


async def drop_tables():
    """Drop all database tables (use with caution!)"""
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            logger.warning("All database tables dropped")
            
    except Exception as e:
        logger.error(f"Failed to drop database tables: {e}")
        raise


async def check_database_connection() -> bool:
    """Check if database connection is healthy"""
    try:
        async with AsyncSessionLocal() as session:
            result = await session.execute(text("SELECT 1"))
            return result.scalar() == 1
    except Exception as e:
        logger.error(f"Database connection check failed: {e}")
        return False


async def check_redis_connection() -> bool:
    """Check if Redis connection is healthy"""
    try:
        redis_instance = await get_redis()
        return await redis_instance.ping()
    except Exception as e:
        logger.error(f"Redis connection check failed: {e}")
        return False


# Database Event Listeners
@event.listens_for(engine.sync_engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    """Set SQLite pragmas if using SQLite (for testing)"""
    if "sqlite" in settings.DATABASE_URL:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


@event.listens_for(engine.sync_engine, "before_cursor_execute")
def receive_before_cursor_execute(conn, cursor, statement, parameters, context, executemany):
    """Log slow queries in development"""
    if settings.DEBUG_SQL:
        context._query_start_time = asyncio.get_event_loop().time()


@event.listens_for(engine.sync_engine, "after_cursor_execute")
def receive_after_cursor_execute(conn, cursor, statement, parameters, context, executemany):
    """Log slow queries in development"""
    if settings.DEBUG_SQL:
        total = asyncio.get_event_loop().time() - context._query_start_time
        if total > 0.1:  # Log queries taking more than 100ms
            logger.warning(f"Slow query detected: {total:.3f}s - {statement[:100]}...")


# Connection Pool Health Check
async def health_check() -> dict:
    """Comprehensive health check for all database connections"""
    health_status = {
        "database": {
            "status": "unknown",
            "details": None
        },
        "redis": {
            "status": "unknown", 
            "details": None
        }
    }
    
    # Check PostgreSQL
    try:
        db_healthy = await check_database_connection()
        health_status["database"]["status"] = "healthy" if db_healthy else "unhealthy"
        if db_healthy:
            # Get connection pool stats
            pool = engine.pool
            health_status["database"]["details"] = {
                "pool_size": pool.size(),
                "checked_in": pool.checkedin(),
                "checked_out": pool.checkedout(),
            }
    except Exception as e:
        health_status["database"]["status"] = "error"
        health_status["database"]["details"] = str(e)
    
    # Check Redis
    try:
        redis_healthy = await check_redis_connection()
        health_status["redis"]["status"] = "healthy" if redis_healthy else "unhealthy"
        if redis_healthy:
            redis_instance = await get_redis()
            info = await redis_instance.info()
            health_status["redis"]["details"] = {
                "connected_clients": info.get("connected_clients", 0),
                "used_memory_human": info.get("used_memory_human", "0B"),
                "redis_version": info.get("redis_version", "unknown"),
            }
    except Exception as e:
        health_status["redis"]["status"] = "error"
        health_status["redis"]["details"] = str(e)
    
    return health_status


# Cleanup functions for application shutdown
async def close_database_connections():
    """Close all database connections"""
    global redis_client
    
    try:
        if engine:
            await engine.dispose()
            logger.info("Database connections closed")
    except Exception as e:
        logger.error(f"Error closing database connections: {e}")
    
    try:
        if redis_client:
            await redis_client.close()
            redis_client = None
            logger.info("Redis connections closed")
    except Exception as e:
        logger.error(f"Error closing Redis connections: {e}")


# Database transaction utilities
class DatabaseTransaction:
    """Context manager for database transactions"""
    
    def __init__(self, session: AsyncSession):
        self.session = session
        self._in_transaction = False
    
    async def __aenter__(self):
        await self.session.begin()
        self._in_transaction = True
        return self.session
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if exc_type is not None:
            await self.session.rollback()
            logger.error(f"Transaction rolled back due to error: {exc_val}")
        else:
            await self.session.commit()
        
        self._in_transaction = False


# Helper function to create transaction context
def create_transaction(session: AsyncSession) -> DatabaseTransaction:
    """Create a transaction context manager"""
    return DatabaseTransaction(session)
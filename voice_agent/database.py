"""
Database Configuration and Async Session Management
"""

import os
import logging
from contextlib import asynccontextmanager, contextmanager
from typing import AsyncGenerator, Generator

from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import QueuePool

from voice_agent.models import Base

logger = logging.getLogger(__name__)


# Database URL from environment or default
def get_database_url() -> str:
    """Get database URL from environment variables"""
    url = os.environ.get("DATABASE_URL")
    if url:
        return url

    # Build from individual components
    user = os.environ.get("DB_USER", "voice_agent")
    password = os.environ.get("DB_PASSWORD", "voice_agent")
    host = os.environ.get("DB_HOST", "localhost")
    port = os.environ.get("DB_PORT", "5433")
    database = os.environ.get("DB_NAME", "voice_agent")

    return f"postgresql://{user}:{password}@{host}:{port}/{database}"


def get_async_database_url() -> str:
    """Get async database URL from sync URL."""
    sync_url = get_database_url()
    # Replace postgresql:// with postgresql+asyncpg://
    if sync_url.startswith("postgresql://"):
        return sync_url.replace("postgresql://", "postgresql+asyncpg://", 1)
    return sync_url


# ============== Async Engine (Primary for production) ==============
async_engine = create_async_engine(
    get_async_database_url(),
    pool_size=20,              # Base pool size for production
    max_overflow=30,           # Additional connections for spikes
    pool_timeout=30,           # Wait time for connection acquisition
    pool_recycle=3600,         # Recycle connections after 1 hour
    pool_pre_ping=True,        # Verify connections before using
    pool_use_lifo=True,        # Use LIFO for better connection reuse
    echo=os.environ.get("SQLALCHEMY_ECHO", "false").lower() == "true",
    connect_args={
        "timeout": 10,
        "command_timeout": 30,
    }
)

# Async session factory
AsyncSessionLocal = async_sessionmaker(
    async_engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


# ============== Sync Engine (For backwards compatibility and scripts) ==============
sync_engine = create_engine(
    get_database_url(),
    pool_size=10,
    max_overflow=20,
    pool_timeout=30,
    pool_recycle=3600,
    pool_pre_ping=True,
    pool_use_lifo=True,
    echo=os.environ.get("SQLALCHEMY_ECHO", "false").lower() == "true",
    poolclass=QueuePool,
)

# Sync session factory
SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=sync_engine
)


# ============== Async Session Management ==============
@asynccontextmanager
async def get_async_db_session() -> AsyncGenerator[AsyncSession, None]:
    """
    Get an async database session as a context manager.
    Commit handled by caller for explicit transaction control.
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception as e:
            await session.rollback()
            logger.error(f"Database session rollback due to error: {e}")
            raise
        finally:
            await session.close()


async def get_async_db() -> AsyncGenerator[AsyncSession, None]:
    """
    FastAPI dependency that provides an async database session per request.
    Closes the session automatically after the request is done.
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception as e:
            await session.rollback()
            logger.error(f"Database session rollback due to error: {e}")
            raise
        finally:
            await session.close()


# ============== Sync Session Management (for scripts/backwards compat) ==============
@contextmanager
def get_db_session() -> Generator[Session, None, None]:
    """
    Get a sync database session as a context manager.
    Commit handled by caller for explicit transaction control.
    """
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception as e:
        session.rollback()
        logger.error(f"Database session rollback due to error: {e}")
        raise
    finally:
        session.close()


def get_db() -> Session:
    """Get a sync database session (for dependency injection in non-async contexts)"""
    db = SessionLocal()
    try:
        return db
    finally:
        db.close()


# ============== Database Initialization ==============
async def init_async_database():
    """Initialize database tables using async engine"""
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


def init_database():
    """Initialize database tables using sync engine"""
    Base.metadata.create_all(bind=sync_engine)


async def drop_all_async_tables():
    """Drop all tables using async engine (use with caution)"""
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


def drop_all_tables():
    """Drop all tables using sync engine (use with caution)"""
    Base.metadata.drop_all(bind=sync_engine)


# ============== Health Check ==============
async def health_check_async() -> bool:
    """Check if async database connection is healthy"""
    try:
        async with AsyncSessionLocal() as session:
            # SQLAlchemy 1.4+/2.0 requires raw SQL to be wrapped in text();
            # a bare string here raises ObjectNotExecutableError.
            await session.execute(text("SELECT 1"))
        return True
    except Exception as e:
        logger.error(f"Database health check failed: {e}")
        return False


def health_check() -> bool:
    """Check if sync database connection is healthy"""
    try:
        with SessionLocal() as session:
            session.execute(text("SELECT 1"))
        return True
    except Exception as e:
        logger.error(f"Database health check failed: {e}")
        return False
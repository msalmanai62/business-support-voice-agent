"""
API Dependencies - Database session management and authentication
"""

import logging
from typing import AsyncGenerator, Optional, Generator
from contextlib import asynccontextmanager

from fastapi import Depends, HTTPException, status, Header
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import Session

from voice_agent.database import SessionLocal, get_database_url
from voice_agent.db_operations import VoiceAgentDB
from app.config.settings import get_settings

logger = logging.getLogger(__name__)


# Create async engine for async database operations
# Convert PostgreSQL URL to async version
def get_async_database_url() -> str:
    """Get async database URL from sync URL."""
    sync_url = get_database_url()
    # Replace postgresql:// with postgresql+asyncpg://
    if sync_url.startswith("postgresql://"):
        return sync_url.replace("postgresql://", "postgresql+asyncpg://", 1)
    return sync_url


# Async engine (created lazily)
_async_engine = None


def get_async_engine():
    """Get or create async engine."""
    global _async_engine
    if _async_engine is None:
        _async_engine = create_async_engine(
            get_async_database_url(),
            pool_pre_ping=True,
            pool_recycle=300,
            echo=False,
        )
    return _async_engine


# Async session factory
AsyncSessionLocal = async_sessionmaker(
    get_async_engine(),
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


async def get_async_db() -> AsyncGenerator[AsyncSession, None]:
    """
    Get async database session as FastAPI dependency.
    
    Usage:
        @app.get("/items")
        async def get_items(db: AsyncSession = Depends(get_async_db)):
            ...
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


def get_sync_db() -> Generator[Session, None, None]:
    """
    Get sync database session as FastAPI dependency.
    
    Usage:
        @app.get("/items")
        def get_items(db: Session = Depends(get_sync_db)):
            ...
    """
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def get_db_operations() -> VoiceAgentDB:
    """
    Get VoiceAgentDB instance as FastAPI dependency.
    This creates a new instance that manages its own session.
    
    Usage:
        @app.get("/calls")
        def get_calls(db: VoiceAgentDB = Depends(get_db_operations)):
            ...
    """
    return VoiceAgentDB()


# Authentication dependencies (placeholder for future implementation)
async def verify_api_key(x_api_key: Optional[str] = Header(None)) -> str:
    """
    Verify API key from header.
    
    This is a placeholder implementation. In production, you would:
    - Validate against a database of API keys
    - Check key permissions
    - Rate limiting
    - etc.
    
    To enable, add to your .env:
        API_KEY=your-secret-key
    """
    settings = get_settings()
    
    # If no API key is configured, skip authentication
    expected_key = getattr(settings, 'API_KEY', None)
    if not expected_key:
        return "no-auth"
    
    if not x_api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key required in X-API-Key header",
        )
    
    # In production, use secure comparison (e.g., secrets.compare_digest)
    if x_api_key != expected_key:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid API key",
        )
    
    return x_api_key


# Optional auth dependency
optional_auth = Depends(verify_api_key)

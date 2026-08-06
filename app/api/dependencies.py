"""
API Dependencies - Database session management and authentication
"""

import logging
from typing import AsyncGenerator, Optional, Generator

from fastapi import Depends, HTTPException, status, Header
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from voice_agent.database import get_async_db, SessionLocal
from app.config.settings import get_settings

logger = logging.getLogger(__name__)


# Use the async session from database.py
async def get_async_db_session() -> AsyncGenerator[AsyncSession, None]:
    """
    Get async database session as FastAPI dependency.
    Uses the session from database.py which handles commit/rollback.
    
    Usage:
        @app.get("/items")
        async def get_items(db: AsyncSession = Depends(get_async_db_session)):
            ...
    """
    async for session in get_async_db():
        yield session


def get_sync_db() -> Generator[Session, None, None]:
    """
    Get sync database session as FastAPI dependency.
    For backwards compatibility with non-async endpoints.
    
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

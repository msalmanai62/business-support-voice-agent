"""
Database Configuration and Session Management
"""

import os
from contextlib import contextmanager
from typing import Generator, Optional

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool

from voice_agent.models import Base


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


# Create engine
engine = create_engine(
    get_database_url(),
    pool_pre_ping=True,  # Verify connections before using
    pool_recycle=300,    # Recycle connections after 5 minutes
    echo=os.environ.get("SQLALCHEMY_ECHO", "false").lower() == "true"
)

# Session factory
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@contextmanager
def get_db_session() -> Generator[Session, None, None]:
    """Get a database session as a context manager"""
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_db() -> Session:
    """Get a database session (for dependency injection)"""
    db = SessionLocal()
    try:
        return db
    finally:
        db.close()


def init_database():
    """Initialize database tables"""
    Base.metadata.create_all(bind=engine)


def drop_all_tables():
    """Drop all tables (use with caution)"""
    Base.metadata.drop_all(bind=engine)

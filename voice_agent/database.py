"""
Database Configuration and Async Session Management
"""

from dotenv import load_dotenv
load_dotenv()

import os
import logging
from contextlib import asynccontextmanager
from typing import AsyncGenerator, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    create_async_engine,
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
)

from models import Base

logger = logging.getLogger(__name__)

_async_engine: Optional[AsyncEngine] = None
_AsyncSessionLocal = None


def get_async_database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    print("URL:", url)

    if not url:
        raise RuntimeError("DATABASE_URL is not configured")

    if url.startswith("postgresql://"):
        url = url.replace(
            "postgresql://",
            "postgresql+asyncpg://",
            1,
        )

    return url


def get_async_engine() -> AsyncEngine:
    """
    Lazily create the database engine.

    This is important for LiveKit because the agent module
    can be imported during Docker build when DATABASE_URL
    is not available yet.
    """

    global _async_engine

    if _async_engine is None:
        _async_engine = create_async_engine(
            get_async_database_url(),

            pool_size=10,
            max_overflow=10,
            pool_timeout=30,
            pool_recycle=1800,

            pool_pre_ping=True,
            pool_use_lifo=True,

            echo=os.environ.get(
                "SQLALCHEMY_ECHO",
                "false"
            ).lower() == "true",

            connect_args={
                "timeout": 10,
                "command_timeout": 30,
                "statement_cache_size": 0,
            },
        )

    return _async_engine


def get_session_factory():
    """
    Lazily create the async session factory.
    """

    global _AsyncSessionLocal

    if _AsyncSessionLocal is None:
        _AsyncSessionLocal = async_sessionmaker(
            get_async_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
            autocommit=False,
        )

    return _AsyncSessionLocal


@asynccontextmanager
async def get_async_db_session() -> AsyncGenerator[AsyncSession, None]:

    AsyncSessionLocal = get_session_factory()

    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()

        except Exception as e:
            await session.rollback()

            logger.error(
                "Database session rollback: %s",
                e,
            )

            raise

        finally:
            await session.close()


async def get_async_db() -> AsyncGenerator[AsyncSession, None]:

    AsyncSessionLocal = get_session_factory()

    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()

        except Exception as e:
            await session.rollback()

            logger.error(
                "Database session rollback: %s",
                e,
            )

            raise

        finally:
            await session.close()


async def init_async_database():

    engine = get_async_engine()

    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all
        )


async def drop_all_async_tables():

    engine = get_async_engine()

    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.drop_all
        )


async def health_check_async() -> bool:

    try:
        AsyncSessionLocal = get_session_factory()

        async with AsyncSessionLocal() as session:
            await session.execute(
                text("SELECT 1")
            )

        return True

    except Exception as e:

        logger.error(
            "Database health check failed: %s",
            e,
        )

        return False
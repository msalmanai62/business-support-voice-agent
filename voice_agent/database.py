"""
Database Configuration and Async Session Management
"""

from dotenv import load_dotenv
load_dotenv()

import os
import logging
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    create_async_engine,
    AsyncSession,
    async_sessionmaker,
)

from models import Base

logger = logging.getLogger(__name__)


def get_async_database_url() -> str:
    url = os.environ.get("DATABASE_URL")

    if not url:
        raise RuntimeError("DATABASE_URL is not configured")

    if url.startswith("postgresql://"):
        url = url.replace(
            "postgresql://",
            "postgresql+asyncpg://",
            1,
        )

    return url


async_engine = create_async_engine(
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
    },
)


AsyncSessionLocal = async_sessionmaker(
    async_engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
    autocommit=False,
)


@asynccontextmanager
async def get_async_db_session() -> AsyncGenerator[AsyncSession, None]:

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

    async with async_engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all
        )


async def drop_all_async_tables():

    async with async_engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.drop_all
        )


async def health_check_async() -> bool:

    try:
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
"""
Async Redis Client for Kill Switch and Caching
"""
from dotenv import load_dotenv
load_dotenv()

import logging
import os
from typing import Optional, Any

logger = logging.getLogger(__name__)

# Try to import redis asyncio, handle gracefully if not available
try:
    import redis.asyncio as redis

    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False
    logger.warning("Redis not available, kill switch will use fallback")


class RedisClient:
    """Async Redis client wrapper for kill switch and caching"""

    def __init__(self):
        self._client: Optional[Any] = None
        self._enabled = False

    async def initialize(self):
        """Initialize Redis connection"""
        if self._enabled:
            return

        if not REDIS_AVAILABLE:
            logger.warning("Redis package not installed")
            return

        redis_url = os.environ.get("REDIS_URL")
        redis_host = os.environ.get("REDIS_HOST", "localhost")
        redis_port = int(os.environ.get("REDIS_PORT", "6379"))
        redis_db = int(os.environ.get("REDIS_DB", "0"))
        redis_password = os.environ.get("REDIS_PASSWORD")

        try:
            if redis_url:
                self._client = redis.from_url(
                    redis_url,
                    decode_responses=True,
                )
            else:
                self._client = redis.Redis(
                    host=redis_host,
                    port=redis_port,
                    db=redis_db,
                    password=redis_password,
                    decode_responses=True,
                )

            await self._client.ping()

            self._enabled = True
            logger.info("Redis client initialized successfully")

        except Exception as e:
            logger.error(f"Failed to initialize Redis client: {e}")
            self._client = None
            self._enabled = False

    @property
    def is_enabled(self) -> bool:
        """Check if Redis is enabled and connected"""
        return self._enabled and self._client is not None

    async def get(self, key: str) -> Optional[str]:
        """Get value from Redis"""
        if not self.is_enabled:
            return None

        try:
            return await self._client.get(key)
        except Exception as e:
            logger.error(f"Redis get error: {e}")
            return None

    async def set(
        self,
        key: str,
        value: str,
        expire_seconds: Optional[int] = None,
    ) -> bool:
        """Set value in Redis with optional expiration"""
        if not self.is_enabled:
            return False

        try:
            await self._client.set(key, value, ex=expire_seconds)
            return True
        except Exception as e:
            logger.error(f"Redis set error: {e}")
            return False

    async def delete(self, key: str) -> bool:
        """Delete key from Redis"""
        if not self.is_enabled:
            return False

        try:
            return bool(await self._client.delete(key))
        except Exception as e:
            logger.error(f"Redis delete error: {e}")
            return False

    async def exists(self, key: str) -> bool:
        """Check if key exists in Redis"""
        if not self.is_enabled:
            return False

        try:
            return bool(await self._client.exists(key))
        except Exception as e:
            logger.error(f"Redis exists error: {e}")
            return False

    # ============== Kill Switch Methods ==============

    async def check_kill_switch(
        self,
        key: str = "voice_agent:kill_switch",
    ) -> bool:
        """
        Check if kill switch is enabled.

        Returns:
            True if agent should be disabled, False if allowed to run
        """
        if not self.is_enabled:
            env_kill = os.environ.get("KILL_SWITCH", "").lower()

            if env_kill in ("true", "1", "enabled", "yes", "on"):
                logger.warning(
                    "Kill switch ENABLED via environment variable (agent disabled)"
                )
                return True

            logger.debug(
                "Redis unavailable, kill switch defaulting to OFF (agent enabled)"
            )
            return False

        try:
            value = await self._client.get(key)

            if value:
                value_lower = value.lower()

                if value_lower in (
                    "true",
                    "1",
                    "enabled",
                    "yes",
                    "on",
                ):
                    logger.warning(f"Kill switch ENABLED for key: {key}")
                    return True

            return False

        except Exception as e:
            logger.error(f"Error checking kill switch: {e}")
            return False

    async def set_kill_switch(
        self,
        enabled: bool,
        key: str = "voice_agent:kill_switch",
    ) -> bool:
        """
        Set kill switch state.
        """
        if not self.is_enabled:
            logger.error("Redis unavailable, cannot set kill switch")
            return False

        try:
            value = "true" if enabled else "false"

            await self._client.set(key, value)

            if enabled:
                logger.warning(
                    "Kill switch ENABLED - agent will be disabled"
                )
            else:
                logger.info(
                    "Kill switch DISABLED - agent is enabled"
                )

            return True

        except Exception as e:
            logger.error(f"Error setting kill switch: {e}")
            return False

    async def get_kill_switch_info(
        self,
        key: str = "voice_agent:kill_switch",
    ) -> dict:
        """Get kill switch status and info"""
        if not self.is_enabled:
            return {
                "enabled": False,
                "status": "unknown",
                "redis_connected": False,
                "message": "Redis unavailable",
            }

        is_killed = await self.check_kill_switch(key)

        return {
            "enabled": is_killed,
            "status": "disabled" if is_killed else "enabled",
            "redis_connected": True,
            "key": key,
        }

    async def close(self):
        """Close Redis connection"""
        if self._client:
            await self._client.aclose()
            self._enabled = False


# Global client instance
_redis_client: Optional[RedisClient] = None


def get_redis_client() -> RedisClient:
    """Get or create global Redis client synchronously"""
    global _redis_client

    if _redis_client is None:
        _redis_client = RedisClient()
        import asyncio
        try:
            loop = asyncio.get_running_loop()
            if loop.is_running():
                loop.create_task(_redis_client.initialize())
            else:
                asyncio.run(_redis_client.initialize())
        except RuntimeError:
            pass

    elif not _redis_client.is_enabled:
        import asyncio
        try:
            loop = asyncio.get_running_loop()
            if loop.is_running():
                loop.create_task(_redis_client.initialize())
        except RuntimeError:
            pass

    return _redis_client


async def check_kill_switch(
    key: str = "voice_agent:kill_switch",
) -> bool:
    """Convenience function to check kill switch"""
    client = get_redis_client()
    return await client.check_kill_switch(key)


async def toggle_kill_switch(
    enabled: bool,
    key: str = "voice_agent:kill_switch",
) -> bool:
    """
    Toggle the kill switch on or off.
    """
    client = get_redis_client()

    if not client.is_enabled:
        os.environ["KILL_SWITCH"] = "true" if enabled else "false"

        logger.warning(
            f"Redis unavailable, using env fallback. Kill switch set to: {enabled}"
        )

        return True

    return await client.set_kill_switch(enabled, key)
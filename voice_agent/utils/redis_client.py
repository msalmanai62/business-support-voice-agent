"""
Redis Client for Kill Switch and Caching
"""

import logging
import os
from typing import Optional, Any
import json

logger = logging.getLogger(__name__)

# Try to import redis, handle gracefully if not available
try:
    import redis
    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False
    logger.warning("Redis not available, kill switch will use fallback")


class RedisClient:
    """Redis client wrapper for kill switch and caching"""
    
    def __init__(self):
        self._client: Optional[Any] = None
        self._enabled = False
        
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
                self._client = redis.from_url(redis_url, decode_responses=True)
            else:
                self._client = redis.Redis(
                    host=redis_host,
                    port=redis_port,
                    db=redis_db,
                    password=redis_password,
                    decode_responses=True
                )
            
            # Test connection
            self._client.ping()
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
    
    def get(self, key: str) -> Optional[str]:
        """Get value from Redis"""
        if not self.is_enabled:
            return None
        try:
            return self._client.get(key)
        except Exception as e:
            logger.error(f"Redis get error: {e}")
            return None
    
    def set(self, key: str, value: str, expire_seconds: Optional[int] = None) -> bool:
        """Set value in Redis with optional expiration"""
        if not self.is_enabled:
            return False
        try:
            self._client.set(key, value, ex=expire_seconds)
            return True
        except Exception as e:
            logger.error(f"Redis set error: {e}")
            return False
    
    def delete(self, key: str) -> bool:
        """Delete key from Redis"""
        if not self.is_enabled:
            return False
        try:
            return bool(self._client.delete(key))
        except Exception as e:
            logger.error(f"Redis delete error: {e}")
            return False
    
    def exists(self, key: str) -> bool:
        """Check if key exists in Redis"""
        if not self.is_enabled:
            return False
        try:
            return bool(self._client.exists(key))
        except Exception as e:
            logger.error(f"Redis exists error: {e}")
            return False
    
    # ============== Kill Switch Methods ==============
    
    def check_kill_switch(self, key: str = "voice_agent:kill_switch") -> bool:
        """
        Check if kill switch is enabled.
        
        Returns:
            True if agent should be disabled, False if allowed to run
        """
        if not self.is_enabled:
            # Check environment variable fallback
            env_kill = os.environ.get("KILL_SWITCH", "").lower()
            if env_kill in ("true", "1", "enabled", "yes", "on"):
                logger.warning("Kill switch ENABLED via environment variable (agent disabled)")
                return True
            # Default to enabled (not killed) if Redis unavailable
            logger.debug("Redis unavailable, kill switch defaulting to OFF (agent enabled)")
            return False
        
        try:
            value = self._client.get(key)
            if value:
                # Parse value - can be "true", "1", "enabled", or JSON
                value_lower = value.lower()
                if value_lower in ("true", "1", "enabled", "yes", "on"):
                    logger.warning(f"Kill switch ENABLED for key: {key}")
                    return True
            
            return False
            
        except Exception as e:
            logger.error(f"Error checking kill switch: {e}")
            return False  # Default to off on error
    
    def set_kill_switch(self, enabled: bool, key: str = "voice_agent:kill_switch") -> bool:
        """
        Set kill switch state.
        
        Args:
            enabled: True to disable agent, False to enable
            key: Redis key for the kill switch
            
        Returns:
            True if successful
        """
        if not self.is_enabled:
            logger.error("Redis unavailable, cannot set kill switch")
            return False
        
        try:
            value = "true" if enabled else "false"
            self._client.set(key, value)
            
            if enabled:
                logger.warning(f"Kill switch ENABLED - agent will be disabled")
            else:
                logger.info(f"Kill switch DISABLED - agent is enabled")
            
            return True
            
        except Exception as e:
            logger.error(f"Error setting kill switch: {e}")
            return False
    
    def get_kill_switch_info(self, key: str = "voice_agent:kill_switch") -> dict:
        """Get kill switch status and info"""
        if not self.is_enabled:
            return {
                "enabled": False,
                "status": "unknown",
                "redis_connected": False,
                "message": "Redis unavailable"
            }
        
        is_killed = self.check_kill_switch(key)
        
        return {
            "enabled": is_killed,
            "status": "disabled" if is_killed else "enabled",
            "redis_connected": True,
            "key": key
        }


# Global client instance
_redis_client: Optional[RedisClient] = None


def get_redis_client() -> RedisClient:
    """Get or create global Redis client"""
    global _redis_client
    if _redis_client is None:
        _redis_client = RedisClient()
    return _redis_client


def check_kill_switch(key: str = "voice_agent:kill_switch") -> bool:
    """Convenience function to check kill switch"""
    client = get_redis_client()
    return client.check_kill_switch(key)


def toggle_kill_switch(enabled: bool, key: str = "voice_agent:kill_switch") -> bool:
    """
    Toggle the kill switch on or off.
    
    Args:
        enabled: True to enable kill switch (disable agent), False to disable kill switch (enable agent)
        key: Redis key for the kill switch
        
    Returns:
        True if successful, False otherwise
    """
    client = get_redis_client()
    
    if not client.is_enabled:
        # Fallback: set environment variable for this process
        os.environ["KILL_SWITCH"] = "true" if enabled else "false"
        logger.warning(f"Redis unavailable, using env fallback. Kill switch set to: {enabled}")
        return True
    
    return client.set_kill_switch(enabled, key)

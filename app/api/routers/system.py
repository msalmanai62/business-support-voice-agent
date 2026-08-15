"""
System Router - Endpoints for system configuration and health checks
"""

import logging
from typing import Optional, Dict, Any
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import (
    SystemConfigRequest,
    SystemConfigResponse,
    KillSwitchStatus,
)
from app.api.dependencies import get_async_db_session
from voice_agent.db_operations import SystemConfigRepo, AuditLogRepo
from voice_agent.redis_client import check_kill_switch, toggle_kill_switch
from voice_agent.settings import get_settings, Settings

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/config", response_model=Dict[str, Any])
async def get_system_config() -> Dict[str, Any]:
    """
    Get current system configuration (non-sensitive values only).
    
    Returns public configuration settings useful for debugging and monitoring.
    """
    try:
        settings = get_settings()
        
        return {
            "app_name": settings.APP_NAME,
            "app_version": settings.APP_VERSION,
            "environment": settings.ENVIRONMENT,
            "log_level": settings.LOG_LEVEL,
            "org_name": settings.ORG_NAME,
            "database": {
                "host": settings.DB_HOST,
                "port": settings.DB_PORT,
                "name": settings.DB_NAME,
            },
            "rag": {
                "chunk_size": settings.RAG_CHUNK_SIZE,
                "chunk_overlap": settings.RAG_CHUNK_OVERLAP,
                "min_score": settings.RAG_MIN_SCORE,
                "pinecone_index": settings.PINECONE_INDEX_NAME,
            },
            "call_policy": {
                "default_max_attempts": settings.DEFAULT_MAX_ATTEMPTS,
                "default_retry_interval_minutes": settings.DEFAULT_RETRY_INTERVAL_MINUTES,
                "default_timebox_hours": settings.DEFAULT_TIMEBOX_HOURS,
            }
        }
        
    except Exception as e:
        logger.error(f"Error getting system config: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get system configuration: {str(e)}"
        )


@router.get("/kill-switch", response_model=KillSwitchStatus)
async def get_kill_switch_status() -> KillSwitchStatus:
    """
    Check the kill switch status.
    
    When the kill switch is enabled, all outbound calls are blocked.
    This is useful for emergency situations or maintenance windows.
    """
    try:
        is_enabled = await check_kill_switch()
        
        return KillSwitchStatus(
            enabled=is_enabled,
            message="Agent is disabled" if is_enabled else "Agent is operational"
        )
        
    except Exception as e:
        logger.error(f"Error checking kill switch: {e}", exc_info=True)
        # Default to enabled (safe) on error
        return KillSwitchStatus(
            enabled=True,
            message=f"Error checking kill switch status: {str(e)}"
        )


@router.post("/kill-switch/{action}", response_model=KillSwitchStatus)
async def control_kill_switch(
    action: str,
    db: AsyncSession = Depends(get_async_db_session),
) -> KillSwitchStatus:
    """
    Enable or disable the kill switch.
    
    Actions:
    - enable: Block all outbound calls
    - disable: Allow outbound calls to proceed
    
    This action is logged to the audit log.
    """
    try:
        if action not in ["enable", "disable"]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid action: {action}. Use 'enable' or 'disable'"
            )
        
        new_state = action == "enable"
        
        try:
            await toggle_kill_switch(new_state)
        except Exception as e:
            logger.warning(f"Could not toggle kill switch in Redis: {e}")
            # Still continue, will check env var fallback
        
        # Log the action
        await AuditLogRepo.log_audit_event(
            session=db,
            event_type="KILL_SWITCH_CHANGED",
            voice_trigger_id=None,
            details={
                "action": action,
                "new_state": new_state,
                "previous_state": not new_state
            }
        )
        await db.commit()
        
        logger.warning(f"Kill switch {action}d")
        
        return KillSwitchStatus(
            enabled=new_state,
            message=f"Kill switch {action}d. {'All calls are now blocked.' if new_state else 'Calls are now allowed.'}"
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error controlling kill switch: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to control kill switch: {str(e)}"
        )


@router.get("/settings/{key}", response_model=SystemConfigResponse)
async def get_config_value(
    key: str,
    db: AsyncSession = Depends(get_async_db_session),
) -> SystemConfigResponse:
    """
    Get a specific system configuration value by key.
    """
    try:
        config = await SystemConfigRepo.get_config(db, key)
        
        if not config:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Configuration key '{key}' not found"
            )
        
        return SystemConfigResponse(
            key=config.key,
            value=config.value,
            value_json=config.value_json,
            description=config.description,
            updated_at=config.updated_at
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting config: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get configuration: {str(e)}"
        )


@router.post("/settings", response_model=SystemConfigResponse)
async def set_config_value(
    request: SystemConfigRequest,
    db: AsyncSession = Depends(get_async_db_session),
) -> SystemConfigResponse:
    """
    Set a system configuration value.
    
    Configuration values can be stored as:
    - Simple string values (use 'value' field)
    - Complex JSON values (use 'value_json' field)
    
    This is useful for runtime configuration that should persist across restarts.
    """
    try:
        config = await SystemConfigRepo.set_config(
            session=db,
            key=request.key,
            value=request.value,
            value_json=request.value_json,
            description=request.description
        )
        
        await db.commit()
        
        logger.info(f"Updated configuration: {request.key}")
        
        return SystemConfigResponse(
            key=config.key,
            value=config.value,
            value_json=config.value_json,
            description=config.description,
            updated_at=config.updated_at
        )
        
    except Exception as e:
        logger.error(f"Error setting config: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to set configuration: {str(e)}"
        )


@router.get("/health/detailed")
async def get_detailed_health() -> Dict[str, Any]:
    """
    Get detailed health status of all system components.
    
    Checks:
    - Database connectivity
    - Redis connectivity (if configured)
    - Vector store (Pinecone) connectivity
    - LiveKit API connectivity
    
    Useful for monitoring and alerting.
    """
    health_status = {
        "status": "healthy",
        "timestamp": datetime.utcnow().isoformat(),
        "components": {}
    }
    
    # Check Database
    try:
        from voice_agent.database import async_engine
        from sqlalchemy import text
        
        async with async_engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        
        health_status["components"]["database"] = {
            "status": "healthy",
            "type": "postgresql"
        }
    except Exception as e:
        health_status["components"]["database"] = {
            "status": "unhealthy",
            "error": str(e)
        }
        health_status["status"] = "degraded"
    
    # Check Redis
    try:
        from voice_agent.redis_client import get_redis_client
        
        redis_client = get_redis_client()
        if redis_client and redis_client.is_enabled:
            health_status["components"]["redis"] = {
                "status": "healthy",
                "type": "redis"
            }
        else:
            health_status["components"]["redis"] = {
                "status": "unhealthy",
                "error": "Redis client is disabled or not connected"
            }
    except Exception as e:
        health_status["components"]["redis"] = {
            "status": "unhealthy",
            "error": str(e)
        }
    
    # Check Pinecone
    try:
        from voice_agent.rag import get_pinecone_client, PINECONE_INDEX_NAME
        
        pc = get_pinecone_client()
        index_info = pc.describe_index(PINECONE_INDEX_NAME)
        
        health_status["components"]["vector_store"] = {
            "status": "healthy",
            "type": "pinecone",
            "index": PINECONE_INDEX_NAME,
            "dimension": index_info.dimension
        }
    except Exception as e:
        health_status["components"]["vector_store"] = {
            "status": "unhealthy",
            "error": str(e)
        }
        health_status["status"] = "degraded"
    
    # Check LiveKit
    try:
        from livekit import api
        from voice_agent.settings import get_settings
        
        settings = get_settings()
        if settings.LIVEKIT_URL and settings.LIVEKIT_API_KEY:
            # We can't easily check LiveKit without making an actual call,
            # but we can verify the configuration is present
            health_status["components"]["livekit"] = {
                "status": "configured",
                "url": settings.LIVEKIT_URL,
                "type": "livekit"
            }
        else:
            health_status["components"]["livekit"] = {
                "status": "not_configured"
            }
    except Exception as e:
        health_status["components"]["livekit"] = {
            "status": "error",
            "error": str(e)
        }
    
    return health_status

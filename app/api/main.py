"""
FastAPI Application for Voice Agent Management API
Provides endpoints for call management, logs, DNC list, and knowledge base operations.
"""

import sys
import os
parent_dir = os.getcwd()
pkg = f"{parent_dir}/voice_agent"
if pkg not in sys.path:
    sys.path.insert(0, pkg)


import logging
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config.settings import get_settings
from voice_agent.database import init_database, engine
from app.api.routers import calls, logs, dnc, knowledge_base, system

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator:
    """
    Application lifespan manager.
    Handles startup and shutdown events.
    """
    # Startup
    logger.info("Starting up Voice Agent API...")
    try:
        # Initialize database tables if they don't exist
        init_database()
        logger.info("Database initialized successfully")
    except Exception as e:
        logger.error(f"Database initialization failed: {e}")
        raise
    
    yield
    
    # Shutdown
    logger.info("Shutting down Voice Agent API...")
    try:
        engine.dispose()
        logger.info("Database connections closed")
    except Exception as e:
        logger.error(f"Error during shutdown: {e}")


# Create FastAPI application
app = FastAPI(
    title="Voice Agent Management API",
    description="""
    API for managing voice agent operations including:
    - Outbound call initiation
    - Call listing and details retrieval
    - Audit log viewing
    - Do Not Call (DNC) list management
    - Call statistics
    - Knowledge base document management
    - Knowledge base querying
    """,
    version="2.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure appropriately for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Custom exception handlers
@app.exception_handler(Exception)
async def general_exception_handler(request, exc):
    """Handle general exceptions."""
    logger.error(f"Unhandled exception: {exc}", exc_info=True)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Internal server error"},
    )


# Include routers
app.include_router(
    calls.router,
    prefix="/api/v1/calls",
    tags=["calls"],
)

app.include_router(
    logs.router,
    prefix="/api/v1/logs",
    tags=["logs"],
)

app.include_router(
    dnc.router,
    prefix="/api/v1/dnc",
    tags=["dnc"],
)

app.include_router(
    knowledge_base.router,
    prefix="/api/v1/knowledge-base",
    tags=["knowledge-base"],
)

app.include_router(
    system.router,
    prefix="/api/v1/system",
    tags=["system"],
)


@app.get("/", tags=["health"])
async def root():
    """Root endpoint - API information."""
    settings = get_settings()
    return {
        "name": "Voice Agent Management API",
        "version": "2.0.0",
        "environment": settings.ENVIRONMENT,
        "docs_url": "/docs",
        "health_url": "/health",
    }


@app.get("/health", tags=["health"])
async def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "database": "connected",
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)

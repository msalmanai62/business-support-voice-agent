"""
FastAPI Application for Voice Agent Management API
Provides endpoints for call management, logs, DNC list, and knowledge base operations.
"""

import sys
import os
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Clean DATABASE_URL and DIRECT_URL to prevent psycopg2 from failing on invalid query options
for env_key in ["DATABASE_URL", "DIRECT_URL"]:
    val = os.environ.get(env_key)
    if val and "prepared_statement_cache_size" in val:
        if "?" in val:
            base_url, query_params = val.split("?", 1)
            cleaned_params = "&".join(
                p for p in query_params.split("&") if not p.startswith("prepared_statement_cache_size")
            )
            os.environ[env_key] = f"{base_url}?{cleaned_params}" if cleaned_params else base_url

parent_dir = os.getcwd()
pkg = f"{parent_dir}/voice_agent"
if pkg not in sys.path:
    sys.path.insert(0, pkg)


import logging
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
import os

from voice_agent.settings import get_settings
from voice_agent.database import _async_engine, init_async_database
from app.api.routers import calls, logs, dnc, knowledge_base, system, consultations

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
        await init_async_database()
        logger.info("Database initialized successfully")
    except Exception as e:
        logger.error(f"Database initialization failed: {e}")
        raise
    
    yield
    
    # Shutdown
    logger.info("Shutting down Voice Agent API...")
    try:
        await _async_engine.dispose()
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


# Mount static files
# static_dir = os.path.join(os.path.dirname(__file__), "..", "static")
# if os.path.exists(static_dir):
#     app.mount("/static", StaticFiles(directory=static_dir), name="static")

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

app.include_router(
    consultations.router,
    prefix="/api/v1",
    tags=["consultations"],
)


# @app.get("/", tags=["health"])
# async def root():
#     """Root endpoint - Serve the frontend application."""
#     index_file = os.path.join(static_dir, "index.html")
#     if os.path.exists(index_file):
#         return FileResponse(index_file)
    
#     # Fallback to API info if frontend not built
#     settings = get_settings()
#     return {
#         "name": "Voice Agent Management API",
#         "version": "2.0.0",
#         "environment": settings.ENVIRONMENT,
#         "docs_url": "/docs",
#         "health_url": "/health",
#         "frontend": "Not built - please ensure static/index.html exists"
#     }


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

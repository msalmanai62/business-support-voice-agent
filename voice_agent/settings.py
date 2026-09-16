"""
Application Settings and Configuration
"""

import os
from typing import Optional
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings loaded from environment variables"""
    
    # Application
    APP_NAME: str = "Business Support Voice Agent"
    APP_VERSION: str = "2.0.0"
    ENVIRONMENT: str = "development"
    DEBUG: bool = False
    LOG_LEVEL: str = "INFO"
    SQLALCHEMY_ECHO: bool = False
    
    # Database
    DATABASE_URL: Optional[str] = None
    DB_HOST: str = "localhost"
    DB_PORT: int = 5432
    DB_NAME: str = "voice_agent"
    DB_USER: str = "voice_agent"
    DB_PASSWORD: str = "voice_agent"
    
    # Redis
    REDIS_URL: Optional[str] = None
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_DB: int = 0
    REDIS_PASSWORD: Optional[str] = None
    
    # LiveKit
    LIVEKIT_URL: str = ""
    LIVEKIT_API_KEY: str = ""
    LIVEKIT_API_SECRET: str = ""
    SIP_TRUNK_ID: Optional[str] = None
    
    # AI Services
    OPENAI_API_KEY: str = ""
    CARTESIA_API_KEY: str = ""
    DEEPGRAM_API_KEY: str = ""
    
    # AWS Configuration
    AWS_ACCESS_KEY_ID: str = ""
    AWS_SECRET_ACCESS_KEY: str = ""
    AWS_REGION: str = "us-east-1"
    
    # Pinecone (RAG)
    PINECONE_API_KEY: str = ""
    PINECONE_INDEX_NAME: str = "voice-agent-kb"
    PINECONE_CLOUD: str = "aws"
    PINECONE_REGION: str = "us-east-1"
    
    # RAG Configuration
    RAG_CHUNK_SIZE: int = 1000
    RAG_CHUNK_OVERLAP: int = 200
    RAG_MIN_SCORE: float = 0.4
    RAG_TOP_K: int = 5
    
    # Telephony
    TRANSFER_PHONE_NUMBER: Optional[str] = None
    TWILIO_ACCOUNT_SID: Optional[str] = None
    TWILIO_AUTH_TOKEN: Optional[str] = None
    TRUNK_SID: Optional[str] = None
    TWILIO_NUMBER: Optional[str] = None
    
    # Organization
    ORG_NAME: str = "Codingtron Private Limited"
    ORG_DESCRIPTION: str = "DevOps and Cloud Solutions"
    CALLBACK_NUMBER: Optional[str] = None
    
    # Agent Configuration
    OUTBOUND_RING_TIMEOUT_SECONDS: int = 30
    VOICE_AGENT_DEV_MODE: bool = True

    # Timezone used for all consultation scheduling, availability checking,
    # and date/time reasoning.  Must be a valid IANA tz name (e.g.
    # "America/New_York", "Europe/London", "Asia/Karachi").
    # Defaults to "UTC" when the env var is not set.
    BUSINESS_TIMEZONE: str = "UTC"
    
    # Retry Policy Defaults
    DEFAULT_MAX_ATTEMPTS: int = 3
    DEFAULT_RETRY_INTERVAL_MINUTES: int = 60
    DEFAULT_TIMEBOX_HOURS: int = 48
    
    @property
    def database_url(self) -> str:
        """Get database URL, building from components if not set"""
        if self.DATABASE_URL:
            return self.DATABASE_URL
        return f"postgresql+asyncpg://{self.DB_USER}:{self.DB_PASSWORD}@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"
    
    @property
    def sync_database_url(self) -> str:
        """Get sync database URL for SQLAlchemy sync operations"""
        if self.DATABASE_URL:
            # Convert async URL to sync if needed
            url = self.DATABASE_URL
            if url.startswith("postgresql+asyncpg://"):
                return url.replace("postgresql+asyncpg://", "postgresql://", 1)
            return url
        return f"postgresql://{self.DB_USER}:{self.DB_PASSWORD}@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"
    
    class Config:
        env_file = ".env"
        case_sensitive = True
        extra = "ignore"


# Global settings instance
_settings: Optional[Settings] = None


def get_settings() -> Settings:
    """Get or create global settings instance"""
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reload_settings() -> Settings:
    """Reload settings from environment"""
    global _settings
    _settings = Settings()
    return _settings

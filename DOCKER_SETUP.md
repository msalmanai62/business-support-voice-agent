# Docker Setup Summary

This document provides a summary of the Docker configuration for the AI Business Support Voice Agent.

## Files Created/Modified

### 1. **Main Dockerfile** (`Dockerfile`)
- Production-ready Dockerfile for FastAPI application
- Uses Python 3.12 slim base image
- UV package manager for dependency installation
- Gunicorn with Uvicorn workers for production serving
- Health checks and security best practices
- Non-privileged user execution

### 2. **Voice Agent Dockerfile** (`voice_agent/Dockerfile`)
- Production-ready Dockerfile for Voice Agent
- Uses Python 3.12 slim base image
- UV package manager for dependency installation
- Pre-downloads ML models during build (`uv run voice_agent/agent.py download-files`)
- Runs agent with `uv run voice_agent/agent.py start`
- Non-privileged user execution

### 3. **Docker Compose** (`docker-compose.yml`)
- Development/standard Docker Compose configuration
- Services: PostgreSQL, Redis, FastAPI, Voice Agent
- Environment variable substitution with defaults
- Health checks for all services
- Proper service dependencies
- Logging configuration
- Network isolation

### 4. **Production Docker Compose** (`docker-compose.prod.yml`)
- Production-optimized configuration
- `restart: always` policy
- Fixed container names with `-prod` suffix
- Optimized Redis memory settings (512MB)
- Production logging configuration
- No external port exposure for internal services

### 5. **Environment Files**
- **`.env.docker.example`**: Template for Docker environment variables
- **`.dockerignore`**: Files to exclude from Docker builds

### 6. **Deployment Script** (`deploy.sh`)
- Interactive deployment script
- Common operations: start, stop, init, logs, rebuild
- Full deployment automation
- Service health checks

### 7. **Documentation** (`DOCKER.md`)
- Comprehensive Docker deployment guide
- Troubleshooting tips
- Performance tuning
- Security best practices
- Backup and recovery procedures

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    Docker Network                            │
│                  voice-agent-network                         │
└─────────────────────────────────────────────────────────────┘
        │                    │                    │
        │                    │                    │
┌───────▼────────┐  ┌───────▼────────┐  ┌───────▼────────┐
│   PostgreSQL    │  │     Redis      │  │     FastAPI     │
│   Port: 5432    │  │   Port: 6379   │  │   Port: 8000    │
│   (external)    │  │   (external)   │  │   (external)    │
│   Port: 5432    │  │   Port: 6379   │  │   Port: 8000    │
│   (internal)    │  │   (internal)   │  │   (internal)    │
└─────────────────┘  └─────────────────┘  └─────────────────┘
        │                    │                    │
        └────────────────────┴────────────────────┘
                                       │
                              ┌────────▼────────┐
                              │  Voice Agent    │
                              │  (no ports)     │
                              └─────────────────┘
```

## Service Details

### PostgreSQL
- **Image**: postgres:15-alpine
- **Port**: 5432 (host), 5432 (internal)
- **Volume**: postgres_data
- **Health Check**: pg_isready
- **Environment**: DB_NAME, DB_USER, DB_PASSWORD

### Redis
- **Image**: redis:7-alpine
- **Port**: 6379
- **Volume**: redis_data
- **Memory**: 256MB (dev), 512MB (prod)
- **Eviction Policy**: allkeys-lru
- **Health Check**: redis-cli ping

### FastAPI
- **Build**: From Dockerfile
- **Port**: 8000
- **Workers**: 4 (configurable via WEB_CONCURRENCY)
- **Server**: Gunicorn + UvicornWorker
- **Health Check**: HTTP /health endpoint
- **Dependencies**: PostgreSQL, Redis

### Voice Agent
- **Build**: From voice_agent/Dockerfile
- **Command**: uv run voice_agent/agent.py start
- **Pre-download**: uv run voice_agent/agent.py download-files
- **Dependencies**: PostgreSQL, Redis
- **No external ports** (internal communication only)

## Quick Start Commands

### 1. Setup Environment
```bash
cp .env.docker.example .env
# Edit .env with your configuration
```

### 2. Start Services
```bash
docker-compose up -d
```

### 3. Initialize Database
```bash
docker-compose exec fastapi uv run python scripts/init_db.py
docker-compose exec fastapi uv run python scripts/setup_default_business_hours.py
```

### 4. Check Status
```bash
docker-compose ps
```

### 5. Access Services
- Web Dashboard: http://localhost:8000
- API Documentation: http://localhost:8000/docs
- PostgreSQL: localhost:5432
- Redis: localhost:6379

## Production Deployment

### Using Production Compose File
```bash
docker-compose -f docker-compose.prod.yml up -d
```

### Using Deployment Script
```bash
./deploy.sh deploy
```

## Environment Variables

### Required Variables
- `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`
- `OPENAI_API_KEY`
- `PINECONE_API_KEY`, `PINECONE_INDEX_NAME`
- `DB_NAME`, `DB_USER`, `DB_PASSWORD`

### Optional Variables
- `CARTESIA_API_KEY`, `DEEPGRAM_API_KEY`, `GOOGLE_API_KEY`
- `TRANSFER_PHONE_NUMBER`
- `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TRUNK_SID`, `TWILIO_NUMBER`
- `WEB_CONCURRENCY` (default: 4)
- `LOG_LEVEL` (default: INFO)
- `ENVIRONMENT` (default: production)

## Key Features

### 1. **Separation of Concerns**
- FastAPI handles web API and dashboard
- Voice Agent handles telephony operations
- Database and Redis as shared services

### 2. **Production Ready**
- Health checks for all services
- Graceful shutdown handling
- Logging with rotation
- Non-privileged user execution
- Resource limits

### 3. **Scalability**
- Can scale FastAPI instances
- Can scale Voice Agent instances
- Connection pooling in database
- Redis caching

### 4. **Development Friendly**
- Hot reload in development
- Easy configuration with .env files
- Interactive deployment script
- Comprehensive logging

### 5. **Security**
- Non-root user execution
- Network isolation
- Environment variable management
- No sensitive data in images

## Configuration Updates Made

### Database Configuration
- Updated `app/config/settings.py` to support async database URLs
- Updated `voice_agent/database.py` to handle Docker DATABASE_URL properly
- Both sync and async database URL handling

### Docker Ignore Files
- Main `.dockerignore` for FastAPI build
- Voice agent `.dockerignore` for agent build
- Excludes unnecessary files to reduce image size

## Troubleshooting

### Build Issues
```bash
# Clean build
docker-compose build --no-cache

# Check build logs
docker-compose build fastapi
```

### Runtime Issues
```bash
# Check logs
docker-compose logs -f <service>

# Restart service
docker-compose restart <service>

# Enter container for debugging
docker-compose exec <service> bash
```

### Database Issues
```bash
# Check database connection
docker-compose exec postgres psql -U voice_agent -d voice_agent

# Reinitialize database
docker-compose exec fastapi uv run python scripts/init_db.py
```

## Performance Tuning

### Gunicorn Workers
Adjust based on CPU cores:
```bash
# In .env
WEB_CONCURRENCY=8  # Formula: 2 * CPU cores + 1
```

### Database Pooling
Current settings in `voice_agent/database.py`:
- Pool size: 20
- Max overflow: 30
- Pool timeout: 30s
- Pool recycle: 3600s

### Redis Memory
Adjust in docker-compose.yml:
```yaml
redis:
  command: redis-server --maxmemory 1gb --maxmemory-policy allkeys-lru
```

## Security Recommendations

1. **Never commit .env files**
2. **Use strong passwords** for database
3. **Enable SSL/TLS** for production
4. **Use reverse proxy** (nginx) for FastAPI
5. **Regular security updates** of base images
6. **Network segmentation** in production
7. **Resource limits** to prevent DoS

## Backup Strategy

### Database Backup
```bash
docker-compose exec postgres pg_dump -U voice_agent voice_agent > backup.sql
```

### Volume Backup
```bash
docker run --rm -v voice-agent-postgres-data:/data -v $(pwd):/backup alpine tar czf /backup/postgres-backup.tar.gz /data
```

### Automated Backups
Consider using cron jobs or external backup services for production.

## Monitoring

### Health Checks
```bash
# Manual health check
curl http://localhost:8000/health

# Docker health status
docker-compose ps
```

### Resource Monitoring
```bash
docker stats
```

### Log Monitoring
```bash
docker-compose logs -f
```

## Next Steps

1. **Configure Environment**: Fill in .env with actual values
2. **Test Locally**: Run docker-compose up -d
3. **Initialize Database**: Run init scripts
4. **Test Services**: Verify all services are healthy
5. **Deploy to Production**: Use docker-compose.prod.yml
6. **Set Up Monitoring**: Configure monitoring and alerting
7. **Configure Backups**: Set up automated backup strategy
8. **Security Audit**: Review security configurations

## Support

For detailed information, see:
- `DOCKER.md` - Comprehensive deployment guide
- `README.md` - Project documentation
- Docker documentation: https://docs.docker.com/
- Docker Compose documentation: https://docs.docker.com/compose/

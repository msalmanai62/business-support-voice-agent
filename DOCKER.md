# Docker Deployment Guide

This guide explains how to deploy the AI Business Support Voice Agent using Docker and Docker Compose.

## Prerequisites

- Docker 20.10+
- Docker Compose 2.0+
- Valid environment variables for all required services

## Quick Start

### 1. Configure Environment Variables

Copy the example environment file and fill in your actual values:

```bash
cp .env.docker.example .env
```

Edit `.env` with your actual configuration:

```bash
nano .env
```

**Required Variables:**
- `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`
- `OPENAI_API_KEY`
- `PINECONE_API_KEY`, `PINECONE_INDEX_NAME`
- `DB_NAME`, `DB_USER`, `DB_PASSWORD`

### 2. Start All Services

```bash
docker-compose up -d
```

This will start:
- PostgreSQL (port 5432)
- Redis (port 6379)
- FastAPI (port 8000)
- Voice Agent

### 3. Initialize Database

Run the database initialization script:

```bash
docker-compose exec fastapi uv run python scripts/init_db.py
```

Setup default business hours:

```bash
docker-compose exec fastapi uv run python scripts/setup_default_business_hours.py
```

### 4. Verify Services

Check that all services are running:

```bash
docker-compose ps
```

Check logs:

```bash
docker-compose logs -f
```

Access the web dashboard at `http://localhost:8000`

## Production Deployment

For production deployment, use the production-specific compose file:

```bash
docker-compose -f docker-compose.prod.yml up -d
```

The production configuration includes:
- `restart: always` policy
- Optimized Redis memory settings
- Fixed container names with `-prod` suffix
- Production logging configuration
- Health checks with proper startup periods

## Service Details

### FastAPI Service

- **Port**: 8000
- **Workers**: 4 (configurable via `WEB_CONCURRENCY`)
- **Health Check**: `http://localhost:8000/health`
- **Dependencies**: PostgreSQL, Redis

### Voice Agent Service

- **Dependencies**: PostgreSQL, Redis
- **Pre-downloads**: ML models during build
- **Command**: `uv run voice_agent/agent.py start`

### PostgreSQL

- **Version**: 15 Alpine
- **Port**: 5432 (host), 5432 (internal)
- **Data Volume**: `postgres_data`
- **Health Check**: `pg_isready`

### Redis

- **Version**: 7 Alpine
- **Port**: 6379
- **Data Volume**: `redis_data`
- **Memory Limit**: 256MB (dev), 512MB (prod)
- **Eviction Policy**: `allkeys-lru`

## Common Operations

### View Logs

```bash
# All services
docker-compose logs -f

# Specific service
docker-compose logs -f fastapi
docker-compose logs -f voice-agent
```

### Restart Services

```bash
# All services
docker-compose restart

# Specific service
docker-compose restart fastapi
```

### Stop Services

```bash
docker-compose down
```

### Stop and Remove Volumes

```bash
docker-compose down -v
```

### Rebuild Services

```bash
# Rebuild specific service
docker-compose build fastapi
docker-compose up -d fastapi

# Rebuild all services
docker-compose build --no-cache
docker-compose up -d
```

### Run Commands in Containers

```bash
# FastAPI container
docker-compose exec fastapi uv run python scripts/ingest_documents.py list

# Voice Agent container
docker-compose exec voice-agent uv run python scripts/check_business_hours.py
```

### Access Database

```bash
docker-compose exec postgres psql -U voice_agent -d voice_agent
```

### Access Redis

```bash
docker-compose exec redis redis-cli
```

## Scaling

### Scale FastAPI Workers

For higher load, you can scale the FastAPI service:

```bash
docker-compose up -d --scale fastapi=3
```

This will run 3 instances of the FastAPI service behind a load balancer (you'll need to configure a load balancer like nginx).

### Scale Voice Agent Workers

For handling more concurrent calls:

```bash
docker-compose up -d --scale voice-agent=3
```

## Monitoring

### Health Checks

```bash
# Check service health
docker-compose ps

# Manual health check
curl http://localhost:8000/health
```

### Resource Usage

```bash
docker stats
```

## Troubleshooting

### Service Won't Start

1. Check logs: `docker-compose logs <service>`
2. Verify environment variables: `docker-compose config`
3. Check port conflicts: `netstat -tulpn | grep <port>`

### Database Connection Issues

1. Verify PostgreSQL is healthy: `docker-compose ps postgres`
2. Check database logs: `docker-compose logs postgres`
3. Test connection: `docker-compose exec fastapi uv run python -c "from voice_agent.database import init_database; init_database()"`

### Voice Agent Issues

1. Check LiveKit credentials in `.env`
2. Verify network connectivity to LiveKit
3. Check agent logs: `docker-compose logs voice-agent`

### Memory Issues

1. Check Redis memory: `docker-compose exec redis redis-cli INFO memory`
2. Adjust Redis maxmemory in docker-compose.yml
3. Reduce Gunicorn workers: `WEB_CONCURRENCY=2`

## Security Best Practices

1. **Never commit `.env` files** to version control
2. **Use strong passwords** for database and Redis
3. **Restrict port exposure** in production (use reverse proxy)
4. **Enable SSL/TLS** for production deployments
5. **Regular updates** of base images and dependencies
6. **Network isolation** - use separate networks for different services
7. **Resource limits** - set memory and CPU limits in docker-compose.yml

## Backup and Recovery

### Database Backup

```bash
docker-compose exec postgres pg_dump -U voice_agent voice_agent > backup.sql
```

### Database Restore

```bash
cat backup.sql | docker-compose exec -T postgres psql -U voice_agent voice_agent
```

### Volume Backup

```bash
docker run --rm -v voice-agent-postgres-data:/data -v $(pwd):/backup alpine tar czf /backup/postgres-backup.tar.gz /data
```

## Performance Tuning

### Gunicorn Workers

Adjust based on CPU cores (formula: `2 * CPU cores + 1`):

```bash
# In .env
WEB_CONCURRENCY=8
```

### PostgreSQL

Adjust PostgreSQL configuration in docker-compose.yml:

```yaml
postgres:
  command: postgres -c shared_buffers=256MB -c max_connections=200
```

### Redis

Adjust memory limits based on usage:

```yaml
redis:
  command: redis-server --maxmemory 1gb --maxmemory-policy allkeys-lru
```

## Support

For issues related to:
- **Docker**: [Docker Documentation](https://docs.docker.com/)
- **Docker Compose**: [Compose Documentation](https://docs.docker.com/compose/)
- **LiveKit Agents**: [LiveKit Docs](https://docs.livekit.io/agents/)
- **Application**: Check application logs and documentation

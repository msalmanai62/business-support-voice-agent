# Use the official Python base image with UV
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS base

# Prevent Python from buffering stdout and stderr
ENV PYTHONUNBUFFERED=1

# Install basic compiler tools if native modules require compilation
RUN apt-get update && apt-get install -y \
    gcc \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Set working directory inside the container
WORKDIR /app

# Copy dependency specifications first for optimal layer caching
COPY pyproject.toml uv.lock README.md ./

# Install project dependencies
RUN uv sync --frozen --no-dev

# Copy application and helper modules
COPY app/ ./app/
COPY voice_agent/ ./voice_agent/

# Expose port 8000 for the FastAPI web server
EXPOSE 8000

# Start FastAPI application using Uvicorn
CMD ["uv", "run", "uvicorn", "app.api.main:app", "--host", "0.0.0.0", "--port", "8000"]

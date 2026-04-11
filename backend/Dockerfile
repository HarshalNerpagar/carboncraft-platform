# ===========================================
# CarbonCraft FastAPI Backend Dockerfile
# ===========================================
FROM python:3.11-slim as builder

# Install build dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Create virtual environment
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Copy requirements and constraints
WORKDIR /app
COPY requirements.txt constraints.txt ./

# Install dependencies with constraints to prevent version conflicts
# Use extra-index-url to get PyTorch from CPU-only index while allowing
# dependencies like networkx to be resolved from standard PyPI
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir \
        --constraint constraints.txt \
        --extra-index-url https://download.pytorch.org/whl/cpu \
        -r requirements.txt

# ===========================================
# Production Stage
# ===========================================
FROM python:3.11-slim as production

# Install runtime dependencies including Node.js for Claude CLI
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    curl \
    ca-certificates \
    gnupg \
    && mkdir -p /etc/apt/keyrings \
    && curl -fsSL https://deb.nodesource.com/gpgkey/nodesource-repo.gpg.key | gpg --dearmor -o /etc/apt/keyrings/nodesource.gpg \
    && echo "deb [signed-by=/etc/apt/keyrings/nodesource.gpg] https://deb.nodesource.com/node_20.x nodistro main" | tee /etc/apt/sources.list.d/nodesource.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends nodejs \
    && npm install -g @anthropic-ai/claude-code \
    && rm -rf /var/lib/apt/lists/* \
    && apt-get clean

# Create non-root user for security
RUN groupadd --gid 1000 appgroup && \
    useradd --uid 1000 --gid appgroup --shell /bin/bash --create-home appuser

# Copy virtual environment from builder
COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Set working directory
WORKDIR /app

# Copy application code
COPY --chown=appuser:appgroup . .

# Create necessary directories
RUN mkdir -p /app/uploads /app/logs && \
    chown -R appuser:appgroup /app/uploads /app/logs

# Switch to non-root user
USER appuser

# Expose port
EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# Start with Gunicorn + single Uvicorn async worker
#
# WHY 1 WORKER: FastAPI + Uvicorn uses async I/O (asyncpg, httpx, WebSocket).
# A single async worker handles thousands of concurrent connections efficiently.
# Multiple workers break WebSocket because each worker has its own in-memory
# connection manager — a webhook hitting Worker 5 can't reach a WebSocket on
# Worker 1. CPU-heavy work (AI) is offloaded to the claude-agent container.
#
# WHY NO TIMEOUT: WebSocket connections are long-lived by design. The default
# --timeout kills workers holding WebSocket connections after 120s.
#
# WHY NO MAX-REQUESTS: Worker recycling drops all WebSocket connections.
# Docker restart: unless-stopped handles crash recovery.
CMD ["gunicorn", "app.main:app", \
     "--bind", "0.0.0.0:8000", \
     "--workers", "1", \
     "--worker-class", "uvicorn.workers.UvicornWorker", \
     "--timeout", "0", \
     "--keep-alive", "75", \
     "--graceful-timeout", "30", \
     "--access-logfile", "-", \
     "--error-logfile", "-", \
     "--capture-output"]

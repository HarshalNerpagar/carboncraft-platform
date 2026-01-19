# ===========================================
# Claude Agent Service Dockerfile
# ===========================================

# Build Stage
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

# Install dependencies
WORKDIR /build
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# ===========================================
# Production Stage
# ===========================================
FROM python:3.11-slim

# Install runtime dependencies including cron for daily learning and Node.js for Claude CLI
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    curl \
    ca-certificates \
    cron \
    gnupg \
    && curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*

# Install Claude Code CLI globally
RUN npm install -g @anthropic-ai/claude-code

# Copy virtual environment from builder
COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Set working directory
WORKDIR /app

# Copy application code
COPY app/ ./app/

# Copy MCP config for Claude CLI tools
COPY mcp_config.json ./mcp_config.json

# Copy scripts for daily learning
COPY scripts/ ./scripts/

# Copy training directory structure
COPY training/ ./training/

# Create directories and set permissions
RUN mkdir -p /app/logs /app/training/learning_history /app/training/claude_md_history /root/.claude && \
    chmod +x /app/scripts/*.py 2>/dev/null || true

# Install crontab for daily learning (runs as root for cron)
COPY scripts/crontab /etc/cron.d/claude-learning
RUN chmod 0644 /etc/cron.d/claude-learning && \
    crontab /etc/cron.d/claude-learning

# Create startup script that exports environment variables for cron
RUN echo '#!/bin/bash\n\
# Export environment variables to file for cron jobs\n\
printenv | grep -E "^(ANTHROPIC|DATABASE|REDIS|BACKEND|INTERNAL|CLAUDE|LOG)" > /app/env.sh\n\
sed -i "s/^/export /" /app/env.sh\n\
chmod 600 /app/env.sh\n\
# Start cron daemon in background\n\
cron\n\
# Start the main application\n\
exec python -m uvicorn app.main:app --host 0.0.0.0 --port 8001\n\
' > /app/start.sh && chmod +x /app/start.sh

# Environment
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONPATH=/app

# Port
EXPOSE 8001

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD curl -f http://localhost:8001/health || exit 1

# Start with startup script (cron + uvicorn)
CMD ["/app/start.sh"]

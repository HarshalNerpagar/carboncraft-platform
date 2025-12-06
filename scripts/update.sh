#!/bin/bash
# ===========================================
# CarbonCraft Update Script
# ===========================================
# Pull latest code and rebuild containers

set -e

# Configuration
PROJECT_DIR="/opt/carboncraft"
LOG_FILE="$PROJECT_DIR/logs/update.log"
GITHUB_USERNAME="${GITHUB_USERNAME:-HarshalNerpagar}"
GITHUB_TOKEN="${GITHUB_TOKEN}"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Log function
log() {
    echo -e "[$(date '+%Y-%m-%d %H:%M:%S')] $1" | tee -a "$LOG_FILE"
}

log "${GREEN}Starting CarbonCraft update...${NC}"

cd "$PROJECT_DIR"

# Pull latest backend code
log "${YELLOW}Updating backend...${NC}"
cd "$PROJECT_DIR/backend"
git pull origin main 2>> "$LOG_FILE" || log "${RED}Backend pull failed${NC}"

# Pull latest dashboard code
log "${YELLOW}Updating dashboard...${NC}"
cd "$PROJECT_DIR/dashboard"
git pull origin main 2>> "$LOG_FILE" || log "${RED}Dashboard pull failed${NC}"

# Pull latest website code
log "${YELLOW}Updating website...${NC}"
cd "$PROJECT_DIR/website"
git pull origin main 2>> "$LOG_FILE" || log "${RED}Website pull failed${NC}"

cd "$PROJECT_DIR"

# Rebuild and restart containers
log "${YELLOW}Rebuilding containers...${NC}"
docker compose build --no-cache 2>> "$LOG_FILE"

log "${YELLOW}Restarting services...${NC}"
docker compose up -d 2>> "$LOG_FILE"

# Run database migrations
log "${YELLOW}Running database migrations...${NC}"
docker compose exec -T backend alembic upgrade head 2>> "$LOG_FILE" || log "${RED}Migration failed${NC}"

# Health check
log "${YELLOW}Checking service health...${NC}"
sleep 10

if curl -sf http://localhost:8000/health > /dev/null 2>&1; then
    log "${GREEN}Backend: healthy${NC}"
else
    log "${RED}Backend: unhealthy${NC}"
fi

if curl -sf http://localhost:3000 > /dev/null 2>&1; then
    log "${GREEN}Dashboard: healthy${NC}"
else
    log "${RED}Dashboard: unhealthy${NC}"
fi

if curl -sf http://localhost:3001 > /dev/null 2>&1; then
    log "${GREEN}Website: healthy${NC}"
else
    log "${RED}Website: unhealthy${NC}"
fi

log "${GREEN}Update completed!${NC}"

# Show container status
docker compose ps

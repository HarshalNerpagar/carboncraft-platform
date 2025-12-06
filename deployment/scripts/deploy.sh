#!/bin/bash
# ===========================================
# CarbonCraft Initial Deployment Script
# ===========================================
# Run this script on the VPS after uploading the deployment folder

set -e

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

echo -e "${BLUE}=========================================${NC}"
echo -e "${BLUE}  CarbonCraft CISS Deployment Script    ${NC}"
echo -e "${BLUE}=========================================${NC}"

# Configuration
PROJECT_DIR="/opt/carboncraft"
GITHUB_USERNAME="HarshalNerpagar"
GITHUB_TOKEN="${GITHUB_TOKEN}"

# Check if running as root
if [ "$EUID" -ne 0 ]; then
    echo -e "${RED}Please run as root${NC}"
    exit 1
fi

# Check for GitHub token
if [ -z "$GITHUB_TOKEN" ]; then
    echo -e "${YELLOW}Enter your GitHub Personal Access Token:${NC}"
    read -s GITHUB_TOKEN
fi

echo -e "\n${GREEN}[1/8] Updating system...${NC}"
apt update && apt upgrade -y

echo -e "\n${GREEN}[2/8] Configuring firewall...${NC}"
ufw allow 22/tcp    # SSH
ufw allow 80/tcp    # HTTP
ufw allow 443/tcp   # HTTPS
ufw --force enable
ufw status

echo -e "\n${GREEN}[3/8] Installing fail2ban...${NC}"
apt install -y fail2ban
systemctl enable fail2ban
systemctl start fail2ban

echo -e "\n${GREEN}[4/8] Verifying Docker...${NC}"
docker --version
docker compose version

echo -e "\n${GREEN}[5/8] Creating directory structure...${NC}"
mkdir -p $PROJECT_DIR/{backend,dashboard,website,config,backups,logs,scripts}

echo -e "\n${GREEN}[6/8] Cloning repositories...${NC}"

# Clone backend from Whatsapp_Automation repo
echo -e "${YELLOW}Cloning backend...${NC}"
if [ -d "$PROJECT_DIR/backend/.git" ]; then
    cd $PROJECT_DIR/backend && git pull
else
    rm -rf $PROJECT_DIR/backend/*
    git clone --depth 1 https://${GITHUB_TOKEN}@github.com/${GITHUB_USERNAME}/Whatsapp_Automation.git /tmp/wa_temp
    cp -r /tmp/wa_temp/backend/* $PROJECT_DIR/backend/
    rm -rf /tmp/wa_temp
fi

# Clone dashboard (frontend folder from Whatsapp_Automation)
echo -e "${YELLOW}Cloning dashboard...${NC}"
if [ -d "$PROJECT_DIR/dashboard/.git" ]; then
    cd $PROJECT_DIR/dashboard && git pull
else
    rm -rf $PROJECT_DIR/dashboard/*
    git clone --depth 1 https://${GITHUB_TOKEN}@github.com/${GITHUB_USERNAME}/Whatsapp_Automation.git /tmp/wa_temp2
    cp -r /tmp/wa_temp2/frontend/* $PROJECT_DIR/dashboard/
    rm -rf /tmp/wa_temp2
fi

# Clone website (NextJS_NEW repo)
echo -e "${YELLOW}Cloning website...${NC}"
if [ -d "$PROJECT_DIR/website/.git" ]; then
    cd $PROJECT_DIR/website && git pull
else
    rm -rf $PROJECT_DIR/website/*
    git clone --depth 1 https://${GITHUB_TOKEN}@github.com/${GITHUB_USERNAME}/NextJS_NEW.git $PROJECT_DIR/website
fi

echo -e "\n${GREEN}[7/8] Copying configuration files...${NC}"
# Copy Dockerfiles to project directories
cp $PROJECT_DIR/deployment/backend/Dockerfile $PROJECT_DIR/backend/
cp $PROJECT_DIR/deployment/dashboard/Dockerfile $PROJECT_DIR/dashboard/
cp $PROJECT_DIR/deployment/dashboard/nginx.conf $PROJECT_DIR/dashboard/
cp $PROJECT_DIR/deployment/website/Dockerfile $PROJECT_DIR/website/

# Copy docker-compose and .env
cp $PROJECT_DIR/deployment/docker-compose.yml $PROJECT_DIR/
cp $PROJECT_DIR/deployment/.env $PROJECT_DIR/
cp -r $PROJECT_DIR/deployment/config/* $PROJECT_DIR/config/
cp $PROJECT_DIR/deployment/scripts/* $PROJECT_DIR/scripts/
chmod +x $PROJECT_DIR/scripts/*.sh

echo -e "\n${GREEN}[8/8] Building and starting containers...${NC}"
cd $PROJECT_DIR

# Build all containers
docker compose build

# Start containers
docker compose up -d

# Wait for services to be ready
echo -e "${YELLOW}Waiting for services to start...${NC}"
sleep 30

# Run database migrations
echo -e "${YELLOW}Running database migrations...${NC}"
docker compose exec -T backend alembic upgrade head || echo -e "${RED}Migrations may have failed - check manually${NC}"

# Setup cron job for backups
echo -e "\n${GREEN}Setting up backup cron job...${NC}"
(crontab -l 2>/dev/null | grep -v "backup.sh"; echo "0 2 * * * $PROJECT_DIR/scripts/backup.sh") | crontab -

# Final status check
echo -e "\n${BLUE}=========================================${NC}"
echo -e "${BLUE}  Deployment Status                      ${NC}"
echo -e "${BLUE}=========================================${NC}"

docker compose ps

echo -e "\n${GREEN}Health Checks:${NC}"
curl -sf http://localhost:8000/health && echo -e "${GREEN}Backend: OK${NC}" || echo -e "${RED}Backend: FAILED${NC}"
curl -sf http://localhost:80 > /dev/null 2>&1 && echo -e "${GREEN}Dashboard: OK${NC}" || echo -e "${RED}Dashboard: FAILED${NC}"
curl -sf http://localhost:3000 > /dev/null 2>&1 && echo -e "${GREEN}Website: OK${NC}" || echo -e "${RED}Website: FAILED${NC}"

echo -e "\n${BLUE}=========================================${NC}"
echo -e "${GREEN}Deployment Complete!${NC}"
echo -e "${BLUE}=========================================${NC}"

echo -e "\n${YELLOW}NEXT STEPS:${NC}"
echo -e "1. Add DNS records in Cloudflare:"
echo -e "   - A record: api-test → 207.180.211.24"
echo -e "   - A record: dashboard-test → 207.180.211.24"
echo -e "   - A record: test → 207.180.211.24"
echo -e ""
echo -e "2. After DNS propagates, test:"
echo -e "   - https://api-test.carboncraft.in/health"
echo -e "   - https://dashboard-test.carboncraft.in"
echo -e "   - https://test.carboncraft.in"
echo -e ""
echo -e "3. Update WhatsApp webhook URL in Meta Developer Console:"
echo -e "   - https://api-test.carboncraft.in/api/v1/webhooks/whatsapp"

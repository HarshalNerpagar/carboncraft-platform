# CarbonCraft CISS - Server Deployment Guide

## Overview

This guide deploys the CarbonCraft WhatsApp Automation System to your Contabo VPS with:

| Service | Port | Domain (Test) |
|---------|------|---------------|
| FastAPI Backend | 8000 | api-test.carboncraft.in |
| Vite Dashboard | 80 (nginx) | dashboard-test.carboncraft.in |
| NextJS Website | 3000 | test.carboncraft.in |
| PostgreSQL | 5432 | Internal only |
| Redis | 6379 | Internal only |
| Caddy (SSL) | 80, 443 | Reverse proxy |

---

## Pre-Deployment Checklist

- [x] VPS IP: `207.180.211.24`
- [x] Root password: Available in credentials.txt
- [x] GitHub repos accessible
- [x] All API credentials ready
- [ ] DNS records configured in Cloudflare

---

## Step 1: Upload Deployment Files to VPS

Run this from your Mac terminal:

```bash
# Upload the entire deployment folder to VPS
cd /Users/king/Documents/Whatsapp_Automation
scp -r deployment root@207.180.211.24:/opt/carboncraft/
```

---

## Step 2: SSH into VPS

```bash
ssh root@207.180.211.24
# Password: Ufabv5Qv2eEz60QETrb99oo
```

---

## Step 3: Run the Deployment Script

```bash
cd /opt/carboncraft
export GITHUB_TOKEN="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"
chmod +x deployment/scripts/*.sh
./deployment/scripts/deploy.sh
```

This script will:
1. Update the system and configure firewall
2. Install fail2ban for SSH protection
3. Clone all repositories from GitHub
4. Copy Dockerfiles and configuration
5. Build and start all containers
6. Run database migrations
7. Set up automated backups

---

## Step 4: Manual Alternative (If Script Fails)

If the automated script has issues, run these commands manually:

### 4.1 System Setup
```bash
apt update && apt upgrade -y
ufw allow 22 && ufw allow 80 && ufw allow 443 && ufw enable
apt install -y fail2ban curl git
```

### 4.2 Clone Repositories
```bash
export GITHUB_TOKEN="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"
export GITHUB_USERNAME="HarshalNerpagar"

# Backend (from Whatsapp_Automation repo)
cd /opt/carboncraft
rm -rf backend/*
git clone --depth 1 https://${GITHUB_TOKEN}@github.com/${GITHUB_USERNAME}/Whatsapp_Automation.git /tmp/wa_temp
cp -r /tmp/wa_temp/backend/* /opt/carboncraft/backend/
rm -rf /tmp/wa_temp

# Dashboard (frontend folder from Whatsapp_Automation repo)
rm -rf dashboard/*
git clone --depth 1 https://${GITHUB_TOKEN}@github.com/${GITHUB_USERNAME}/Whatsapp_Automation.git /tmp/wa_temp2
cp -r /tmp/wa_temp2/frontend/* /opt/carboncraft/dashboard/
rm -rf /tmp/wa_temp2

# Website (NextJS_NEW repo)
rm -rf website/*
git clone --depth 1 https://${GITHUB_TOKEN}@github.com/${GITHUB_USERNAME}/NextJS_NEW.git /opt/carboncraft/website
```

### 4.3 Copy Configuration Files
```bash
cd /opt/carboncraft

# Copy Dockerfiles
cp deployment/backend/Dockerfile backend/
cp deployment/dashboard/Dockerfile dashboard/
cp deployment/dashboard/nginx.conf dashboard/
cp deployment/website/Dockerfile website/

# Copy main files
cp deployment/docker-compose.yml .
cp deployment/.env .
cp deployment/config/Caddyfile config/
cp deployment/scripts/*.sh scripts/
chmod +x scripts/*.sh
```

### 4.4 Build and Start
```bash
cd /opt/carboncraft

# Build all containers
docker compose build

# Start in detached mode
docker compose up -d

# Check status
docker compose ps

# Run migrations
docker compose exec backend alembic upgrade head
```

---

## Step 5: Configure DNS in Cloudflare

Add these A records (Proxy status: ON):

| Type | Name | Content | Proxy |
|------|------|---------|-------|
| A | api-test | 207.180.211.24 | Proxied |
| A | dashboard-test | 207.180.211.24 | Proxied |
| A | test | 207.180.211.24 | Proxied |

Wait 2-5 minutes for propagation.

---

## Step 6: Verify Deployment

### Check Container Status
```bash
docker compose ps
```

All containers should show "healthy" or "running".

### Test Endpoints
```bash
# Backend health
curl https://api-test.carboncraft.in/health

# Dashboard
curl -I https://dashboard-test.carboncraft.in

# Website
curl -I https://test.carboncraft.in
```

---

## Step 7: Update WhatsApp Webhook

1. Go to [Meta Developer Console](https://developers.facebook.com/)
2. Select your app
3. Go to WhatsApp > Configuration
4. Update Webhook URL to:
   ```
   https://api-test.carboncraft.in/api/v1/webhooks/whatsapp
   ```
5. Verify token: `carboncraft_webhook_secret_2024`
6. Subscribe to: `messages`, `message_status`

---

## Troubleshooting

### View Container Logs
```bash
# All logs
docker compose logs -f

# Specific service
docker compose logs -f backend
docker compose logs -f dashboard
docker compose logs -f website
docker compose logs -f caddy
```

### Restart Services
```bash
docker compose restart
# Or specific service
docker compose restart backend
```

### Rebuild After Changes
```bash
docker compose build --no-cache
docker compose up -d
```

### Database Issues
```bash
# Connect to PostgreSQL
docker compose exec postgres psql -U carboncraft -d carboncraft_db

# Reset database (DESTRUCTIVE)
docker compose down
docker volume rm carboncraft_postgres_data
docker compose up -d
docker compose exec backend alembic upgrade head
```

### Check Caddy SSL
```bash
docker compose logs caddy
# Look for "certificate obtained successfully"
```

---

## Production Migration

When ready to go live:

1. Edit `/opt/carboncraft/config/Caddyfile`
2. Uncomment the production domains section
3. Update `/opt/carboncraft/.env`:
   ```
   ALLOWED_ORIGINS=https://carboncraft.in,https://dashboard.carboncraft.in,https://api.carboncraft.in
   DASHBOARD_API_URL=https://api.carboncraft.in/admin
   WEBSITE_API_URL=https://api.carboncraft.in
   WEBSITE_URL=https://carboncraft.in
   ```
4. Add production DNS records
5. Rebuild dashboard and website:
   ```bash
   docker compose build dashboard website
   docker compose up -d
   docker compose restart caddy
   ```

---

## Useful Commands

```bash
# Update all code
./scripts/update.sh

# Manual backup
./scripts/backup.sh

# View backup files
ls -la /opt/carboncraft/backups/

# Check disk usage
df -h

# Check memory
free -h

# View Docker resource usage
docker stats
```

---

## Service Architecture

```
Internet
    │
    ▼
┌─────────────────────────────────────────┐
│            Caddy (:80, :443)             │
│         Automatic SSL + Routing          │
└─────────────────────────────────────────┘
    │           │           │
    ▼           ▼           ▼
┌───────┐  ┌─────────┐  ┌─────────┐
│Backend│  │Dashboard│  │ Website │
│ :8000 │  │  nginx  │  │  NextJS │
│FastAPI│  │   :80   │  │  :3000  │
└───┬───┘  └─────────┘  └─────────┘
    │
    ├────────────┬────────────┐
    ▼            ▼            ▼
┌────────┐  ┌────────┐  ┌────────┐
│Postgres│  │ Redis  │  │Uploads │
│ :5432  │  │ :6379  │  │ Volume │
└────────┘  └────────┘  └────────┘
```

---

## Support

If you encounter issues:
1. Check container logs first
2. Verify DNS propagation with `dig api-test.carboncraft.in`
3. Ensure Cloudflare proxy is enabled
4. Check firewall with `ufw status`

---

*Generated for CarbonCraft CISS v2.0*

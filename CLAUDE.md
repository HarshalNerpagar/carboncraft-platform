# CLAUDE.md - CarbonCraft Docker Deployment Guide

> **Claude Code: This is your master guide. Read first before any task.**

---

## Project Overview

**Project:** CarbonCraft Intelligent Sales & Support System (CISS)
**Deployment:** Docker Compose on Contabo VPS (12GB RAM, 6 vCPU)
**Domain:** `*.carboncraft.in` (Cloudflare SSL termination)

### Architecture Summary
```
                    [Cloudflare]
                         |
                    [Caddy :80/:443]
                         |
         +---------------+---------------+
         |               |               |
    [Website]      [Dashboard]      [Backend]
    Next.js 16     Vite+React 19    FastAPI
      :3000           :80            :8000
         |               |               |
         +-------+-------+-------+-------+
                 |               |
            [PostgreSQL]     [Redis]
               :5432          :6379
```

### What This System Does
- AI-powered WhatsApp automation for premium metal card business
- Handles 1000+ daily customer queries via Sarvam AI + Claude fallback
- CRM dashboard for agents with real-time WebSocket updates
- E-commerce website with Razorpay payment integration
- Teacher-Student AI system for continuous prompt optimization

---

## ABSOLUTE RULE: NO PATCH FIXES

**Every solution MUST address the ROOT CAUSE. Temporary fixes are FORBIDDEN.**

### FORBIDDEN (Patch Fixes)
```python
# BAD: Silencing errors
except Exception:
    pass

# BAD: Timing hack
await asyncio.sleep(0.5)  # "Wait for process"

# BAD: Hardcoded bypass
api_url = "http://localhost:8000"  # TODO: fix

# BAD: Placeholder values
SECRET_KEY = "changeme"  # Will break in prod
```

### REQUIRED (Root-Cause Fixes)
```python
# GOOD: Proper error handling
except NetworkError as e:
    logger.error(f"Network failed: {e}")
    result = await retry_with_backoff(operation)

# GOOD: Distributed lock
async with conversation_lock(conversation_id):
    result = process_data()

# GOOD: Validated configuration
class Settings(BaseSettings):
    api_url: HttpUrl  # Pydantic validates at startup
```

---

## Project Structure

```
/Contabo_Docker_Carboncraft/
├── backend/                      # FastAPI Python Application
│   ├── app/
│   │   ├── main.py              # Entry point, middleware setup
│   │   ├── core/
│   │   │   ├── config.py        # STRICT env validation (no defaults!)
│   │   │   ├── database.py      # Async SQLAlchemy + asyncpg
│   │   │   └── security.py      # JWT, password hashing
│   │   ├── api/
│   │   │   ├── admin/           # 14 dashboard endpoints
│   │   │   ├── website/         # Public API (products, orders)
│   │   │   ├── webhooks/        # WhatsApp webhook handler
│   │   │   ├── auth.py          # Login/logout/register
│   │   │   └── deps.py          # Dependency injection
│   │   ├── models/              # 16 SQLAlchemy ORM models
│   │   ├── schemas/             # Pydantic request/response
│   │   ├── services/            # 33 business logic services
│   │   ├── integrations/        # WhatsApp, Sarvam, Claude clients
│   │   ├── middleware/          # Rate limiting, request size
│   │   └── websocket/           # Real-time communication
│   ├── alembic/                 # Database migrations (15+ versions)
│   ├── knowledge/               # RAG knowledge base JSON
│   ├── prompts/                 # AI system prompts
│   ├── Dockerfile               # Multi-stage Python 3.11 build
│   └── requirements.txt
│
├── dashboard/                    # Vite + React 19 Admin Panel
│   ├── src/
│   │   ├── pages/               # 16 route pages (Inbox, Orders, etc.)
│   │   ├── components/          # Reusable UI components
│   │   ├── hooks/               # Custom React hooks
│   │   ├── services/            # API client layer
│   │   ├── contexts/            # State management
│   │   ├── config.ts            # Environment validation
│   │   └── App.tsx              # Root component
│   ├── Dockerfile               # Node 20 + Nginx SPA
│   └── nginx.conf               # SPA routing config
│
├── website/                      # Next.js 16 E-commerce Site
│   ├── app/                     # App Router structure
│   │   ├── api/                 # API routes (payments, orders)
│   │   ├── product/[slug]/      # 85 dynamic product pages
│   │   ├── order/[token]/       # Token-based order pages
│   │   └── layout.tsx           # Root layout + metadata
│   ├── components/              # Shared React components
│   ├── middleware.ts            # Request middleware
│   ├── Dockerfile               # Multi-stage Node 20 build
│   └── next.config.ts           # Next.js optimization
│
├── config/
│   └── Caddyfile                # Reverse proxy (HTTP, Cloudflare SSL)
│
├── scripts/
│   ├── deploy.sh                # VPS deployment automation
│   ├── update.sh                # Pull & rebuild
│   └── backup.sh                # Database backup (daily 2AM)
│
├── docker-compose.yml           # 6-service orchestration
├── .env.example                 # Configuration template
└── VPS_Infra_Audit.md          # Infrastructure audit report
```

---

## Docker Services (6 Containers)

| Service | Image | Port | Health Check |
|---------|-------|------|--------------|
| `carboncraft_postgres` | postgres:15 | 5432 | `pg_isready` |
| `carboncraft_redis` | redis:7-alpine | 6379 | `redis-cli ping` |
| `carboncraft_backend` | Custom FastAPI | 8000 | `/health` |
| `carboncraft_dashboard` | Custom Vite+Nginx | 80 | HTTP GET / |
| `carboncraft_website` | Custom Next.js | 3000 | `/api/health` |
| `carboncraft_caddy` | caddy:2-alpine | 80, 443 | - |

### Named Volumes
- `postgres_data` - Database persistence
- `redis_data` - Cache with AOF persistence
- `uploads_data` - Backend file uploads
- `caddy_data` / `caddy_config` - SSL & runtime config
- `nextjs_cache` - Image optimization cache

### Network
- `carboncraft_network` - Custom bridge, all services isolated

---

## Tech Stack

| Layer | Technology |
|-------|------------|
| Backend | Python 3.11, FastAPI, SQLAlchemy (async), Pydantic v2 |
| Database | PostgreSQL 15 (2GB shared buffers), Redis 7 (1GB max) |
| AI | Sarvam-M API (Hindi/Hinglish), Claude API (fallback/teacher) |
| Dashboard | React 19, TypeScript, Vite, Tailwind CSS, React Query |
| Website | Next.js 16, App Router, Tailwind v4, Razorpay |
| Proxy | Caddy 2 (HTTP only, Cloudflare handles SSL) |
| Infra | Docker Compose, Contabo VPS, Ubuntu 22.04 |

---

## Configuration (STRICT Validation)

### Backend validates ALL config at startup - NO silent defaults!

**Required Environment Variables:**
```bash
# Database (MUST use asyncpg)
DATABASE_URL=postgresql+asyncpg://user:pass@postgres:5432/carboncraft_db

# Security (min 32 chars in production)
SECRET_KEY=your-secure-secret-key-minimum-32-characters

# WhatsApp (Core functionality)
WHATSAPP_TOKEN=permanent-access-token
WHATSAPP_PHONE_NUMBER_ID=1234567890
WHATSAPP_VERIFY_TOKEN=webhook-verify-token
WHATSAPP_BUSINESS_ACCOUNT_ID=account-id

# AI (at least one required)
SARVAM_API_KEY=your-sarvam-key
ANTHROPIC_API_KEY=your-claude-key  # or CLAUDE_API_KEY

# CORS (comma-separated)
ALLOWED_ORIGINS=https://dashboard-test.carboncraft.in,https://test.carboncraft.in
```

**Optional:**
```bash
REDIS_URL=redis://redis:6379
RAZORPAY_KEY_ID=rzp_live_xxx
RAZORPAY_KEY_SECRET=secret
WEBSITE_API_KEY=api-key-for-website
DEBUG=false
LOG_LEVEL=INFO
```

**Frontend Environment:**
```bash
# Dashboard (Vite)
VITE_API_URL=https://api-test.carboncraft.in

# Website (Next.js)
NEXT_PUBLIC_API_URL=https://api-test.carboncraft.in
NEXT_PUBLIC_RAZORPAY_KEY_ID=rzp_live_xxx
```

---

## Coding Standards

### Python (Backend)

```python
# Type hints REQUIRED on all functions
async def get_customer(customer_id: UUID) -> Customer:
    ...

# Pydantic for ALL request/response validation
class CustomerCreate(BaseModel):
    phone: str = Field(..., pattern=r"^[6-9]\d{9}$")
    name: Optional[str] = None

# Async for ALL I/O operations
async with get_db_session() as db:
    customer = await db.get(Customer, customer_id)

# Structured logging with context
logger.info("Message processed", extra={
    "customer_id": str(customer_id),
    "intent": intent.value
})

# Specific exception classes
class WhatsAppAPIError(Exception):
    def __init__(self, message: str, error_code: Optional[int] = None):
        self.error_code = error_code
        super().__init__(message)
```

### TypeScript (Frontend)

```tsx
// Typed components with explicit Props interface
interface Props {
  conversation: Conversation;
  onSelect: (id: string) => void;
}

const ConversationItem: React.FC<Props> = ({ conversation, onSelect }) => {
  // Component logic
};

// React Query for ALL server state
const { data, isLoading } = useQuery({
  queryKey: ['conversations'],
  queryFn: fetchConversations,
});

// Optimistic updates for mutations
useMutation({
  mutationFn: sendMessage,
  onMutate: async (newMessage) => {
    // Optimistic update logic
  },
  onError: (err, _, context) => {
    // Rollback logic
  },
});
```

---

## Key Services & Business Logic

### AI Conversation Flow
```
1. WhatsApp webhook → backend/app/api/webhooks/whatsapp.py
2. Create/update Conversation → backend/app/services/conversation_service.py
3. Lock conversation → backend/app/services/conversation_lock_service.py
4. Build context → backend/app/services/context_builder.py
5. Call AI (Sarvam/Claude) → backend/app/services/ai_service.py
6. Stream response → backend/app/websocket/
7. Send reply → backend/app/integrations/whatsapp_client.py
```

### Teacher-Student AI System
- **Student AI** (Sarvam/Claude): Handles customer conversations
- **Teacher AI** (Claude Opus 4.5): Analyzes transcripts, optimizes prompts
- **Learning Cycle**: Weekly prompt optimization stored in `PromptVersion` table

### Order Flow
```
PENDING → CONFIRMED → DESIGN_PENDING → DESIGN_APPROVED →
IN_PRODUCTION → QUALITY_CHECK → READY_TO_SHIP →
SHIPPED → OUT_FOR_DELIVERY → DELIVERED
```

### Key Integration Files
| Integration | File |
|-------------|------|
| WhatsApp API | `backend/app/integrations/whatsapp_client.py` |
| Sarvam AI | `backend/app/integrations/sarvam_client.py` |
| Claude AI | `backend/app/integrations/anthropic_client.py` |
| Razorpay | `website/app/api/payment/` |

---

## Business Rules (CRITICAL)

### Products & Pricing
| Product | Price |
|---------|-------|
| Matte Black Metal Card | ₹2,999 (Most Popular) |
| Glossy Finish | ₹3,499 |
| Gold Metal Card | ₹4,999 |
| Rose Gold | ₹5,999 |
| Custom Design | ₹2,999 - ₹7,999 |

### Payment Flow
1. Customer confirms → ₹1,000 advance (UPI/Paytm/PhonePe)
2. Design confirmation → Production starts
3. Final photos → Remaining balance → Ship (Delhivery, Free)

### AI Safety Rules (NEVER VIOLATE)
```
NEVER ask for: CVV, PIN, OTP, full card number, bank password
ALLOWED: Card front photo (CVV hidden), name, expiry, shipping address
```

---

## Database Models (16 total)

### Core Models
- `Customer` - Contact info, lifetime value, order count
- `Conversation` - Chat sessions (WhatsApp/Instagram)
- `Message` - Individual messages with media support
- `Order` - Full order lifecycle (12 statuses)
- `OrderItem` - Line items in orders
- `Product` - Available products/services
- `Payment` - Transactions (Razorpay, UPI)

### Agent & Analytics
- `Agent` - Team members (admin/supervisor/agent roles)
- `AgentPerformance` - Individual metrics
- `ConversationSummary` - AI-generated summaries
- `LeadScore` - Lead qualification scores
- `ConversationLock` - Prevent concurrent access
- `ConversationRating` - Agent feedback

### Key Enums
```python
ConversationStatus: UNREAD, WAITING, AI_HANDLING, ESCALATED, CLOSED
OrderStatus: PENDING → ... → DELIVERED (12 states)
CardType: MATTE_BLACK, GLOSSY, GOLD, ROSE_GOLD, NFC, CUSTOM
AgentRole: ADMIN, SUPERVISOR, AGENT
```

---

## Security Implementation

### Authentication
- JWT tokens in HTTP-only cookies (secure, samesite)
- Fallback to Authorization header for API clients
- Role-based access: `require_role(AgentRole.ADMIN)`

### Middleware Stack
1. `RequestSizeLimitMiddleware` - Max 20MB (1MB for webhooks)
2. `RateLimitMiddleware` - 100 req/min per IP
3. `APIKeyMiddleware` - Website API validation
4. CORS - Strict origin whitelist

### Caddy Security Headers
- HSTS with preload
- X-Frame-Options: SAMEORIGIN
- X-Content-Type-Options: nosniff
- X-XSS-Protection: enabled

---

## Common Commands

### Docker Operations
```bash
# Start all services
docker compose up -d

# View logs (follow mode)
docker compose logs -f backend
docker compose logs -f --tail=100

# Rebuild specific service
docker compose build backend --no-cache
docker compose up -d backend

# Shell into container
docker exec -it carboncraft_backend bash
docker exec -it carboncraft_postgres psql -U carboncraft -d carboncraft_db

# Restart service
docker compose restart backend

# Full rebuild
docker compose down && docker compose build && docker compose up -d
```

### Database Operations
```bash
# Run migrations
docker exec carboncraft_backend alembic upgrade head

# Create new migration
docker exec carboncraft_backend alembic revision --autogenerate -m "description"

# Check migration status
docker exec carboncraft_backend alembic current

# Database backup
docker exec carboncraft_postgres pg_dump -U carboncraft carboncraft_db > backup.sql

# Restore from backup
docker exec -i carboncraft_postgres psql -U carboncraft carboncraft_db < backup.sql
```

### Debugging
```bash
# Check service health
curl http://localhost:8000/health
curl http://localhost:3000/api/health

# Redis CLI
docker exec -it carboncraft_redis redis-cli

# PostgreSQL queries
docker exec -it carboncraft_postgres psql -U carboncraft -d carboncraft_db -c "SELECT COUNT(*) FROM conversations;"

# View container resource usage
docker stats
```

### Deployment (on VPS)
```bash
# Update from GitHub
cd /opt/carboncraft
git pull origin master
docker compose build
docker compose up -d
docker exec carboncraft_backend alembic upgrade head

# Or use update script
./scripts/update.sh
```

### Git Operations
```bash
# GitHub credentials are stored in /opt/carboncraft/.env
# GITHUB_USERNAME and GITHUB_TOKEN

# Push changes to GitHub
cd /opt/carboncraft
git add .
git commit -m "your commit message"
git push origin master

# If push fails with auth error, the remote URL includes the token:
# https://USERNAME:TOKEN@github.com/HarshalNerpagar/Contabo_Docker_Carboncraft.git
```

### Running Python Scripts
```bash
# Scripts must run inside the Docker container (dependencies not on host)
docker exec -it carboncraft_backend python scripts/script_name.py

# Example: Normalize duplicate phone numbers
docker exec -it carboncraft_backend python scripts/normalize_phone_numbers.py
```

---

## Development Patterns

### Adding a New API Endpoint
1. Create schema in `backend/app/schemas/`
2. Create service in `backend/app/services/` (if complex logic)
3. Create route in `backend/app/api/admin/` or `website/`
4. Register in `backend/app/api/__init__.py`
5. Test with Swagger: `http://localhost:8000/docs`

### Adding a Database Model
1. Create model in `backend/app/models/`
2. Import in `backend/app/models/__init__.py`
3. Generate migration: `alembic revision --autogenerate -m "add X table"`
4. Review migration file in `alembic/versions/`
5. Apply: `alembic upgrade head`

### Adding a Dashboard Page
1. Create page in `dashboard/src/pages/`
2. Add route in `dashboard/src/App.tsx`
3. Create API service in `dashboard/src/services/`
4. Use React Query for data fetching
5. Add to sidebar in `dashboard/src/components/layout/Sidebar.tsx`

### Adding a Website Page
1. Create page in `website/app/[route]/page.tsx`
2. Add components in `website/components/`
3. Update sitemap in `website/app/sitemap.ts`
4. Add metadata in page component

---

## Commit Standards

```
[AREA] Brief description (max 50 chars)

- Detailed point 1
- Detailed point 2

Closes #123
```

**Areas:** `backend`, `dashboard`, `website`, `docker`, `config`, `docs`

Example:
```
[backend] Add conversation locking service

- Implement distributed lock with timeout
- Add lock cleanup on conversation close
- Prevent race conditions in AI responses

Closes #45
```

---

## Code Review Checklist

Before merging:
- [ ] No patch fixes - addresses root cause
- [ ] Type hints on all functions (Python) / interfaces (TS)
- [ ] Error handling is comprehensive
- [ ] No hardcoded values or secrets
- [ ] No localhost URLs in production code
- [ ] Docker build succeeds
- [ ] Migrations reviewed and tested
- [ ] API documented (FastAPI auto-docs)

---

## Infrastructure Notes

### Current VPS Status (from audit)
- **Score:** 78/100 (WARNING)
- **Critical Issues:** 3 (backup automation, SSH hardening, build cache)
- **Resources:** 6 vCPU, 12GB RAM, 97GB disk (23% used)

### Performance Tuning
- PostgreSQL: 2GB shared buffers, 6GB effective cache, 200 max connections
- Redis: 1GB max memory, LRU eviction
- Backend: 4 Gunicorn workers, 120s timeout
- Website: 1.5GB memory limit

### Monitoring
- Health endpoints on all services
- Docker healthchecks with auto-restart
- Caddy access logs
- Structured JSON logging in production

---

## Key Files Reference

| Purpose | File |
|---------|------|
| Docker orchestration | `docker-compose.yml` |
| Reverse proxy config | `config/Caddyfile` |
| Backend config validation | `backend/app/core/config.py` |
| AI conversation handler | `backend/app/services/ai_service.py` |
| WhatsApp integration | `backend/app/integrations/whatsapp_client.py` |
| Dashboard config | `dashboard/src/config.ts` |
| Website config | `website/next.config.ts` |
| Deploy script | `scripts/deploy.sh` |
| Infrastructure audit | `VPS_Infra_Audit.md` |

---

## Troubleshooting

### Container won't start
```bash
docker compose logs <service>  # Check error logs
docker compose config          # Validate compose file
docker inspect <container>     # Check configuration
```

### Database connection issues
```bash
# Check PostgreSQL is running
docker exec carboncraft_postgres pg_isready

# Verify DATABASE_URL format
# Must be: postgresql+asyncpg://user:pass@postgres:5432/db
```

### Migration failures
```bash
# Check current migration state
docker exec carboncraft_backend alembic current

# Stamp to specific revision if needed
docker exec carboncraft_backend alembic stamp <revision>
```

### WebSocket not connecting
- Check CORS origins include dashboard domain
- Verify Caddy is forwarding WebSocket upgrade headers
- Check browser console for connection errors

### Duplicate customers with same phone number
- **Cause:** Inconsistent phone normalization between services
- **Solution:** All services now use `normalize_phone_for_db()` from `whatsapp_payment_service.py`
- **Fix existing duplicates:** `docker exec -it carboncraft_backend python scripts/normalize_phone_numbers.py`
- **Phone format:** Always stored as 10-digit Indian format (e.g., `8149804558`, not `918149804558`)

---

## Known Issues & Solutions

### Phone Number Normalization
**Indian** numbers are stored in **10-digit format** (without country code).
**Non-Indian** numbers are stored as **full international digits** (no `+`),
exactly as WhatsApp's `wa_id` gives them. Never truncate a foreign number —
the old last-10-digits fallback silently sent every reply to a wrong number
(fixed July 2026; historical rows repaired via wamid decoding).

| Input Format | Normalized |
|--------------|------------|
| +918149804558 | 8149804558 |
| 918149804558 | 8149804558 |
| 08149804558 | 8149804558 |
| 8149804558 | 8149804558 |
| 923318080180 (+92 Pakistan) | 923318080180 |
| +39 329 497 1821 (Italy) | 393294971821 |

Rules live in ONE place: `backend/app/utils/phone.py`
- `normalize_phone_for_db()` - raw/wa_id → storage format
- `to_wa_send_number()` - storage format → WhatsApp API `to` (adds 91 only for 10-digit)
- `format_phone_display()` - storage format → `+91 8149...` / `+92331...`

Key files:
- `backend/app/utils/phone.py` - THE phone format authority (use these helpers, never inline `91` prefixing)
- `backend/app/services/whatsapp_service.py` - `_normalize_indian_phone()` (delegates to utils)
- `backend/scripts/fix_foreign_phone_numbers.py` - repairs mangled foreign numbers from message wamids
- `backend/scripts/normalize_phone_numbers.py` - legacy deduplication script

---

## Recent Updates (December 2025)

### Security & Optimization Audit Complete

A comprehensive security audit was performed addressing 54+ unprotected API endpoints. See `OPTIMIZATION_CHANGELOG.md` for full details.

**Key Changes:**

| Area | Change |
|------|--------|
| **Authentication** | All 64+ admin endpoints now require auth |
| **Rate Limiting** | Login: 5 attempts/minute |
| **Account Lockout** | 5 failed logins = 15 min lockout |
| **WebSocket** | Cookie-based auth (no more URL tokens) |
| **Deduplication** | Redis-based (works across workers) |
| **Database** | New indexes on conversations table |
| **Settings** | New dynamic settings API |

**New Settings System:**
- Database-stored settings (no code changes needed)
- API at `/admin/settings`
- Dashboard Settings page with full UI
- AI can be toggled on/off via API

**Files Added:**
- `app/models/settings.py` - SystemSettings model
- `app/services/settings_service.py` - Settings with caching
- `app/api/admin/settings.py` - Settings API
- `dashboard/src/hooks/useSettings.ts` - React hooks
- `OPTIMIZATION_CHANGELOG.md` - Full documentation

---

## Backup & Disaster Recovery (December 2025)

### Backup System Overview

A comprehensive multi-tier backup system protects all data:

| Component | What's Backed Up | Location |
|-----------|------------------|----------|
| PostgreSQL | All tables (customers, conversations, messages, orders, payments) | Local + Cloudflare R2 |
| Redis | Cache data (RDB snapshot) | Local + Cloudflare R2 |
| Uploads | Customer files, images | Local + Cloudflare R2 |
| Config | .env, Caddyfile, docker-compose.yml | Local + Cloudflare R2 |
| WAL Archives | Point-in-time recovery data | Local + Cloudflare R2 |

### Automatic Backup Schedule

| Tier | Schedule | Retention | R2 Sync |
|------|----------|-----------|---------|
| Hourly | Every hour (0 * * * *) | 24 backups | Auto |
| Daily | 2:00 AM (0 2 * * *) | 7 backups | Auto |
| Weekly | Sunday 3:00 AM (0 3 * * 0) | 4 backups | Auto |

### Backup Scripts

```bash
# Manual backup
/opt/carboncraft/scripts/backup.sh manual

# Sync to R2
/opt/carboncraft/scripts/backup-sync.sh

# Verify backup integrity
/opt/carboncraft/scripts/verify-backup.sh

# Restore from backup
/opt/carboncraft/scripts/restore.sh /path/to/backup.tar.gz
```

### Restore Procedures

#### Quick Restore (from local backup)
```bash
# 1. List available backups
ls -la /opt/carboncraft/backups/daily/

# 2. Restore latest daily backup
/opt/carboncraft/scripts/restore.sh /opt/carboncraft/backups/daily/latest.tar.gz
```

#### Restore from Cloudflare R2 (disaster recovery)
```bash
# 1. Download backup from R2
rclone copy r2:carboncraft-backups/daily/latest.tar.gz /tmp/

# 2. Restore
/opt/carboncraft/scripts/restore.sh /tmp/latest.tar.gz
```

#### Full Disaster Recovery (new VPS)
```bash
# 1. Clone repository
git clone https://github.com/HarshalNerpagar/Contabo_Docker_Carboncraft.git /opt/carboncraft

# 2. Copy .env file (from secure storage)
cp /path/to/.env.backup /opt/carboncraft/.env

# 3. Install rclone and configure R2
apt install rclone
mkdir -p /root/.config/rclone
# Add rclone.conf with R2 credentials

# 4. Download latest backup from R2
rclone copy r2:carboncraft-backups/daily/latest.tar.gz /tmp/

# 5. Start services (creates empty database)
cd /opt/carboncraft
docker compose up -d

# 6. Restore database from backup
/opt/carboncraft/scripts/restore.sh /tmp/latest.tar.gz

# 7. Verify data
docker exec carboncraft_postgres psql -U carboncraft -d carboncraft_db -c "SELECT COUNT(*) FROM conversations;"
```

### Safety Protections

**Docker Safety Wrapper** - Prevents accidental `docker compose down -v`:
- Installed as alias in `/root/.bashrc` and `/home/deploy/.bashrc`
- Requires typing "DELETE ALL DATA" to confirm volume deletion
- Script: `/opt/carboncraft/scripts/docker-safety.sh`

**WAL Archiving** - Point-in-time recovery:
- Enabled in PostgreSQL with `archive_mode=on`
- Archives every 5 minutes (`archive_timeout=300`)
- Stored in `carboncraft_wal_archive` volume

### Data Loss Incident - December 2025

**What Happened:** Accidental `docker compose down -v` deleted all Docker volumes, causing complete loss of:
- All WhatsApp conversations and messages
- All customer data
- All orders and payments
- All uploaded files

**Root Cause:** No protection against destructive commands + backups stored only locally on same VPS.

**Resolution:** Implemented comprehensive backup system:
1. Multi-tier backups (hourly/daily/weekly)
2. Offsite backup to Cloudflare R2
3. WAL archiving for point-in-time recovery
4. Docker safety wrapper to prevent accidental deletion

**Data Recovery Options (if you have old backups):**

If you have backup files from before the incident:
```bash
# 1. Copy backup file to server
scp backup_YYYYMMDD.tar.gz root@your-vps:/tmp/

# 2. Stop backend to prevent conflicts
docker compose stop backend

# 3. Restore the backup
/opt/carboncraft/scripts/restore.sh /tmp/backup_YYYYMMDD.tar.gz

# 4. Restart services
docker compose up -d
```

**If no backups exist:**
- Data is permanently lost
- WhatsApp message history may be partially recoverable from Meta Business Suite
- Order records may exist in Razorpay dashboard
- Customer phone numbers may be in WhatsApp contact exports

### R2 Configuration

**Bucket:** `carboncraft-backups`
**Account ID:** `04e95fdaa97a20a01f560b9d1db63933`
**Endpoint:** `https://04e95fdaa97a20a01f560b9d1db63933.r2.cloudflarestorage.com`

**rclone config locations:**
- `/root/.config/rclone/rclone.conf` (for cron jobs as root)
- `/home/deploy/.config/rclone/rclone.conf` (for deploy user)

### Key Backup Files

| File | Purpose |
|------|---------|
| `scripts/backup.sh` | Main backup script (PostgreSQL, Redis, uploads, config, WAL) |
| `scripts/backup-sync.sh` | Sync local backups to Cloudflare R2 |
| `scripts/restore.sh` | Restore from backup archive |
| `scripts/verify-backup.sh` | Verify backup integrity |
| `scripts/docker-safety.sh` | Prevent accidental volume deletion |

### Recovery Objectives

| Metric | Value |
|--------|-------|
| RPO (Recovery Point Objective) | 1 hour (worst case data loss) |
| RTO (Recovery Time Objective) | ~30 minutes |
| Backup Locations | 2 (local VPS + Cloudflare R2) |
| Point-in-Time Recovery | Yes (5 minute granularity) |

---

*This guide provides essential context for the CarbonCraft Docker deployment. For detailed implementation, see referenced files.*

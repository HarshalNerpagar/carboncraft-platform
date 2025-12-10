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
All phone numbers must be stored in **10-digit format** (without country code).

| Input Format | Normalized |
|--------------|------------|
| +918149804558 | 8149804558 |
| 918149804558 | 8149804558 |
| 08149804558 | 8149804558 |
| 8149804558 | 8149804558 |

Key files:
- `backend/app/services/whatsapp_service.py` - `_normalize_indian_phone()`
- `backend/app/services/whatsapp_payment_service.py` - `normalize_phone_for_db()`
- `backend/app/services/order_service.py` - Uses `normalize_phone_for_db()`
- `backend/scripts/normalize_phone_numbers.py` - Deduplication script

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

*This guide provides essential context for the CarbonCraft Docker deployment. For detailed implementation, see referenced files.*

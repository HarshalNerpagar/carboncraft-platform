# PHASE 1: Core Infrastructure & Security - Deep Audit Report

**Generated**: December 8, 2025
**Auditor**: Claude Code (Opus 4.5)
**Scope**: Backend Core Infrastructure & Security Layer
**Files Analyzed**: 15 core files (~3,500 lines)

---

## Executive Summary

| Component | File | Lines | Health Score | Critical Issues |
|-----------|------|-------|--------------|-----------------|
| **config.py** | `/app/core/config.py` | 469 | 🟢 95/100 | None |
| **security.py** | `/app/core/security.py` | 284 | 🟡 70/100 | In-memory rate limiting (line 85-152) |
| **database.py** | `/app/core/database.py` | 104 | 🟡 80/100 | Lifecycle functions not called |
| **redis.py** | `/app/core/redis.py` | N/A | ⚪ N/A | **File does not exist** |
| **dashboard.py** | `/app/api/admin/dashboard.py` | 841 | 🔴 40/100 | 7/10 endpoints missing auth |
| **admin/files.py** | `/app/api/admin/files.py` | 280 | 🔴 25/100 | ALL 11 endpoints missing auth |
| **website/files.py** | `/app/api/website/files.py` | 230 | 🟡 65/100 | Protected by API key middleware only |
| **main.py** | `/app/main.py` | 305 | 🟡 75/100 | 4 TODOs for lifecycle |
| **rate_limiting.py** | `/app/middleware/rate_limiting.py` | 252 | 🟢 85/100 | Redis fallback implemented properly |

---

## Table of Contents

1. [Configuration Management](#section-1-configuration-management-analysis)
2. [Security Module](#section-2-security-module-analysis)
3. [Database Module](#section-3-database-module-analysis)
4. [Redis Module](#section-4-redis-module-analysis)
5. [Unauthenticated Endpoints](#section-5-unauthenticated-api-endpoints---critical)
6. [Main Application](#section-6-main-application-entry-analysis)
7. [Cross-Cutting Concerns](#section-7-cross-cutting-concerns)
8. [Security Vulnerability Matrix](#security-vulnerability-matrix)
9. [TODO Inventory](#todofixme-inventory)
10. [Risk Assessment](#risk-assessment)
11. [Questions for Optimization](#questions-for-optimization)

---

## SECTION 1: Configuration Management Analysis

### 1.1 Configuration Structure

**Pattern Used**: Pydantic BaseSettings with environment variable loading

**File**: `/opt/carboncraft/backend/app/core/config.py` (469 lines)

**Model Configuration**:
```python
model_config = SettingsConfigDict(
    env_file=".env",          # Loads from .env file
    env_file_encoding="utf-8",
    case_sensitive=False,      # ENV vars are case-insensitive
    extra="ignore",            # Ignores unknown env vars
)
```

### 1.2 Complete Configuration Variable Inventory

| Variable | Type | Default | Required | Env Var | Validation |
|----------|------|---------|----------|---------|------------|
| `environment` | str | `"development"` | Yes | `ENVIRONMENT` | Must be development/staging/production |
| `database_url` | str | `""` | **ALWAYS** | `DATABASE_URL` | Must start with `postgresql://` or `postgresql+asyncpg://` |
| `redis_url` | str | `"redis://localhost:6379"` | No | `REDIS_URL` | None |
| `whatsapp_token` | str | `""` | Prod/Staging | `WHATSAPP_TOKEN` | Not in PLACEHOLDER_VALUES |
| `whatsapp_phone_number_id` | str | `""` | Prod/Staging | `WHATSAPP_PHONE_NUMBER_ID` | Not in PLACEHOLDER_VALUES |
| `whatsapp_verify_token` | str | `""` | Prod/Staging | `WHATSAPP_VERIFY_TOKEN` | Not in PLACEHOLDER_VALUES |
| `whatsapp_business_account_id` | str | `""` | No | `WHATSAPP_BUSINESS_ACCOUNT_ID` | None |
| `instagram_page_id` | str | `""` | No | `INSTAGRAM_PAGE_ID` | None |
| `instagram_access_token` | str | `""` | No | `INSTAGRAM_ACCESS_TOKEN` | None |
| `sarvam_api_key` | str | `""` | One AI key required | `SARVAM_API_KEY` | Not in PLACEHOLDER_VALUES |
| `claude_api_key` | str | `""` | One AI key required | `CLAUDE_API_KEY` | Not in PLACEHOLDER_VALUES |
| `anthropic_api_key` | str | `""` | Alias for claude | `ANTHROPIC_API_KEY` | Not in PLACEHOLDER_VALUES |
| `secret_key` | str | `""` | **ALWAYS** | `SECRET_KEY` | Min 32 chars in prod/staging, not in INSECURE_SECRET_KEYS |
| `debug` | bool | `False` | No | `DEBUG` | None |
| `allowed_origins` | str | `""` | Prod/Staging | `ALLOWED_ORIGINS` | No localhost in production |
| `log_level` | str | `"INFO"` | No | `LOG_LEVEL` | None |
| `rate_limit_per_minute` | int | `60` | No | `RATE_LIMIT_PER_MINUTE` | None |
| `razorpay_key_id` | str | `""` | No | `RAZORPAY_KEY_ID` | None |
| `razorpay_key_secret` | str | `""` | No | `RAZORPAY_KEY_SECRET` | None |
| `whatsapp_payment_config_name` | str | `""` | No | `WHATSAPP_PAYMENT_CONFIG_NAME` | None |
| `whatsapp_razorpay_account_id` | str | `""` | No | `WHATSAPP_RAZORPAY_ACCOUNT_ID` | None |
| `whatsapp_payment_mcc` | str | `"5970"` | No | `WHATSAPP_PAYMENT_MCC` | None |
| `whatsapp_payment_image_url` | str | `""` | No | `WHATSAPP_PAYMENT_IMAGE_URL` | None |
| `website_api_key` | str | `""` | No | `WEBSITE_API_KEY` | None |

**Total Variables**: 23

### 1.3 Validation Timing & Fail-Fast Behavior

**Validation Sequence**:
1. **Field Validators** (lines 243-280): Run during field assignment
   - `validate_allowed_origins`: Converts list to comma-separated string
   - `validate_environment`: Ensures valid environment value
   - `validate_database_url`: Validates PostgreSQL URL format
   - `validate_secret_key_format`: Basic format (defers to model validator)

2. **Model Validator** (lines 284-355): Runs after all field validators
   - Environment-aware validation
   - Collects ALL missing/invalid vars before raising exception
   - Single ConfigurationError with complete list

3. **Module Load Time** (line 468): Settings instantiated on import
   - `settings = get_settings()` creates singleton
   - Invalid config = immediate crash with clear error

**Fail-Fast Principle**: ✅ **IMPLEMENTED**
- Custom `ConfigurationError` exception (lines 24-52)
- Clear error messages listing ALL missing/invalid variables
- Application exits with code 1 if config invalid

### 1.4 Insecure Values Detection

**INSECURE_SECRET_KEYS** (lines 58-67):
```python
{
    "change-me-in-production",
    "changeme",
    "secret",
    "your_super_secret_key_change_in_production",
    "your-secret-key",
    "dev-secret",
    "development-secret",
    "",
}
```

**PLACEHOLDER_VALUES** (lines 69-78):
```python
{
    "your_whatsapp_token",
    "your_whatsapp_permanent_token",
    "your_phone_number_id",
    "your_custom_verify_token",
    "your_business_account_id",
    "your_sarvam_api_key",
    "your_claude_api_key",
    "",
}
```

### 1.5 Sensitive Data Handling

**Redaction Method** (lines 408-432):
- `get_redacted_summary()` provides safe logging output
- Shows first/last 4 characters: `"abc1...xyz4"`
- Secrets show `"(set)"` or `"(not set)"`
- **NOT logged to console** unless explicitly called

**Potential Exposure Points**:
- No secrets logged in default logging
- `settings.get_redacted_summary()` called at startup (line 74 of main.py)
- Uses structlog, not plain print

### 1.6 Configuration Access Pattern

**Singleton via LRU Cache** (lines 435-443):
```python
@lru_cache
def get_settings() -> Settings:
    return Settings()
```

**Global Instance** (line 468):
```python
settings = get_settings()  # Created at module import
```

**Usage Throughout App**:
- Direct import: `from app.core.config import settings`
- No dependency injection for settings
- No circular dependency issues (config has no app imports)

---

## SECTION 2: Security Module Analysis

### 2.1 File Overview

**File**: `/opt/carboncraft/backend/app/core/security.py` (284 lines)

**Purpose**: Request size limits, rate limiting middleware, validation utilities

**Key Constants** (lines 17-35):
```python
MAX_REQUEST_BODY_SIZE = 20 * 1024 * 1024    # 20 MB
MAX_FILE_UPLOAD_SIZE = 16 * 1024 * 1024     # 16 MB (WhatsApp limit)
MAX_MESSAGE_LENGTH = 10000                   # 10,000 characters
MAX_WEBHOOK_PAYLOAD_SIZE = 1 * 1024 * 1024  # 1 MB
RATE_LIMIT_REQUESTS = 100                    # requests per window
RATE_LIMIT_WINDOW = 60                       # seconds
```

### 2.2 JWT Implementation

**IMPORTANT**: JWT is NOT implemented in security.py!

JWT is implemented in **`/app/services/auth_service.py`** (397 lines):

| Aspect | Implementation | Location |
|--------|----------------|----------|
| **Algorithm** | HS256 | Line 23 |
| **Token Expiry** | 24 hours | Line 24 |
| **Secret Source** | `settings.secret_key` | Line 89 |
| **Library** | python-jose | Line 14 |
| **Password Hashing** | bcrypt | Lines 30-55 |

**Token Creation** (lines 57-90):
```python
def create_access_token(
    self,
    agent_id: UUID,
    email: str,
    role: str,
    expires_delta: Optional[timedelta] = None,
) -> str:
    to_encode = {
        "sub": str(agent_id),   # Subject
        "email": email,
        "role": role,
        "exp": expire,          # Expiration
        "iat": datetime.utcnow(), # Issued at
    }
    encoded_jwt = jwt.encode(to_encode, settings.secret_key, algorithm=ALGORITHM)
```

**Token Verification** (lines 92-107):
```python
def verify_token(self, token: str) -> Optional[dict]:
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])
        return payload
    except JWTError:
        return None
```

**Validation Checks**:
- ✅ Signature verification (via python-jose)
- ✅ Expiry check (via python-jose)
- ❌ No issuer check (`iss` claim)
- ❌ No audience check (`aud` claim)
- ❌ No token type check (access vs refresh)

### 2.3 Token Storage & Extraction

**Implemented in** `/app/api/deps.py` (158 lines):

**Token Extraction** (lines 28-62):
1. **Primary**: HTTP-only cookie `carboncraft_token`
2. **Fallback**: `Authorization: Bearer <token>` header

```python
async def get_current_agent(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> Agent:
    # Try cookie first (more secure)
    token = request.cookies.get(COOKIE_NAME)

    # Fall back to Authorization header
    if not token and credentials:
        token = credentials.credentials
```

**Cookie Settings** (from `/app/api/auth.py`, lines 155-163):
```python
response.set_cookie(
    key=COOKIE_NAME,
    value=token,
    max_age=86400,            # 24 hours
    httponly=True,            # XSS protection
    samesite="lax",           # CSRF protection
    secure=settings.is_production,  # HTTPS only in prod
    path="/",
)
```

**Refresh Token Flow**:
- ❌ No dedicated refresh token
- Token refresh via `/admin/auth/refresh` endpoint (lines 233-313)
- Same token re-issued with new expiry
- ❌ No token rotation mechanism

### 2.4 Password Hashing

**Implementation** (`auth_service.py`, lines 30-55):
- **Library**: bcrypt
- **Salt**: Auto-generated via `bcrypt.gensalt()`
- **Default Rounds**: 12 (bcrypt default)

```python
def hash_password(self, password: str) -> str:
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(password.encode("utf-8"), salt)
    return hashed.decode("utf-8")

def verify_password(self, password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
```

**Password Policy**: **MINIMAL**
- Minimum 6 characters (RegisterAgentRequest, line 77)
- No complexity requirements
- No password history

### 2.5 Rate Limiting Analysis - CRITICAL ISSUE

**TWO RATE LIMITERS EXIST**:

#### Rate Limiter 1: `/app/core/security.py` (lines 85-152)
```python
class RateLimitMiddleware(BaseHTTPMiddleware):
    """Simple in-memory rate limiter."""
    def __init__(self, app, requests_per_minute: int = RATE_LIMIT_REQUESTS):
        self.request_counts: dict = {}  # IN-MEMORY DICT
```

**Status**: ❌ **NOT USED** - Imported but not added to app

#### Rate Limiter 2: `/app/middleware/rate_limiting.py` (lines 1-252)
```python
class RateLimitMiddleware(BaseHTTPMiddleware):
    """Uses Redis if available, falls back to in-memory."""
```

**Status**: ✅ **ACTIVE** - Added in main.py line 199

**Rate Limiter 2 Analysis**:

| Feature | Implementation | Notes |
|---------|----------------|-------|
| **Primary Storage** | Redis | Lines 104-145 |
| **Fallback** | In-memory | Lines 27-78 |
| **Algorithm** | Sliding window | ZSET for Redis, list for in-memory |
| **Key Format** | `{agent_id}:{ip}:{tier}` | Line 170 |
| **Tiers** | 4 levels | high(120), medium(60), low(30), admin(10) |

**Tier Configuration** (from `/app/core/rate_limits.py`):
```python
RATE_LIMITS = {
    "high": RateLimitConfig(requests=120, window_seconds=60),
    "medium": RateLimitConfig(requests=60, window_seconds=60),
    "low": RateLimitConfig(requests=30, window_seconds=60),
    "admin": RateLimitConfig(requests=10, window_seconds=60),
}
```

**Multi-Worker Problem**:
- ✅ Properly addressed with Redis
- ⚠️ Fallback to in-memory when Redis unavailable
- In-memory fallback = limits not enforced across workers

**Excluded Paths** (lines 183-191):
```python
self.exclude_paths = [
    "/api/v1/webhooks",  # Meta webhooks
    "/health",
    "/docs",
    "/openapi.json",
    "/redoc",
    "/admin/auth",       # Auth endpoints  <-- CRITICAL GAP
    "/api/v1/",          # Website API (has own auth)
]
```

**🔴 CRITICAL GAP**: Login endpoint `/admin/auth/login` is EXCLUDED from rate limiting!
This allows brute force attacks on login.

### 2.6 Authentication Dependencies

**`get_current_agent`** (`/app/api/deps.py`, lines 28-103):
```python
async def get_current_agent(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> Agent:
```
- **Returns**: `Agent` model
- **Raises**: HTTPException 401 (unauthenticated), 403 (deactivated)
- **Is Async**: Yes

**`get_current_agent_optional`** (lines 106-124):
- Returns `Optional[Agent]`
- Returns `None` instead of raising exceptions
- For endpoints that work with/without auth

**Role-Based Access** (lines 127-157):
```python
def require_role(*roles: AgentRole):
    async def role_checker(agent: Agent = Depends(get_current_agent)) -> Agent:
        if agent.role not in roles:
            raise HTTPException(status_code=403, ...)
        return agent
    return role_checker

require_admin = require_role(AgentRole.ADMIN)
require_agent_or_admin = require_role(AgentRole.ADMIN, AgentRole.AGENT)
```

**Role Hierarchy**:
- `AgentRole.ADMIN` - Full access
- `AgentRole.AGENT` - Standard agent access
- `AgentRole.VIEWER` - Read-only (inferred from require_role pattern)

---

## SECTION 3: Database Module Analysis

### 3.1 File Overview

**File**: `/opt/carboncraft/backend/app/core/database.py` (104 lines)

**ORM**: SQLAlchemy 2.0 with async support

### 3.2 Connection Configuration

**Engine Creation** (lines 20-27):
```python
engine = create_async_engine(
    settings.database_url,
    echo=settings.debug,           # SQL logging in debug mode
    poolclass=NullPool if settings.environment == "testing" else None,
    pool_pre_ping=True,            # Verify connections before use
    pool_size=5,                   # Base pool size
    max_overflow=10,               # Additional connections allowed
)
```

| Setting | Value | Purpose |
|---------|-------|---------|
| `pool_size` | 5 | Base number of connections |
| `max_overflow` | 10 | Max additional connections |
| `pool_pre_ping` | True | Connection health check |
| `echo` | debug mode | SQL query logging |
| `pool_recycle` | Not set | No connection recycling |
| `pool_timeout` | Not set | Default 30 seconds |

### 3.3 Session Management

**Session Factory** (lines 33-39):
```python
async_session_maker = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,        # Objects remain valid after commit
    autocommit=False,
    autoflush=False,               # Manual flush control
)
```

**FastAPI Dependency** (lines 59-79):
```python
async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with async_session_maker() as session:
        try:
            yield session
            await session.commit()      # Auto-commit on success
        except Exception:
            await session.rollback()    # Auto-rollback on error
            raise
        finally:
            await session.close()
```

**Session Scope**: Per-request (via `async with`)

### 3.4 Database Lifecycle Functions

**Functions Exist but NOT Called**:

```python
async def init_db() -> None:      # Line 85
    """Initialize database connection and create tables."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

async def close_db() -> None:     # Line 97
    """Close database connections."""
    await engine.dispose()
```

**⚠️ NOT CALLED**: See main.py TODOs (lines 135-136, 159-160)

### 3.5 Async Implementation

- **Driver**: asyncpg (inferred from config validation)
- **All operations async**: ✅ Yes
- **Blocking calls**: ❌ None detected
- **Context managers**: ✅ Properly used

---

## SECTION 4: Redis Module Analysis

### 4.1 Critical Finding

**🔴 `/app/core/redis.py` DOES NOT EXIST**

Redis is used ad-hoc in different locations:

| Location | Usage | Implementation |
|----------|-------|----------------|
| `/middleware/rate_limiting.py` | Rate limiting | Creates client per-use (lines 85-101) |
| `/services/deduplication_service.py` | Message dedup | In-memory only (comment says "should be Redis") |
| `/core/config.py` | URL setting | `redis_url` default: `redis://localhost:6379` |

### 4.2 Redis Client Creation Pattern

**In `rate_limiting.py`** (lines 85-101):
```python
async def get_redis_client():
    try:
        from app.core.config import settings
        if not settings.redis_url:
            return None

        import redis.asyncio as redis
        client = redis.from_url(settings.redis_url)
        await client.ping()
        return client
    except Exception as e:
        logger.warning(f"Redis not available for rate limiting: {e}")
        return None
```

**Issues**:
- Client created per-call (no pooling)
- No connection management
- No graceful handling of Redis restarts

### 4.3 Redis Usage Throughout App

| Feature | Status | Notes |
|---------|--------|-------|
| Rate Limiting | ✅ Primary | Fallback to in-memory |
| Message Deduplication | ❌ Not using | Uses in-memory dict (line 69) |
| Session Storage | ❌ Not used | JWT is stateless |
| Caching | ❌ Not used | |
| Distributed Locking | ⚠️ Unclear | Need to check conversation locks |
| Pub/Sub | ❌ Not used | WebSocket not using Redis |

---

## SECTION 5: Unauthenticated API Endpoints - CRITICAL

### 5.1 Dashboard Stats API Analysis

**File**: `/opt/carboncraft/backend/app/api/admin/dashboard.py` (841 lines)

**Router Configuration**:
```python
router = APIRouter(tags=["Dashboard"])  # No prefix here
# Mounted at /admin/dashboard in admin/__init__.py
```

**Authentication Status by Endpoint**:

| Endpoint | Line | Has Auth | Data Exposed |
|----------|------|----------|--------------|
| `GET /stats` | 55-137 | ❌ **NO** | All business metrics |
| `GET /conversations/metrics` | 140-194 | ❌ **NO** | Conversation counts by day |
| `GET /leads/distribution` | 197-255 | ❌ **NO** | Lead status breakdown |
| `GET /lifecycle/counts` | 270-334 | ❌ **NO** | Customer lifecycle stages |
| `GET /orders/stats` | 349-413 | ❌ **NO** | Order counts & revenue |
| `GET /card-types/performance` | 431-484 | ❌ **NO** | Card type sales data |
| `GET /revenue/trend` | 487-544 | ❌ **NO** | Monthly revenue history |
| `GET /agent/stats` | 584-740 | ✅ **YES** | Agent-specific stats |
| `GET /agent/activity` | 743-786 | ✅ **YES** | Agent activity log |
| `GET /agent/performance-trend` | 789-840 | ✅ **YES** | Agent performance |

**IMPORTANT**: The `get_current_agent` import exists (line 19) but is NOT used for 7/10 endpoints!

**Data at Risk** (unauth endpoints):
- Total conversations count
- Active conversations count
- Total customers count
- New leads today
- Messages sent today
- AI handled percentage
- Total orders count
- Monthly revenue
- Lead status distribution
- Order status counts
- Card type performance
- Revenue trends (6 months)

### 5.2 Admin Files API Analysis

**File**: `/opt/carboncraft/backend/app/api/admin/files.py` (280 lines)

**🔴 ALL ENDPOINTS HAVE NO AUTHENTICATION**:

| Endpoint | Line | Auth | Risk |
|----------|------|------|------|
| `POST /upload` | 58-96 | ❌ **NO** | Arbitrary file upload |
| `POST /upload-multiple` | 99-120 | ❌ **NO** | Multiple arbitrary uploads |
| `POST /link-to-order` | 123-145 | ❌ **NO** | Link files to any order |
| `GET /order/{order_id}` | 148-157 | ❌ **NO** | View any order files |
| `GET /{attachment_id}` | 160-175 | ❌ **NO** | View any file metadata |
| `GET /{attachment_id}/download` | 178-206 | ❌ **NO** | Download any file |
| `PATCH /{attachment_id}` | 209-230 | ❌ **NO** | Modify any file metadata |
| `DELETE /{attachment_id}` | 233-247 | ❌ **NO** | Delete any file |
| `POST /cleanup` | 250-267 | ❌ **NO** | Delete unlinked files |
| `GET /unlinked/list` | 270-279 | ❌ **NO** | List all unlinked files |

**File Upload Security**:
- Validation happens in `FileService` (not shown)
- No auth check before file is processed
- Files stored at `/uploads/` directory (line 256 main.py)
- Files publicly accessible via `/uploads` static mount

### 5.3 Website Files API Analysis

**File**: `/opt/carboncraft/backend/app/api/website/files.py` (230 lines)

**Protection Method**: API Key middleware (not JWT auth)

| Endpoint | Auth Method | Risk Level |
|----------|-------------|------------|
| `POST /upload` | API Key | 🟡 Medium |
| `POST /upload-multiple` | API Key | 🟡 Medium |
| `POST /link-to-order` | API Key | 🟡 Medium |
| `GET /order/{order_id}` | API Key | 🟡 Medium |
| `DELETE /{attachment_id}` | API Key | 🟡 Medium |

**API Key Middleware Behavior** (`/middleware/api_key.py`):
```python
# Line 63-69: If no API key configured, ALLOW ALL REQUESTS
if not settings.website_api_key:
    logger.warning("Website API key not configured - allowing request")
    return await call_next(request)
```

**⚠️ RISK**: If `WEBSITE_API_KEY` is not set in production, all website API endpoints are open!

---

## SECTION 6: Main Application Entry Analysis

### 6.1 Application Initialization

**File**: `/opt/carboncraft/backend/app/main.py` (305 lines)

**FastAPI Configuration** (lines 166-174):
```python
app = FastAPI(
    title="CarbonCraft API",
    description="AI-powered WhatsApp/Instagram chat automation...",
    version="2.0.0",
    docs_url="/api/docs" if settings.debug else None,      # Disabled in prod
    redoc_url="/api/redoc" if settings.debug else None,    # Disabled in prod
    openapi_url="/api/openapi.json" if settings.debug else None,
    lifespan=lifespan,
)
```

### 6.2 Middleware Stack (ORDER MATTERS)

```python
# Added in reverse order (last added = first executed)

# 4. APIKeyMiddleware (line 196)
app.add_middleware(APIKeyMiddleware)

# 3. RateLimitMiddleware (line 199)
app.add_middleware(RateLimitMiddleware)

# 2. RequestSizeLimitMiddleware (line 202)
app.add_middleware(RequestSizeLimitMiddleware)

# 1. CORSMiddleware (lines 182-188) - Actually first in stack
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

**Execution Order**: CORS → Size Limit → Rate Limit → API Key → Route Handler

### 6.3 Router Registration

```python
# Admin routes (line 264)
app.include_router(api_router)  # Contains /admin/*, /webhooks/*

# Website routes (line 268)
app.include_router(website_router)  # /api/v1/*

# WebSocket routes (line 272)
app.include_router(websocket_router)

# Development routes (lines 278-285)
if settings.is_development:
    app.include_router(dev_router)  # /dev/*
```

### 6.4 Lifecycle Events

**Startup** (lines 128-145):
```python
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    # Startup
    logger.info("Starting CarbonCraft API")

    # TODO: Initialize database connection pool    <- Line 135
    # TODO: Initialize Redis connection pool       <- Line 136

    # Start scheduler
    start_scheduler()

    yield

    # Shutdown
    logger.info("Shutting down CarbonCraft API")
    stop_scheduler()

    # TODO: Close database connections            <- Line 159
    # TODO: Close Redis connections               <- Line 160
```

**4 TODOs NOT IMPLEMENTED**:
1. Database connection pool initialization
2. Redis connection pool initialization
3. Database connection cleanup
4. Redis connection cleanup

### 6.5 Static File Serving

```python
# Line 254-256
uploads_dir = Path("uploads")
uploads_dir.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")
```

**🔴 SECURITY**: Uploaded files are publicly accessible at `/uploads/*`

### 6.6 Exception Handlers

**Validation Error Handler** (lines 212-230):
```python
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request, exc):
    logger.error("Request validation failed", ...)
    return JSONResponse(
        status_code=422,
        content={
            "detail": exc.errors(),
            "body": str(exc.body)[:500] if exc.body else None,  # Exposes body
        },
    )
```

**Missing**: No global exception handler for unhandled errors

---

## SECTION 7: Cross-Cutting Concerns

### 7.1 Logging Configuration

**Setup** (main.py lines 31-54):
```python
structlog.configure(
    processors=[
        structlog.stdlib.filter_by_level,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.dev.ConsoleRenderer() if settings.debug else structlog.processors.JSONRenderer(),
    ],
)
```

| Feature | Status | Notes |
|---------|--------|-------|
| Structured Logging | ✅ | structlog |
| JSON Output | ✅ | Production mode |
| Request ID | ❌ | Not implemented |
| Log Level Config | ✅ | Via LOG_LEVEL env var |
| Sensitive Data | ⚠️ | Some endpoints log full data |

### 7.2 Error Handling

**Custom Exceptions**:
- `ConfigurationError` - Config validation failures
- Standard `HTTPException` for API errors

**Error Response Format**:
```json
{
    "detail": "Error message",
    "body": "Request body (validation errors only)"
}
```

**Stack Trace Exposure**:
- Production: ❌ Not exposed (default FastAPI behavior)
- Debug: ⚠️ May be exposed

### 7.3 Environment Detection

**Methods**:
```python
settings.is_production  # environment == "production"
settings.is_staging     # environment == "staging"
settings.is_development # environment == "development"
settings.debug          # Separate debug flag
```

**Environment-Specific Behavior**:

| Feature | Development | Staging/Production |
|---------|-------------|-------------------|
| Debug mode | Configurable | Configurable |
| Docs endpoint | Enabled if debug | Disabled if not debug |
| Dev routes | ✅ Loaded | ❌ Not loaded |
| CORS localhost | ✅ Allowed | ❌ Blocked |
| Cookie secure | ❌ False | ✅ True |

---

## Security Vulnerability Matrix

| Vulnerability | Location | Severity | Exploitability | Data at Risk |
|---------------|----------|----------|----------------|--------------|
| **Dashboard stats no auth** | `/api/admin/dashboard.py` lines 55-544 | 🔴 CRITICAL | Easy - Direct HTTP | All business metrics, revenue |
| **Admin file upload no auth** | `/api/admin/files.py` all endpoints | 🔴 CRITICAL | Easy - Direct HTTP | Storage, potential RCE |
| **Login no rate limit** | `/middleware/rate_limiting.py` line 189 | 🔴 CRITICAL | Medium - Brute force | User accounts |
| **API key bypass if unset** | `/middleware/api_key.py` lines 63-69 | 🟠 HIGH | Config dependent | Website API access |
| **Uploaded files public** | `/main.py` line 256 | 🟠 HIGH | Easy - Direct HTTP | User uploaded files |
| **No refresh token rotation** | `/api/auth.py` | 🟡 MEDIUM | Requires token theft | Session hijack |
| **In-memory rate limit fallback** | `/middleware/rate_limiting.py` | 🟡 MEDIUM | Redis failure | DoS possible |
| **DB lifecycle not managed** | `/main.py` lines 135-160 | 🟡 MEDIUM | Operational | Connection leaks |
| **No password policy** | `/api/auth.py` | 🟡 MEDIUM | User error | Weak passwords |

---

## TODO/FIXME Inventory

| File | Line | Content |
|------|------|---------|
| `/app/main.py` | 135 | `# TODO: Initialize database connection pool` |
| `/app/main.py` | 136 | `# TODO: Initialize Redis connection pool` |
| `/app/main.py` | 159 | `# TODO: Close database connections` |
| `/app/main.py` | 160 | `# TODO: Close Redis connections` |
| `/app/api/admin/scoring.py` | 208 | `# TODO: Get current agent from auth` |
| `/app/api/admin/customers.py` | 113 | `"total_orders": 0,  # TODO: Count actual orders` |
| `/app/api/admin/customers.py` | 114 | `"total_spent": "₹0",  # TODO: Sum actual order totals` |
| `/app/api/admin/customers.py` | 252 | `# TODO: Replace with actual database query` |
| `/app/api/admin/customers.py` | 262 | `# TODO: Replace with actual database query` |

**Total**: 9 TODOs

---

## Dependency Graph

```
                    ┌─────────────┐
                    │  main.py    │
                    └──────┬──────┘
                           │
         ┌─────────────────┼─────────────────┐
         │                 │                 │
         ▼                 ▼                 ▼
   ┌──────────┐     ┌──────────┐     ┌──────────┐
   │ config.py│◄────│ security │     │ database │
   └──────────┘     │   .py    │     │   .py    │
         │          └──────────┘     └────┬─────┘
         │                                │
         │          ┌──────────┐          │
         └─────────►│  deps.py │◄─────────┘
                    └────┬─────┘
                         │
                         ▼
                    ┌──────────┐
                    │auth_     │
                    │service.py│
                    └──────────┘
```

---

## Risk Assessment

### 1. Dashboard Stats Exposure

**Attack Scenario**:
1. Attacker discovers `/admin/dashboard/stats` endpoint
2. No authentication required
3. Makes GET request
4. Receives: total conversations, customers, orders, revenue, lead distribution

**Impact**:
- Competitor intelligence
- Business metric exposure
- Customer count disclosure

**Ease of Exploitation**: **TRIVIAL** - Single HTTP GET request

### 2. Arbitrary File Upload

**Attack Scenario**:
1. Attacker discovers `/admin/files/upload` endpoint
2. No authentication required
3. Uploads malicious file (PHP, JSP, etc.)
4. If file type validation bypassed, potential RCE

**Impact**:
- Server compromise
- Data exfiltration
- Lateral movement

**Ease of Exploitation**: **EASY** - Depends on file validation (not audited)

### 3. Brute Force Login

**Attack Scenario**:
1. Attacker targets `/admin/auth/login`
2. Rate limiting excludes `/admin/auth` prefix
3. Unlimited login attempts possible
4. Dictionary/credential stuffing attacks

**Impact**:
- Account compromise
- Privilege escalation (if admin cracked)

**Ease of Exploitation**: **MEDIUM** - Requires automation but no protection

---

## Questions for Optimization

1. **Why are dashboard endpoints unauthenticated?**
   - Oversight during development?
   - Intentional for some use case?
   - Were they protected at some point and protection removed?

2. **Why is login excluded from rate limiting?**
   - Performance concern?
   - Intended to add separate login rate limiter?

3. **Why does redis.py not exist?**
   - Planned but not implemented?
   - Redis features scattered intentionally?

4. **What's the expected request volume?**
   - Current: 100 req/min rate limit
   - Is this appropriate?

5. **Why are uploaded files publicly accessible?**
   - Business requirement?
   - Should they require authentication?

6. **Is the API key bypass in dev mode intentional?**
   - Line 63-69 of api_key.py allows all requests if key not set
   - Could be deployed to production without key

7. **Why is deduplication using in-memory instead of Redis?**
   - Performance testing showed in-memory sufficient?
   - Redis implementation pending?

8. **Should there be separate access/refresh tokens?**
   - Current: Single JWT refreshed via endpoint
   - Standard: Access token (short) + Refresh token (long)

---

## Authentication Flow Diagram

```
┌──────────┐     POST /admin/auth/login      ┌──────────────┐
│  Client  │ ─────────────────────────────► │  auth.py     │
│ (Browser)│   {email, password}             │  login()     │
└──────────┘                                 └──────┬───────┘
                                                    │
                                                    ▼
                                             ┌──────────────┐
                                             │auth_service  │
                                             │.authenticate │
                                             └──────┬───────┘
                                                    │
                          ┌─────────────────────────┼─────────────────────────┐
                          │                         │                         │
                          ▼                         ▼                         ▼
                    ┌──────────┐            ┌──────────┐            ┌──────────┐
                    │ Find     │            │ Verify   │            │ Create   │
                    │ Agent    │            │ Password │            │ JWT      │
                    │ by Email │            │ (bcrypt) │            │ Token    │
                    └──────────┘            └──────────┘            └──────────┘
                                                                         │
┌──────────┐     Set-Cookie: carboncraft_token=<JWT>                     │
│  Client  │ ◄───────────────────────────────────────────────────────────┘
│ (Browser)│     httponly=true, samesite=lax, secure={is_prod}
└──────────┘

     │
     │  Subsequent Requests
     ▼

┌──────────┐     GET /admin/conversations                     ┌──────────────┐
│  Client  │ ─────────────────────────────────────────────►  │  deps.py     │
│ (Browser)│   Cookie: carboncraft_token=<JWT>                │get_current_  │
└──────────┘                                                  │agent()       │
                                                              └──────┬───────┘
                                                                     │
                          ┌──────────────────────────────────────────┼──────┐
                          │                                          │      │
                          ▼                                          ▼      ▼
                    ┌──────────┐                              ┌──────────┐ ┌──────────┐
                    │ Extract  │                              │ Decode   │ │ Load     │
                    │ Token    │                              │ JWT      │ │ Agent    │
                    │ (Cookie) │                              │(verify)  │ │ from DB  │
                    └──────────┘                              └──────────┘ └──────────┘
```

---

## Summary of Critical Findings

### 🔴 CRITICAL (Fix Immediately)

1. **7 Dashboard endpoints missing authentication** (`/api/admin/dashboard.py`)
   - Lines 55-544 expose all business metrics
   - `get_current_agent` is imported but not used

2. **11 Admin file upload endpoints missing authentication** (`/api/admin/files.py`)
   - All CRUD operations on files unprotected
   - Arbitrary file upload possible

3. **Login endpoint excluded from rate limiting**
   - `/admin/auth` prefix in exclude_paths
   - Brute force attacks possible

### 🟠 HIGH Priority

4. **Website API key bypass if not configured**
   - Lines 63-69 of `api_key.py` allow all requests
   - Risk if deployed without WEBSITE_API_KEY set

5. **Uploaded files publicly accessible**
   - `/uploads/` mounted as static files
   - No access control on uploaded content

### 🟡 MEDIUM Priority

6. **Database/Redis lifecycle not managed**
   - 4 TODOs in main.py not implemented
   - Connection leaks possible

7. **No refresh token rotation**
   - Same token re-issued on refresh
   - Extended attack window if token compromised

8. **Minimal password policy**
   - Only 6 character minimum
   - No complexity requirements

---

## Appendix: File Locations Quick Reference

```
/opt/carboncraft/backend/app/
├── core/
│   ├── config.py           # 469 lines - Configuration
│   ├── security.py         # 284 lines - Size limits, validation
│   ├── database.py         # 104 lines - SQLAlchemy setup
│   ├── rate_limits.py      # 140 lines - Tier configuration
│   └── redis.py            # DOES NOT EXIST
├── middleware/
│   ├── rate_limiting.py    # 252 lines - Active rate limiter
│   └── api_key.py          # 102 lines - Website API key check
├── api/
│   ├── __init__.py         # 30 lines - Router assembly
│   ├── deps.py             # 158 lines - Auth dependencies
│   ├── auth.py             # 488 lines - Auth endpoints
│   ├── admin/
│   │   ├── __init__.py     # 40 lines - Admin router
│   │   ├── dashboard.py    # 841 lines - UNAUTH ENDPOINTS
│   │   └── files.py        # 280 lines - UNAUTH ENDPOINTS
│   └── website/
│       ├── __init__.py     # 20 lines - Website router
│       └── files.py        # 230 lines - API key protected
├── services/
│   └── auth_service.py     # 397 lines - JWT, passwords
└── main.py                 # 305 lines - App entry point
```

---

**Report Completed**: December 8, 2025
**Total Lines Reviewed**: ~3,500 lines
**Critical Vulnerabilities Found**: 3
**High Priority Issues**: 2
**Medium Priority Issues**: 3

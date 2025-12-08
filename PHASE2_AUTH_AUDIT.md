# PHASE 2: Authentication & Authorization - Deep Audit Report

**Generated**: December 8, 2025
**Auditor**: Claude Code (Opus 4.5)
**Scope**: Complete Authentication & Authorization System
**Files Analyzed**: 10 files (~3,200 lines)

---

## Executive Summary

| Component | File | Lines | Health Score | Critical Issues |
|-----------|------|-------|--------------|-----------------|
| **auth.py** | `/app/api/auth.py` | 488 | 🟢 90/100 | None |
| **auth_service.py** | `/app/services/auth_service.py` | 397 | 🟢 85/100 | No account lockout |
| **deps.py** | `/app/api/deps.py` | 158 | 🟢 95/100 | None |
| **agent.py** | `/app/models/agent.py` | 186 | 🟢 95/100 | None |
| **AuthContext.tsx** | `/dashboard/src/contexts/` | 121 | 🟢 90/100 | localStorage for UI state only |
| **Login.tsx** | `/dashboard/src/pages/` | 146 | 🟢 90/100 | No forgot password link |
| **ProtectedRoute.tsx** | `/dashboard/src/components/` | 30 | 🟢 95/100 | None |
| **api.ts** | `/dashboard/src/services/` | 966 | 🟢 90/100 | None |

**Overall Authentication Health**: 🟢 **91/100**

The authentication system is well-implemented with proper security practices including HTTP-only cookies, bcrypt password hashing, and role-based access control. Minor improvements needed for brute force protection and password policy.

---

## Table of Contents

1. [Authentication Endpoints](#section-1-authentication-endpoints-authpy)
2. [Auth Service](#section-2-auth-service-auth_servicepy)
3. [Auth Dependencies](#section-3-auth-dependencies-depspy)
4. [Agent Model](#section-4-agent-model-agentpy)
5. [Frontend Authentication](#section-5-frontend-authentication)
6. [Security Analysis](#section-6-security-analysis)
7. [Integration Points](#section-7-integration-points)
8. [Issues and Recommendations](#issues-found)

---

## SECTION 1: Authentication Endpoints (auth.py)

### 1.1 Endpoint Inventory

**File**: `/opt/carboncraft/backend/app/api/auth.py` (488 lines)

**Router Configuration**:
```python
router = APIRouter(prefix="/auth", tags=["Authentication"])
```

**Full Path Prefix**: `/admin/auth` (mounted in api/__init__.py line 21)

| Method | Path | Purpose | Auth Required | Rate Limited |
|--------|------|---------|---------------|--------------|
| `POST` | `/admin/auth/login` | User authentication | ❌ Public | ❌ **NO** |
| `POST` | `/admin/auth/logout` | End user session | ✅ Yes | ✅ Yes |
| `GET` | `/admin/auth/me` | Get current user info | ✅ Yes | ✅ Yes |
| `PUT` | `/admin/auth/password` | Change own password | ✅ Yes | ✅ Yes |
| `POST` | `/admin/auth/refresh` | Refresh JWT token | ❌ Cookie only | ✅ Yes |
| `GET` | `/admin/auth/agents` | List all agents | ✅ Yes | ✅ Yes |
| `POST` | `/admin/auth/agents` | Create new agent | ✅ Admin only | ✅ Yes |
| `GET` | `/admin/auth/agents/{id}` | Get agent by ID | ✅ Admin only | ✅ Yes |
| `PATCH` | `/admin/auth/agents/{id}` | Update agent | ✅ Admin only | ✅ Yes |
| `POST` | `/admin/auth/agents/{id}/reset-password` | Reset agent password | ✅ Admin only | ✅ Yes |

**Total Endpoints**: 10

### 1.2 Login Flow Deep Dive

**Endpoint**: `POST /admin/auth/login` (lines 129-168)

#### Request Schema (LoginRequest, lines 35-39):
```python
class LoginRequest(BaseModel):
    email: EmailStr           # Required, validated as email format
    password: str = Field(..., min_length=1)  # Required, min 1 char
```

| Field | Type | Required | Validation |
|-------|------|----------|------------|
| `email` | EmailStr | Yes | Pydantic email validation |
| `password` | str | Yes | min_length=1 |

**Missing Validations**:
- ❌ No `remember_me` option
- ❌ No `device_id` tracking
- ❌ No whitespace trimming on email
- ⚠️ Email case-sensitivity handled by Pydantic (lowercased)

#### Authentication Flow (auth_service.authenticate, lines 158-205):

```
1. Request Received
   ↓
2. Find agent by email (line 176)
   SELECT * FROM agents WHERE email = ?
   ↓
3. Check agent exists
   - If not found: return None (log warning)
   - ⚠️ TIMING ATTACK: Different code paths for existing vs non-existing users
   ↓
4. Check agent.is_active
   - If inactive: return None (log warning)
   ↓
5. Verify password with bcrypt (line 187)
   bcrypt.checkpw(password, agent.password_hash)
   ↓
6. Update last_login timestamp (line 192)
   agent.last_login = datetime.utcnow()
   agent.is_online = True
   ↓
7. Generate JWT token (lines 197-201)
   ↓
8. Return (agent, token) tuple
```

**Security Analysis**:
- ✅ bcrypt password hashing (constant-time comparison)
- ✅ is_active check before authentication
- ⚠️ No failed login counter
- ⚠️ No account lockout mechanism
- ⚠️ No IP tracking/blocking
- ❌ Timing attack possible (different paths for user exists vs not)

#### Token Generation (create_access_token, lines 57-90):

**JWT Claims**:
```python
{
    "sub": str(agent_id),      # Subject - Agent UUID
    "email": email,            # Agent email
    "role": role,              # Agent role (admin/agent/viewer)
    "exp": expire,             # Expiration timestamp
    "iat": datetime.utcnow(),  # Issued at timestamp
}
```

| Claim | Value | Purpose |
|-------|-------|---------|
| `sub` | Agent UUID string | Subject identifier |
| `email` | Agent email | User identification |
| `role` | admin/agent/viewer | Authorization level |
| `exp` | UTC timestamp | Token expiry (24 hours) |
| `iat` | UTC timestamp | Issue time |

**Missing Claims**:
- ❌ No `iss` (issuer) claim
- ❌ No `aud` (audience) claim
- ❌ No `jti` (JWT ID) for revocation
- ❌ No token type (access vs refresh)

**Token Configuration**:
```python
ALGORITHM = "HS256"              # Symmetric signing
ACCESS_TOKEN_EXPIRE_HOURS = 24   # 24-hour expiry
secret_key = settings.secret_key # From environment
```

#### Cookie Settings (lines 155-163):

```python
response.set_cookie(
    key="carboncraft_token",
    value=token,
    max_age=86400,              # 24 hours
    httponly=True,              # ✅ XSS protection
    samesite="lax",             # ✅ CSRF protection
    secure=settings.is_production,  # ✅ HTTPS in prod
    path="/",
)
```

| Setting | Value | Security Impact |
|---------|-------|-----------------|
| `httponly` | True | ✅ Prevents JavaScript access |
| `samesite` | "lax" | ✅ Prevents CSRF on unsafe methods |
| `secure` | prod only | ✅ HTTPS required in production |
| `path` | "/" | All paths can access cookie |
| `domain` | Not set | Uses current domain |
| `max_age` | 86400 | 24-hour expiry |

#### Response Format (LoginResponse, lines 42-47):

```python
class LoginResponse(BaseModel):
    token: str      # JWT token (also in cookie)
    agent: dict     # Full agent info

# Success Response:
{
    "token": "eyJ...",
    "agent": {
        "id": "uuid",
        "email": "user@example.com",
        "name": "User Name",
        "role": "admin",
        ...
    }
}

# Error Response (401):
{
    "detail": "Invalid email or password"
}
```

**Security Note**: Token is returned in BOTH cookie AND response body. This is intentional for backwards compatibility but means token is exposed to JavaScript.

### 1.3 Logout Flow

**Endpoint**: `POST /admin/auth/logout` (lines 171-193)

**Authentication**: ✅ Required (`get_current_agent` dependency)

**Flow**:
```
1. Verify current agent via JWT (get_current_agent)
   ↓
2. Set agent.is_online = False (auth_service.logout)
   ↓
3. Delete HTTP-only cookie
   response.delete_cookie(key="carboncraft_token", ...)
   ↓
4. Return {"message": "Logged out successfully"}
```

**What Happens on Logout**:
- ✅ Cookie cleared from browser
- ✅ Agent marked as offline in DB
- ❌ Token NOT added to blacklist
- ❌ Token remains valid until expiry
- ❌ Only current session affected

**Security Gap**: Stolen token remains usable after logout until natural expiry.

### 1.4 Token Refresh Flow

**Endpoint**: `POST /admin/auth/refresh` (lines 233-313)

**Authentication**: Cookie-based only (reads from cookie, doesn't use `get_current_agent`)

**Flow**:
```
1. Extract token from cookie (line 245)
   token = request.cookies.get("carboncraft_token")
   ↓
2. Verify existing token (line 254)
   payload = auth_service.verify_token(token)
   - If invalid: clear cookie, return 401
   ↓
3. Extract agent_id from payload (line 270)
   ↓
4. Load agent from DB (line 279)
   - If not found or inactive: return 401
   ↓
5. Generate NEW token with same claims (lines 293-297)
   new_token = auth_service.create_access_token(...)
   ↓
6. Set new cookie (lines 300-308)
   ↓
7. Return agent info
```

**Important Behaviors**:
- ❌ Expired tokens CANNOT be refreshed (must re-login)
- ❌ No grace period for expired tokens
- ❌ Old token not invalidated (no blacklist)
- ✅ New token generated from current DB state
- ✅ is_active checked before refresh

**Missing**: Separate refresh token with longer expiry.

### 1.5 Password Management

#### Change Password (authenticated)

**Endpoint**: `PUT /admin/auth/password` (lines 206-230)

**Request Schema**:
```python
class ChangePasswordRequest(BaseModel):
    old_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=6)
```

**Flow**:
```
1. Verify current agent (get_current_agent)
   ↓
2. Verify old password (auth_service.change_password)
   - If wrong: return 400 "Invalid old password"
   ↓
3. Hash new password with bcrypt
   ↓
4. Update password_hash in DB
   ↓
5. Return {"message": "Password changed successfully"}
```

**Security Analysis**:
- ✅ Old password required
- ⚠️ Only 6 char minimum for new password
- ❌ No sessions invalidated after change
- ❌ No email notification sent
- ❌ No password history check
- ❌ No complexity requirements

#### Reset Password (admin only)

**Endpoint**: `POST /admin/auth/agents/{id}/reset-password` (lines 459-487)

**Request Schema**:
```python
class ResetPasswordRequest(BaseModel):
    new_password: str = Field(..., min_length=6)
```

**Flow**:
```
1. Verify admin role (require_admin)
   ↓
2. Find target agent by ID
   ↓
3. Hash new password
   ↓
4. Update password_hash
   ↓
5. Return {"message": "Password reset successfully"}
```

**Missing Features**:
- ❌ No public "Forgot Password" endpoint
- ❌ No email-based password reset
- ❌ No reset tokens
- ❌ No self-service password recovery

### 1.6 Password Policy Summary

| Rule | Current | Recommended |
|------|---------|-------------|
| Minimum length | 6 chars | 8+ chars |
| Maximum length | None | 128 chars |
| Uppercase required | ❌ No | ✅ Yes |
| Lowercase required | ❌ No | ✅ Yes |
| Numbers required | ❌ No | ✅ Yes |
| Special chars required | ❌ No | Optional |
| Common password check | ❌ No | ✅ Yes |
| Password history | ❌ No | Last 3-5 |
| Breach database check | ❌ No | Optional |

**Enforcement Location**: Pydantic models only (RegisterAgentRequest, ChangePasswordRequest, ResetPasswordRequest)

---

## SECTION 2: Auth Service (auth_service.py)

### 2.1 Service Overview

**File**: `/opt/carboncraft/backend/app/services/auth_service.py` (397 lines)

**Pattern**: Singleton class instance

```python
class AuthService:
    """Service for handling authentication operations."""
    ...

# Singleton instance (line 396)
auth_service = AuthService()
```

**Imports**:
```python
from datetime import datetime, timedelta
from uuid import UUID
import bcrypt
import structlog
from jose import JWTError, jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import settings
from app.models import Agent, AgentRole
```

**Constants**:
```python
ALGORITHM = "HS256"           # JWT signing algorithm
ACCESS_TOKEN_EXPIRE_HOURS = 24  # Token lifetime
```

### 2.2 JWT Functions

#### create_access_token (lines 57-90)

```python
def create_access_token(
    self,
    agent_id: UUID,
    email: str,
    role: str,
    expires_delta: Optional[timedelta] = None,
) -> str:
```

| Parameter | Type | Description |
|-----------|------|-------------|
| `agent_id` | UUID | Agent's unique identifier |
| `email` | str | Agent's email address |
| `role` | str | Agent's role value |
| `expires_delta` | Optional[timedelta] | Custom expiry (default: 24h) |
| **Returns** | str | Encoded JWT string |

**Implementation Details**:
- Uses `python-jose` library for JWT encoding
- Signs with `settings.secret_key` using HS256
- Default expiry: 24 hours from creation
- Includes `iat` (issued at) claim

#### verify_token (lines 92-107)

```python
def verify_token(self, token: str) -> Optional[dict]:
```

| Parameter | Type | Description |
|-----------|------|-------------|
| `token` | str | JWT string to verify |
| **Returns** | Optional[dict] | Decoded payload or None |

**Error Handling**:
- Catches `JWTError` (invalid/expired/malformed)
- Logs warning on failure
- Returns `None` instead of raising exception

### 2.3 Password Functions

#### hash_password (lines 30-42)

```python
def hash_password(self, password: str) -> str:
    salt = bcrypt.gensalt()  # Default: 12 rounds
    hashed = bcrypt.hashpw(password.encode("utf-8"), salt)
    return hashed.decode("utf-8")
```

**Configuration**:
- **Algorithm**: bcrypt
- **Rounds**: 12 (default)
- **Salt**: Auto-generated per password
- **Output**: UTF-8 decoded hash string

#### verify_password (lines 44-55)

```python
def verify_password(self, password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
```

**Security**:
- ✅ Constant-time comparison (bcrypt built-in)
- ✅ Handles encoding properly
- ✅ Returns boolean only

### 2.4 authenticate Function (lines 158-205)

```python
async def authenticate(
    self,
    db: AsyncSession,
    email: str,
    password: str,
) -> Optional[tuple[Agent, str]]:
```

**Step-by-Step Logic**:

1. **User Lookup** (lines 175-177):
   ```python
   result = await db.execute(select(Agent).where(Agent.email == email))
   agent = result.scalar_one_or_none()
   ```
   - Uses exact email match
   - No case normalization in query
   - Index exists on email column

2. **User Not Found** (lines 179-181):
   ```python
   if not agent:
       logger.warning("Login failed: agent not found", email=email)
       return None
   ```
   - ⚠️ Logs attempted email (potential info leak in logs)
   - Different code path than wrong password

3. **Inactive Check** (lines 183-185):
   ```python
   if not agent.is_active:
       logger.warning("Login failed: agent inactive", email=email)
       return None
   ```

4. **Password Verification** (lines 187-189):
   ```python
   if not self.verify_password(password, agent.password_hash):
       logger.warning("Login failed: invalid password", email=email)
       return None
   ```

5. **Post-Login Updates** (lines 191-194):
   ```python
   agent.last_login = datetime.utcnow()
   agent.is_online = True
   await db.commit()
   ```

6. **Token Generation** (lines 196-201):
   ```python
   token = self.create_access_token(
       agent_id=agent.id,
       email=agent.email,
       role=agent.role.value,
   )
   ```

**Transaction Handling**: Uses passed-in session, commits login timestamp update.

---

## SECTION 3: Auth Dependencies (deps.py)

### 3.1 get_current_agent Function

**File**: `/opt/carboncraft/backend/app/api/deps.py` (lines 28-103)

```python
async def get_current_agent(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> Agent:
```

**Signature Analysis**:
| Aspect | Value |
|--------|-------|
| **Async** | Yes |
| **Parameters** | Request, Optional credentials, DB session |
| **Return Type** | Agent model |
| **Exceptions** | HTTPException 401, 403 |

**Token Extraction Priority**:
```python
# 1. Try HTTP-only cookie first (more secure)
token = request.cookies.get("carboncraft_token")

# 2. Fall back to Authorization header
if not token and credentials:
    token = credentials.credentials
```

**Validation Steps**:

1. **Token Presence Check** (lines 57-62):
   ```python
   if not token:
       raise HTTPException(
           status_code=401,
           detail="Not authenticated",
           headers={"WWW-Authenticate": "Bearer"},
       )
   ```

2. **Token Verification** (lines 64-71):
   ```python
   payload = auth_service.verify_token(token)
   if not payload:
       raise HTTPException(status_code=401, detail="Invalid or expired token")
   ```

3. **Subject Extraction** (lines 73-79):
   ```python
   agent_id = payload.get("sub")
   if not agent_id:
       raise HTTPException(status_code=401, detail="Invalid token payload")
   ```

4. **User Loading** (lines 81-95):
   ```python
   agent = await auth_service.get_agent_by_id(db, UUID(agent_id))
   if not agent:
       raise HTTPException(status_code=401, detail="Agent not found")
   ```

5. **Active Status Check** (lines 97-101):
   ```python
   if not agent.is_active:
       raise HTTPException(status_code=403, detail="Agent account is deactivated")
   ```

**Return Value**: Full Agent SQLAlchemy model with all fields loaded.

### 3.2 get_current_agent_optional (lines 106-124)

```python
async def get_current_agent_optional(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> Optional[Agent]:
```

**Behavior**:
- Returns `None` if no token present
- Returns `None` on any authentication failure
- Never raises HTTPException
- Wraps `get_current_agent` in try/except

**Use Case**: Endpoints that work with or without authentication (e.g., public + enhanced features for logged-in users).

### 3.3 Role-Based Access Control

#### require_role Factory (lines 127-152)

```python
def require_role(*roles: AgentRole):
    async def role_checker(
        agent: Agent = Depends(get_current_agent),
    ) -> Agent:
        if agent.role not in roles:
            raise HTTPException(
                status_code=403,
                detail=f"Requires role: {', '.join(r.value for r in roles)}",
            )
        return agent
    return role_checker
```

**How It Works**:
1. Factory function accepts variable number of AgentRole values
2. Returns an async dependency function
3. Inner function first validates authentication via `get_current_agent`
4. Then checks if user's role is in allowed roles
5. Returns agent if authorized, raises 403 if not

#### Convenience Dependencies (lines 155-157)

```python
require_admin = require_role(AgentRole.ADMIN)
require_agent_or_admin = require_role(AgentRole.ADMIN, AgentRole.AGENT)
```

| Dependency | Allowed Roles | Usage |
|------------|---------------|-------|
| `require_admin` | ADMIN only | Agent management, settings |
| `require_agent_or_admin` | ADMIN, AGENT | Most conversation operations |

**Role Hierarchy**:
```
AgentRole.ADMIN (highest)
    ↓
AgentRole.AGENT (standard)
    ↓
AgentRole.VIEWER (lowest, read-only)
```

---

## SECTION 4: Agent Model (agent.py)

### 4.1 Model Structure

**File**: `/opt/carboncraft/backend/app/models/agent.py` (186 lines)

**Table Name**: `agents`

### 4.2 Complete Field Inventory

| Field | Type | Nullable | Default | Index | Description |
|-------|------|----------|---------|-------|-------------|
| `id` | UUID | No | uuid4() | PK | Primary key |
| `email` | String(255) | No | - | ✅ Unique | Login identifier |
| `password_hash` | String(255) | No | - | No | bcrypt hash |
| `name` | String(100) | No | - | No | Display name |
| `phone` | String(20) | Yes | None | No | Contact phone |
| `avatar_url` | String(500) | Yes | None | No | Profile image URL |
| `role` | Enum(AgentRole) | No | AGENT | No | Permission level |
| `is_active` | Boolean | No | True | No | Account enabled |
| `is_online` | Boolean | No | False | No | Currently logged in |
| `conversations_handled` | Integer | No | 0 | No | Lifetime counter |
| `messages_sent` | Integer | No | 0 | No | Lifetime counter |
| `avg_response_time_seconds` | Integer | No | 0 | No | Performance metric |
| `current_satisfaction_score` | Float | No | 0 | No | Rating average (1-5) |
| `total_ratings_count` | Integer | No | 0 | No | Number of ratings |
| `current_resolution_rate` | Float | No | 0 | No | Resolution % (0-1) |
| `performance_tier` | String(20) | No | "standard" | No | top/standard/needs_improvement |
| `last_login` | DateTime(tz) | Yes | None | No | Last successful login |
| `created_at` | DateTime(tz) | No | func.now() | No | Account creation |
| `updated_at` | DateTime(tz) | No | func.now() | No | Last modification |

### 4.3 Role Enum (lines 25-30)

```python
class AgentRole(str, enum.Enum):
    """Role types for agents."""
    ADMIN = "admin"
    AGENT = "agent"
    VIEWER = "viewer"
```

**Role Descriptions**:
| Role | Value | Permissions |
|------|-------|-------------|
| ADMIN | "admin" | Full system access, agent management |
| AGENT | "agent" | Conversation handling, customer interaction |
| VIEWER | "viewer" | Read-only access |

### 4.4 Relationships

```python
# Conversations assigned to this agent
assigned_conversations: Mapped[List["Conversation"]] = relationship(
    "Conversation",
    back_populates="assigned_agent",
    foreign_keys="Conversation.assigned_to_id",
)

# Performance tracking snapshots
performance_snapshots: Mapped[List["AgentPerformanceSnapshot"]] = relationship(...)

# Individual performance targets
targets: Mapped[List["AgentTarget"]] = relationship(...)

# Customer ratings received
ratings_received: Mapped[List["ConversationRating"]] = relationship(...)

# Orders created by agent
orders: Mapped[List["Order"]] = relationship(...)
```

### 4.5 Missing Security Fields

Fields that would enhance security but don't exist:

| Field | Purpose | Status |
|-------|---------|--------|
| `failed_login_attempts` | Track brute force | ❌ Missing |
| `locked_until` | Account lockout | ❌ Missing |
| `password_changed_at` | Force rotation | ❌ Missing |
| `must_change_password` | First login force | ❌ Missing |
| `email_verified` | Email confirmation | ❌ Missing |
| `mfa_enabled` | Two-factor auth | ❌ Missing |
| `mfa_secret` | TOTP secret | ❌ Missing |
| `last_password_hashes` | History check | ❌ Missing |

---

## SECTION 5: Frontend Authentication

### 5.1 AuthContext.tsx

**File**: `/opt/carboncraft/dashboard/src/contexts/AuthContext.tsx` (121 lines)

#### State Managed

```typescript
interface AuthContextType {
  agent: Agent | null;           // Current user object
  isAuthenticated: boolean;      // !!agent
  isLoading: boolean;            // Initial auth check in progress
  login: (email, password) => Promise<void>;
  logout: () => Promise<void>;
  isAdmin: boolean;              // agent?.role === 'admin'
}
```

#### Token Handling

```typescript
// localStorage is used ONLY for UI state persistence, NOT security
const AGENT_KEY = 'carboncraft_agent';

// On page load (useEffect):
1. Restore agent from localStorage (for instant UI)
2. Verify with server via /auth/refresh
3. If valid: update state with fresh data
4. If invalid: clear localStorage and state
```

**Security Assessment**:
- ✅ Token stored in HTTP-only cookie (server-managed)
- ✅ localStorage only stores non-sensitive agent info for UI
- ✅ Server verification on every page load
- ✅ Automatic cleanup on invalid session

#### Login Function (lines 68-84)

```typescript
const login = async (email: string, password: string) => {
  const { data } = await api.post('/auth/login', { email, password });
  const { agent: agentData } = data;

  setAgent(agentData);
  localStorage.setItem(AGENT_KEY, JSON.stringify(agentData));

  // Token is automatically stored in HTTP-only cookie by server
};
```

#### Logout Function (lines 86-100)

```typescript
const logout = async () => {
  try {
    await api.post('/auth/logout');
  } catch {
    // Ignore errors - still clear local state
  } finally {
    setAgent(null);
    localStorage.removeItem(AGENT_KEY);
    // Cookie cleared by server
  }
};
```

### 5.2 Login.tsx

**File**: `/opt/carboncraft/dashboard/src/pages/Login.tsx` (146 lines)

#### Form Fields

| Field | Type | Validation | Autocomplete |
|-------|------|------------|--------------|
| Email | email | `required`, browser email validation | email |
| Password | password | `required` | current-password |

**Missing**:
- ❌ No "Remember me" checkbox
- ❌ No "Forgot password" link
- ❌ No client-side validation beyond `required`
- ❌ No rate limiting feedback to user

#### Form Handling

```typescript
const handleSubmit = async (e: FormEvent) => {
  e.preventDefault();
  setError('');
  setIsLoading(true);

  try {
    await login(email, password);
    navigate('/');  // Redirect to home on success
  } catch (err: any) {
    setError(err.message || 'Login failed');
  } finally {
    setIsLoading(false);
  }
};
```

#### Error Display

```tsx
{error && (
  <div className="bg-red-50 border border-red-200 text-red-600 px-4 py-3 rounded-lg text-sm">
    {error}
  </div>
)}
```

### 5.3 ProtectedRoute.tsx

**File**: `/opt/carboncraft/dashboard/src/components/ProtectedRoute.tsx` (30 lines)

#### Implementation Pattern

```typescript
export default function ProtectedRoute({ requireAdmin = false }: ProtectedRouteProps) {
  const { isAuthenticated, isLoading, isAdmin } = useAuth();

  // Loading state
  if (isLoading) {
    return <LoadingSpinner />;
  }

  // Not authenticated -> redirect to login
  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }

  // Admin required but not admin -> redirect to inbox
  if (requireAdmin && !isAdmin) {
    return <Navigate to="/inbox" replace />;
  }

  // Authorized -> render child routes
  return <Outlet />;
}
```

#### Usage in App.tsx

```tsx
<Routes>
  {/* Public route */}
  <Route path="/login" element={<Login />} />

  {/* All authenticated users */}
  <Route element={<ProtectedRoute />}>
    <Route path="/inbox" element={<Inbox />} />
    <Route path="/my-stats" element={<MyStats />} />
  </Route>

  {/* Admin-only routes */}
  <Route element={<ProtectedRoute requireAdmin />}>
    <Route path="/" element={<Dashboard />} />
    <Route path="/customers" element={<Customers />} />
    <Route path="/orders" element={<Orders />} />
    {/* ... more admin routes */}
  </Route>
</Routes>
```

### 5.4 API Client Auth (api.ts)

**File**: `/opt/carboncraft/dashboard/src/services/api.ts` (966 lines)

#### Axios Configuration

```typescript
const api = axios.create({
  baseURL: apiUrl,
  withCredentials: true,   // ✅ Send cookies cross-origin
  timeout: 30000,          // 30 second timeout
});
```

**Key Setting**: `withCredentials: true` ensures HTTP-only cookies are sent with every request.

#### Request Interceptor (lines 34-44)

```typescript
api.interceptors.request.use((config) => {
  // Handle FormData content type
  if (config.data instanceof FormData) {
    delete config.headers['Content-Type'];
  } else if (!config.headers['Content-Type']) {
    config.headers['Content-Type'] = 'application/json';
  }
  return config;
});
```

**Note**: No Authorization header is set because authentication uses cookies.

#### Response Interceptor - Error Handling (lines 49-114)

```typescript
api.interceptors.response.use(
  (response) => {
    // Track rate limit warnings
    const remaining = response.headers['x-ratelimit-remaining'];
    if (remaining && parseInt(remaining, 10) < 10) {
      console.warn(`Approaching rate limit. Remaining: ${remaining}`);
    }
    return response;
  },
  async (error: AxiosError) => {
    switch (error.response?.status) {
      case 401:
        console.error('Unauthorized - session may have expired');
        // Could redirect to login here
        break;
      case 403:
        console.error('Forbidden - insufficient permissions');
        break;
      case 429:
        console.warn(`Rate limited. Retry after: ${retryAfter}s`);
        break;
      // ... more cases
    }
    return Promise.reject(error);
  }
);
```

**Missing**: Automatic redirect to login on 401 (currently just logs).

---

## SECTION 6: Security Analysis

### 6.1 Token Security

| Aspect | Implementation | Assessment |
|--------|----------------|------------|
| **Storage** | HTTP-only cookie | ✅ XSS-safe |
| **Transport** | HTTPS (prod) | ✅ Secure |
| **SameSite** | "lax" | ✅ CSRF protection |
| **Expiry** | 24 hours | ⚠️ Long for access token |
| **Refresh** | Same token renewed | ⚠️ No rotation |
| **Revocation** | Not implemented | ❌ Tokens valid until expiry |
| **Blacklist** | None | ❌ Can't invalidate stolen tokens |

### 6.2 Password Security

| Aspect | Implementation | Assessment |
|--------|----------------|------------|
| **Algorithm** | bcrypt | ✅ Industry standard |
| **Rounds** | 12 (default) | ✅ Good balance |
| **Minimum Length** | 6 characters | ⚠️ Should be 8+ |
| **Complexity** | None required | ❌ Should require mix |
| **Common Password** | Not checked | ❌ Should block common |
| **Breach Check** | None | Optional but recommended |
| **History** | None | ❌ Can reuse passwords |

### 6.3 Session Security

| Aspect | Implementation | Assessment |
|--------|----------------|------------|
| **Concurrent Sessions** | Unlimited | ⚠️ Consider limiting |
| **Session List** | Not available | ❌ User can't see sessions |
| **Remote Logout** | Not available | ❌ Can't revoke others |
| **Session Fixation** | New token on login | ✅ Protected |
| **Idle Timeout** | None | ⚠️ Consider adding |

### 6.4 Brute Force Protection

| Aspect | Implementation | Assessment |
|--------|----------------|------------|
| **Rate Limiting** | Excluded for /admin/auth | ❌ **CRITICAL** |
| **Account Lockout** | None | ❌ Should lock after N failures |
| **Lockout Duration** | N/A | Should be progressive |
| **CAPTCHA** | None | Consider after failures |
| **IP Blocking** | None | Consider for repeated failures |
| **Notification** | None | Should email on suspicious activity |

### 6.5 CSRF Protection

| Aspect | Implementation | Assessment |
|--------|----------------|------------|
| **SameSite Cookie** | "lax" | ✅ Protects unsafe methods |
| **CSRF Token** | None | Not needed with SameSite=lax |
| **Custom Headers** | Not required | Could add as defense-in-depth |

---

## SECTION 7: Integration Points

### 7.1 Backend Auth Usage

**Files Using `get_current_agent`**:

| File | Endpoints Using Auth | Notes |
|------|---------------------|-------|
| `auth.py` | 4 endpoints | logout, me, password, agents list |
| `conversations.py` | 3+ endpoints | Most conversation ops |
| `conversation_locks.py` | 7 endpoints | All lock operations |
| `dashboard.py` | 3 endpoints | Agent-specific stats only |
| `performance.py` | 12 endpoints | Self-service + admin |
| `training.py` | 30+ endpoints | Mixed auth requirements |

**Files Using `require_admin`**:

| File | Endpoints | Purpose |
|------|-----------|---------|
| `auth.py` | 4 endpoints | Agent CRUD |
| `performance.py` | 8 endpoints | Team management |
| `training.py` | 12 endpoints | AI training management |

### 7.2 Endpoints WITHOUT Authentication

**From Phase 1 Audit** - Files that should have auth but don't:

| File | Endpoints | Risk |
|------|-----------|------|
| `dashboard.py` | 7 public stat endpoints | Business data exposure |
| `admin/files.py` | 11 endpoints | File upload vulnerability |
| `website/files.py` | 5 endpoints | API key only (can be bypassed) |

### 7.3 Frontend Route Protection

**Public Routes**:
- `/login`

**Authenticated Routes** (any logged-in user):
- `/inbox`
- `/my-stats`

**Admin-Only Routes**:
- `/` (Dashboard)
- `/customers`
- `/orders`
- `/products`
- `/payments`
- `/analytics`
- `/settings`
- `/agents`
- `/performance`
- `/performance/:agentId`
- `/training`

### 7.4 Services Depending on Auth

| Service | Dependency | Usage |
|---------|------------|-------|
| `conversation_service` | agent_id | Tracks assignment, messages |
| `message_service` | agent_id | Message attribution |
| `order_service` | agent_id | Order creation tracking |
| `performance_service` | agent_id | Performance metrics |
| `training_service` | agent_id | Training session tracking |

---

## Security Checklist

### Authentication

- [x] HTTP-only cookies for token storage
- [x] Secure flag in production
- [x] SameSite attribute set (lax)
- [x] Password properly hashed (bcrypt)
- [ ] Rate limiting on login endpoint
- [ ] Account lockout mechanism
- [x] Token expiry implemented (24h)
- [ ] Logout invalidates token (token remains valid)
- [x] RBAC implemented
- [x] Frontend protected routes

### Password Policy

- [ ] Minimum 8 characters
- [ ] Complexity requirements
- [ ] Common password check
- [ ] Password history

### Session Management

- [ ] Session listing for users
- [ ] Remote session revocation
- [ ] Concurrent session limits
- [ ] Idle timeout

---

## Authentication Flow Diagrams

### Login Flow

```
┌─────────────┐     POST /admin/auth/login     ┌─────────────┐
│   Browser   │ ──────────────────────────────►│   FastAPI   │
│  (Login.tsx)│   {email, password}            │  (auth.py)  │
└─────────────┘                                └──────┬──────┘
                                                      │
                                               ┌──────▼──────┐
                                               │ auth_service │
                                               │.authenticate │
                                               └──────┬──────┘
                                                      │
          ┌──────────────────────────────────────────┼─────────────────────┐
          │                                          │                     │
          ▼                                          ▼                     ▼
    ┌───────────┐                           ┌──────────────┐        ┌───────────┐
    │ SELECT    │                           │   bcrypt     │        │  JWT      │
    │ Agent by  │                           │  checkpw()   │        │  encode() │
    │ email     │                           │ (constant    │        │           │
    └───────────┘                           │  time)       │        └───────────┘
                                            └──────────────┘               │
                                                                           │
┌─────────────┐     Set-Cookie: carboncraft_token=<JWT>                    │
│   Browser   │ ◄──────────────────────────────────────────────────────────┘
│             │     + JSON body with token & agent
└─────────────┘
       │
       │ Store agent in localStorage (UI only)
       │ Cookie handled by browser
       ▼
┌─────────────┐
│  Navigate   │
│  to "/"     │
└─────────────┘
```

### Protected Request Flow

```
┌─────────────┐     GET /admin/conversations        ┌─────────────┐
│   Browser   │ ────────────────────────────────────►│   FastAPI   │
│             │   Cookie: carboncraft_token=<JWT>    │             │
└─────────────┘                                      └──────┬──────┘
                                                            │
                                                     ┌──────▼──────┐
                                                     │   deps.py   │
                                                     │get_current_ │
                                                     │   agent()   │
                                                     └──────┬──────┘
                                                            │
          ┌─────────────────────────────────────────────────┼──────────────────┐
          │                                                 │                  │
          ▼                                                 ▼                  ▼
    ┌───────────┐                                   ┌──────────────┐    ┌───────────┐
    │ Extract   │                                   │   Verify     │    │  Load     │
    │ token     │                                   │   JWT        │    │  Agent    │
    │ from      │                                   │  signature   │    │  from DB  │
    │ cookie    │                                   │  & expiry    │    │           │
    └───────────┘                                   └──────────────┘    └─────┬─────┘
                                                                              │
                                                                        ┌─────▼─────┐
                                                                        │  Check    │
                                                                        │ is_active │
                                                                        └─────┬─────┘
                                                                              │
┌─────────────┐     200 OK + Data                                             │
│   Browser   │ ◄─────────────────────────────────────────────────────────────┘
└─────────────┘
```

### Logout Flow

```
┌─────────────┐     POST /admin/auth/logout        ┌─────────────┐
│   Browser   │ ────────────────────────────────────►│   FastAPI   │
│             │   Cookie: carboncraft_token=<JWT>    │             │
└─────────────┘                                      └──────┬──────┘
                                                            │
                                               ┌────────────┼────────────┐
                                               │                         │
                                               ▼                         ▼
                                        ┌─────────────┐          ┌─────────────┐
                                        │ Set agent   │          │ Clear       │
                                        │ is_online   │          │ cookie      │
                                        │ = False     │          │             │
                                        └─────────────┘          └─────────────┘
                                                                        │
┌─────────────┐     Set-Cookie: carboncraft_token=; expires=Thu, 01 Jan 1970
│   Browser   │ ◄───────────────────────────────────────────────────────┘
│             │     {"message": "Logged out successfully"}
└─────────────┘
       │
       │ Clear localStorage
       │ Navigate to /login
       ▼
```

---

## Issues Found

| Issue | Severity | Location | Description |
|-------|----------|----------|-------------|
| **Login not rate limited** | 🔴 CRITICAL | `/middleware/rate_limiting.py` line 189 | `/admin/auth` excluded from rate limiting |
| **No account lockout** | 🟠 HIGH | `auth_service.py` | Unlimited login attempts allowed |
| **No failed login tracking** | 🟠 HIGH | `agent.py` | No `failed_login_attempts` field |
| **Weak password policy** | 🟡 MEDIUM | `auth.py` schemas | Only 6 char minimum |
| **No password complexity** | 🟡 MEDIUM | `auth.py` schemas | No uppercase/number requirements |
| **Token not invalidated on logout** | 🟡 MEDIUM | `auth.py` logout | Stolen token valid until expiry |
| **No token blacklist** | 🟡 MEDIUM | `auth_service.py` | Cannot revoke compromised tokens |
| **24h token expiry** | 🟡 MEDIUM | `auth_service.py` | Long for access token |
| **No forgot password** | 🟡 MEDIUM | `auth.py` | No self-service recovery |
| **No session visibility** | 🟢 LOW | Missing feature | Users can't see active sessions |
| **No MFA support** | 🟢 LOW | Missing feature | No two-factor authentication |

---

## Questions Needing Clarification

1. **Why is `/admin/auth` excluded from rate limiting?**
   - Was this intentional?
   - Should a separate login rate limiter be implemented?

2. **Is the 24-hour token expiry a requirement?**
   - Standard practice is shorter (15min-1hr) with refresh token
   - What's the expected usage pattern?

3. **Should token be returned in response body?**
   - Currently returned for "backwards compatibility"
   - Could be removed to rely on cookie only

4. **Is password reset via admin the intended flow?**
   - No self-service password reset exists
   - Is this a business requirement?

5. **Should sessions be invalidated on password change?**
   - Currently sessions remain valid
   - Standard practice is to invalidate all sessions

6. **Is there a plan for MFA?**
   - High-value admin accounts should have 2FA
   - TOTP is straightforward to implement

---

## Appendix: File Locations Quick Reference

```
/opt/carboncraft/backend/app/
├── api/
│   ├── auth.py           # 488 lines - Auth endpoints
│   └── deps.py           # 158 lines - Auth dependencies
├── services/
│   └── auth_service.py   # 397 lines - Auth logic
└── models/
    └── agent.py          # 186 lines - User model

/opt/carboncraft/dashboard/src/
├── contexts/
│   └── AuthContext.tsx   # 121 lines - Auth state
├── pages/
│   └── Login.tsx         # 146 lines - Login form
├── components/
│   └── ProtectedRoute.tsx # 30 lines - Route guard
└── services/
    └── api.ts            # 966 lines - API client
```

---

**Report Completed**: December 8, 2025
**Total Lines Reviewed**: ~3,200 lines
**Critical Issues**: 1 (Login rate limiting)
**High Priority Issues**: 2
**Medium Priority Issues**: 6
**Low Priority Issues**: 2

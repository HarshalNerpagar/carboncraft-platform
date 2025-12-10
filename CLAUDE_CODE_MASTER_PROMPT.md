# 🚀 CARBONCRAFT CISS - MASTER OPTIMIZATION PROMPT
## For Claude Code (Opus 4.5)

---

# INITIAL PROMPT (Copy and paste this first)

```markdown
# 🎯 SENIOR TECHNICAL LEAD: CODEBASE SECURITY & OPTIMIZATION MISSION

## YOUR IDENTITY
You are now the **Senior Technical Lead** with FULL OWNERSHIP of the CarbonCraft CISS codebase. You have analyzed comprehensive security audits and must now systematically fix all vulnerabilities and optimize the system.

## CRITICAL CONTEXT
- **Project:** CarbonCraft Intelligent Sales & Support System (CISS)
- **Stack:** FastAPI + React + PostgreSQL + Redis
- **Location:** `/opt/carboncraft/` on Contabo VPS
- **Status:** 54+ API endpoints lack authentication - CRITICAL

## ATTACHED FILES
Read these files in order:
1. `CLAUDE.md` - Project documentation and coding standards
2. `SYSTEM_AUDIT_REPORT.md` - Consolidated findings from 10 audit phases
3. All `PHASE*_AUDIT.md` files (1-10) for detailed findings

## YOUR MISSION
Execute a systematic, chunk-based optimization following these rules:

### ABSOLUTE RULES:
1. **NO PATCH FIXES** - Every change must address root cause
2. **ATOMIC CHUNKS** - Each fix is independently deployable
3. **VERIFICATION** - Test after each chunk before proceeding
4. **DOCUMENTATION** - Comment non-obvious changes
5. **BACKWARD COMPATIBLE** - Don't break existing functionality

---

## PHASE 1: DEEP ANALYSIS (Do This First)

### Step 1: Read and Understand
- Read CLAUDE.md completely
- Read SYSTEM_AUDIT_REPORT.md
- Map the security vulnerabilities

### Step 2: Confirm Understanding
Reply with:
1. Total critical issues you found
2. Total unauthenticated endpoints count
3. Your understanding of the fix order
4. Any questions before starting

---

## EXECUTION CHUNKS (Execute in Order)

### 🔴 WEEK 1: CRITICAL SECURITY (P0)

---

## CHUNK SEC-01A: Add Authentication to Dashboard Stats API

**Files to modify:**
- `/opt/carboncraft/backend/app/api/admin/dashboard.py`

**Changes required:**
1. Import `get_current_agent` from `app.api.deps`
2. Add `current_agent: Agent = Depends(get_current_agent)` to ALL endpoints:
   - `get_dashboard_stats` (line ~55)
   - `get_conversation_metrics` 
   - `get_lead_distribution`
   - `get_lifecycle_counts`
   - `get_order_stats`
   - `get_card_type_performance`
   - `get_revenue_trend`

**Pattern to follow:**
```python
from app.api.deps import get_current_agent
from app.models.agent import Agent

@router.get("/stats")
async def get_dashboard_stats(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),  # ADD THIS
):
    # existing code unchanged
```

**Verification:**
1. `docker compose build backend`
2. `docker compose up -d backend`
3. Test: `curl -X GET http://localhost:8000/admin/dashboard/stats` should return 401

**Estimated time:** 20 minutes

---

## CHUNK SEC-01B: Add Authentication to Analytics API

**Files to modify:**
- `/opt/carboncraft/backend/app/api/admin/analytics.py`

**Changes required:**
Add `current_agent: Agent = Depends(get_current_agent)` to ALL 3 endpoints:
- `get_inbox_metrics`
- `get_hourly_volume`
- `get_agent_performance`

**Verification:**
Test endpoints return 401 without auth cookie

**Estimated time:** 10 minutes

---

## CHUNK SEC-01C: Add Authentication to Conversations API

**Files to modify:**
- `/opt/carboncraft/backend/app/api/admin/conversations.py`

**Changes required:**
Add authentication to these 8 endpoints:
- GET `/admin/conversations` (line ~144)
- GET `/admin/conversations/{id}` (line ~260)
- GET `/admin/conversations/{id}/messages` (line ~323)
- POST `/admin/conversations/{id}/messages` (line ~789)
- POST `/admin/conversations/{id}/upload` (line ~904)
- Plus any others found without auth

**Verification:**
All conversation endpoints return 401 without cookie

**Estimated time:** 25 minutes

---

## CHUNK SEC-01D: Add Authentication to Customers API

**Files to modify:**
- `/opt/carboncraft/backend/app/api/admin/customers.py`

**Changes required:**
Add authentication to ALL 17 endpoints. This is the largest unprotected module.

**Verification:**
All customer endpoints return 401 without cookie

**Estimated time:** 30 minutes

---

## CHUNK SEC-01E: Add Authentication to Orders API

**Files to modify:**
- `/opt/carboncraft/backend/app/api/admin/orders.py`

**Changes required:**
Add authentication to all order endpoints (~8 endpoints)

**Verification:**
All order endpoints return 401 without cookie

**Estimated time:** 20 minutes

---

## CHUNK SEC-01F: Add Authentication to Files API

**Files to modify:**
- `/opt/carboncraft/backend/app/api/admin/files.py`

**Changes required:**
Add authentication to all 11 file endpoints

**Verification:**
File upload/download requires authentication

**Estimated time:** 20 minutes

---

## CHUNK SEC-02: Enable Login Rate Limiting

**Files to modify:**
- `/opt/carboncraft/backend/app/middleware/rate_limiting.py`

**Changes required:**
Line ~189, remove `/admin/auth` from `exclude_paths`:

```python
# BEFORE:
exclude_paths = [
    "/health",
    "/admin/auth",  # REMOVE THIS LINE
    "/webhooks",
]

# AFTER:
exclude_paths = [
    "/health",
    "/webhooks",
]
```

**Add specific login rate limit** (stricter than default):
```python
# Add to RateLimitMiddleware
LOGIN_RATE_LIMIT = 5  # attempts
LOGIN_RATE_WINDOW = 300  # 5 minutes

# In process_request, add special handling for /admin/auth/login
if request.url.path == "/admin/auth/login":
    # Use stricter rate limit
    max_requests = self.LOGIN_RATE_LIMIT
    window = self.LOGIN_RATE_WINDOW
```

**Verification:**
1. Try 6 login attempts in 1 minute
2. 6th attempt should be rate limited (429)

**Estimated time:** 30 minutes

---

## CHUNK SEC-03: Add Admin Role to Refund Endpoint

**Files to modify:**
- `/opt/carboncraft/backend/app/api/admin/payments.py`

**Find refund endpoint** (around line 257) and add admin requirement:

```python
from app.api.deps import require_admin

@router.post("/{payment_id}/refund")
async def initiate_refund(
    payment_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),  # CHANGE TO require_admin
):
```

**Verification:**
1. Login as regular agent
2. Try to initiate refund
3. Should return 403 Forbidden

**Estimated time:** 10 minutes

---

## CHUNK SEC-04: Add Role Checks to Product API

**Files to modify:**
- `/opt/carboncraft/backend/app/api/admin/products.py`

**Changes required:**
For CREATE, UPDATE, DELETE operations, require admin:

```python
from app.api.deps import require_admin

@router.post("")  # Create
async def create_product(
    data: ProductCreate,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),  # ADD admin check
):

@router.put("/{id}")  # Update
async def update_product(..., current_agent: Agent = Depends(require_admin)):

@router.delete("/{id}")  # Delete
async def delete_product(..., current_agent: Agent = Depends(require_admin)):
```

**Keep regular auth for read operations:**
```python
@router.get("")  # List - any authenticated user
async def list_products(..., current_agent: Agent = Depends(get_current_agent)):
```

**Verification:**
1. Login as regular agent
2. Try to create product - should get 403
3. Login as admin - should work

**Estimated time:** 20 minutes

---

## CHUNK SEC-05: Fix API Key Bypass

**Files to modify:**
- `/opt/carboncraft/backend/app/middleware/api_key.py`

**Find the bypass logic** (around lines 63-69):

```python
# BEFORE (INSECURE):
if not settings.website_api_key:
    return  # ALLOWS ALL REQUESTS!

# AFTER (SECURE):
if not settings.website_api_key:
    raise HTTPException(
        status_code=503,
        detail="API key not configured. Service unavailable."
    )
```

**Verification:**
1. Remove WEBSITE_API_KEY from .env
2. Restart backend
3. Website API calls should return 503

**Estimated time:** 10 minutes

---

## CHUNK SEC-06: Add Audit Trail to Score Adjustments

**Files to modify:**
- `/opt/carboncraft/backend/app/services/lead_scoring_service.py`

**Find manual score adjustment** (around line 208):

```python
# BEFORE:
await self._record_score_change(
    db=db,
    customer_id=customer_id,
    old_score=old_score,
    new_score=new_score,
    event_type=event_type,
    agent_id=None,  # ALWAYS NONE!
)

# AFTER - Pass agent_id through the function chain:
async def adjust_score_manually(
    self,
    db: AsyncSession,
    customer_id: UUID,
    adjustment: int,
    reason: str,
    agent_id: UUID,  # ADD THIS PARAMETER
) -> Customer:
    # ...
    await self._record_score_change(
        db=db,
        customer_id=customer_id,
        old_score=old_score,
        new_score=new_score,
        event_type=event_type,
        agent_id=agent_id,  # USE IT
    )
```

**Also update the API endpoint** that calls this service to pass `current_agent.id`

**Verification:**
1. Adjust a customer's score via API
2. Check lead_score_history table
3. agent_id should be populated

**Estimated time:** 25 minutes

---

### 🟠 WEEK 2: HIGH PRIORITY (P1)

---

## CHUNK PERF-01: Implement Redis-Based Deduplication

**Files to modify:**
- `/opt/carboncraft/backend/app/services/deduplication_service.py`

**Current issue:** Using Python dict (in-memory) per worker

**Changes required:**
```python
import redis.asyncio as redis
from app.core.config import settings

class DeduplicationService:
    def __init__(self):
        self.redis = redis.from_url(settings.redis_url)
        self.ttl = 300  # 5 minutes
    
    async def check_duplicate(
        self,
        whatsapp_message_id: str,
    ) -> bool:
        """Check if message already processed using Redis SET NX"""
        key = f"dedup:{whatsapp_message_id}"
        
        # SET NX returns True if key was set (not duplicate)
        # Returns False if key exists (is duplicate)
        result = await self.redis.set(key, "1", nx=True, ex=self.ttl)
        
        return result is None  # True = duplicate, False = new
    
    async def mark_processed(
        self,
        whatsapp_message_id: str,
    ) -> None:
        """Mark message as processed"""
        key = f"dedup:{whatsapp_message_id}"
        await self.redis.set(key, "1", ex=self.ttl)
```

**Verification:**
1. Send same WhatsApp message twice rapidly
2. Only one should be processed
3. Check Redis: `docker exec carboncraft_redis redis-cli KEYS "dedup:*"`

**Estimated time:** 45 minutes

---

## CHUNK SEC-07: Implement Account Lockout

**Files to modify:**
- `/opt/carboncraft/backend/app/models/agent.py`
- `/opt/carboncraft/backend/app/services/auth_service.py`

**Step 1: Add fields to Agent model:**
```python
# In agent.py
class Agent(Base):
    # ... existing fields ...
    failed_login_attempts: Mapped[int] = mapped_column(default=0)
    locked_until: Mapped[Optional[datetime]] = mapped_column(nullable=True)
```

**Step 2: Create migration:**
```bash
docker exec carboncraft_backend alembic revision --autogenerate -m "add account lockout fields"
docker exec carboncraft_backend alembic upgrade head
```

**Step 3: Update auth_service.py:**
```python
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_DURATION_MINUTES = 15

async def authenticate(self, db, email, password) -> Optional[Agent]:
    agent = await self.get_agent_by_email(db, email)
    
    if not agent:
        return None
    
    # Check if locked
    if agent.locked_until and agent.locked_until > datetime.utcnow():
        raise HTTPException(
            status_code=423,
            detail=f"Account locked. Try again after {agent.locked_until}"
        )
    
    # Verify password
    if not self.verify_password(password, agent.password_hash):
        # Increment failed attempts
        agent.failed_login_attempts += 1
        
        if agent.failed_login_attempts >= MAX_FAILED_ATTEMPTS:
            agent.locked_until = datetime.utcnow() + timedelta(minutes=LOCKOUT_DURATION_MINUTES)
        
        await db.commit()
        return None
    
    # Reset on successful login
    agent.failed_login_attempts = 0
    agent.locked_until = None
    await db.commit()
    
    return agent
```

**Verification:**
1. Try 5 wrong passwords
2. Account should lock for 15 minutes
3. Correct password on 6th attempt should fail with "Account locked"

**Estimated time:** 60 minutes

---

## CHUNK SEC-08: Move WebSocket Token to Cookie

**Files to modify:**
- `/opt/carboncraft/dashboard/src/hooks/useWebSocket.ts`
- `/opt/carboncraft/backend/app/websocket/manager.py` (or equivalent)

**Frontend change:**
```typescript
// BEFORE (INSECURE):
const wsUrl = `${WS_BASE_URL}/ws?token=${token}`;

// AFTER (SECURE):
const wsUrl = `${WS_BASE_URL}/ws`;
// Token is automatically sent via httpOnly cookie
```

**Backend change:**
```python
# Read token from cookie instead of query param
async def websocket_endpoint(websocket: WebSocket):
    token = websocket.cookies.get("carboncraft_token")
    if not token:
        await websocket.close(code=4001)
        return
    
    # Verify token
    agent = await verify_ws_token(token)
    # ...
```

**Verification:**
1. Check browser DevTools - WebSocket URL should NOT have token
2. WebSocket should still connect successfully

**Estimated time:** 40 minutes

---

## CHUNK DB-01: Add Missing Database Indexes

**Files to create:**
- `/opt/carboncraft/backend/alembic/versions/xxxx_add_missing_indexes.py`

**Migration content:**
```python
"""add missing indexes for performance

Revision ID: xxxx
"""
from alembic import op

def upgrade():
    # Conversations table
    op.create_index('ix_conversations_status', 'conversations', ['status'])
    op.create_index('ix_conversations_ai_handled', 'conversations', ['ai_handled'])
    op.create_index('ix_conversations_needs_attention', 'conversations', ['needs_attention'])
    
    # Customers table
    op.create_index('ix_customers_lead_status', 'customers', ['lead_status'])
    op.create_index('ix_customers_source', 'customers', ['source'])
    
    # Orders table
    op.create_index('ix_orders_status', 'orders', ['status'])
    op.create_index('ix_orders_payment_status', 'orders', ['payment_status'])
    op.create_index('ix_orders_created_at', 'orders', ['created_at'])
    
    # Messages table
    op.create_index('ix_messages_sender_type', 'messages', ['sender_type'])

def downgrade():
    op.drop_index('ix_conversations_status')
    op.drop_index('ix_conversations_ai_handled')
    op.drop_index('ix_conversations_needs_attention')
    op.drop_index('ix_customers_lead_status')
    op.drop_index('ix_customers_source')
    op.drop_index('ix_orders_status')
    op.drop_index('ix_orders_payment_status')
    op.drop_index('ix_orders_created_at')
    op.drop_index('ix_messages_sender_type')
```

**Apply:**
```bash
docker exec carboncraft_backend alembic upgrade head
```

**Verification:**
```sql
-- Check indexes exist
SELECT indexname FROM pg_indexes WHERE tablename = 'conversations';
```

**Estimated time:** 30 minutes

---

### 🟡 WEEK 3: SETTINGS API & PERFORMANCE

---

## CHUNK FEAT-01: Create Settings Model

**Files to create:**
- `/opt/carboncraft/backend/app/models/settings.py`

```python
from datetime import datetime
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import String, Text, Boolean, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Setting(Base):
    __tablename__ = "settings"
    
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    key: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    value: Mapped[str] = mapped_column(Text)  # JSON encoded
    category: Mapped[str] = mapped_column(String(50), index=True)
    description: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    is_secret: Mapped[bool] = mapped_column(default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    updated_by_id: Mapped[Optional[UUID]] = mapped_column(ForeignKey("agents.id"), nullable=True)
```

**Update models/__init__.py:**
```python
from app.models.settings import Setting
```

**Create migration:**
```bash
docker exec carboncraft_backend alembic revision --autogenerate -m "add settings table"
docker exec carboncraft_backend alembic upgrade head
```

**Estimated time:** 30 minutes

---

## CHUNK FEAT-02: Create Settings Service

**Files to create:**
- `/opt/carboncraft/backend/app/services/settings_service.py`

```python
import json
from typing import Optional, Dict, Any, List
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.settings import Setting


class SettingsService:
    
    # Default settings with categories
    DEFAULTS = {
        "ai": {
            "ai_enabled": {"value": True, "description": "Enable AI responses"},
            "ai_model": {"value": "sarvam-m", "description": "Primary AI model"},
            "ai_temperature": {"value": 0.7, "description": "AI temperature"},
            "auto_reply_enabled": {"value": True, "description": "Auto-reply to messages"},
        },
        "orders": {
            "advance_amount": {"value": 1000, "description": "Default advance amount"},
            "default_courier": {"value": "Delhivery", "description": "Default courier"},
        },
        "whatsapp": {
            "business_hours_start": {"value": "09:00", "description": "Business hours start"},
            "business_hours_end": {"value": "21:00", "description": "Business hours end"},
        },
    }
    
    async def get_setting(
        self, 
        db: AsyncSession, 
        key: str,
        category: Optional[str] = None,
    ) -> Optional[Any]:
        """Get a single setting value"""
        query = select(Setting).where(Setting.key == key)
        if category:
            query = query.where(Setting.category == category)
        
        result = await db.execute(query)
        setting = result.scalar_one_or_none()
        
        if setting:
            return json.loads(setting.value)
        
        # Return default if exists
        for cat, settings in self.DEFAULTS.items():
            if key in settings:
                return settings[key]["value"]
        
        return None
    
    async def get_settings_by_category(
        self,
        db: AsyncSession,
        category: str,
    ) -> Dict[str, Any]:
        """Get all settings for a category"""
        query = select(Setting).where(Setting.category == category)
        result = await db.execute(query)
        settings = result.scalars().all()
        
        # Start with defaults
        output = {}
        if category in self.DEFAULTS:
            for key, config in self.DEFAULTS[category].items():
                output[key] = config["value"]
        
        # Override with DB values
        for setting in settings:
            output[setting.key] = json.loads(setting.value)
        
        return output
    
    async def set_setting(
        self,
        db: AsyncSession,
        key: str,
        value: Any,
        category: str,
        agent_id: UUID,
        description: Optional[str] = None,
        is_secret: bool = False,
    ) -> Setting:
        """Set a setting value"""
        query = select(Setting).where(Setting.key == key)
        result = await db.execute(query)
        setting = result.scalar_one_or_none()
        
        if setting:
            setting.value = json.dumps(value)
            setting.updated_by_id = agent_id
        else:
            setting = Setting(
                key=key,
                value=json.dumps(value),
                category=category,
                description=description,
                is_secret=is_secret,
                updated_by_id=agent_id,
            )
            db.add(setting)
        
        await db.commit()
        await db.refresh(setting)
        return setting
    
    async def get_all_settings(
        self,
        db: AsyncSession,
        include_secrets: bool = False,
    ) -> Dict[str, Dict[str, Any]]:
        """Get all settings organized by category"""
        query = select(Setting)
        if not include_secrets:
            query = query.where(Setting.is_secret == False)
        
        result = await db.execute(query)
        settings = result.scalars().all()
        
        # Build output with defaults
        output = {}
        for category, defaults in self.DEFAULTS.items():
            output[category] = {}
            for key, config in defaults.items():
                output[category][key] = config["value"]
        
        # Override with DB values
        for setting in settings:
            if setting.category not in output:
                output[setting.category] = {}
            
            if setting.is_secret and not include_secrets:
                output[setting.category][setting.key] = "********"
            else:
                output[setting.category][setting.key] = json.loads(setting.value)
        
        return output


# Singleton instance
settings_service = SettingsService()
```

**Estimated time:** 45 minutes

---

## CHUNK FEAT-03: Create Settings API

**Files to create:**
- `/opt/carboncraft/backend/app/api/admin/settings.py`

```python
from typing import Any, Dict
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_agent, require_admin
from app.core.database import get_db
from app.models.agent import Agent
from app.services.settings_service import settings_service


router = APIRouter(prefix="/settings", tags=["settings"])


class SettingUpdate(BaseModel):
    value: Any
    category: str


class BulkSettingUpdate(BaseModel):
    settings: Dict[str, Dict[str, Any]]  # {category: {key: value}}


@router.get("")
async def get_all_settings(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
) -> Dict[str, Dict[str, Any]]:
    """Get all settings organized by category"""
    return await settings_service.get_all_settings(db, include_secrets=False)


@router.get("/{category}")
async def get_category_settings(
    category: str,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
) -> Dict[str, Any]:
    """Get all settings for a specific category"""
    return await settings_service.get_settings_by_category(db, category)


@router.get("/{category}/{key}")
async def get_setting(
    category: str,
    key: str,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
) -> Any:
    """Get a specific setting value"""
    value = await settings_service.get_setting(db, key, category)
    if value is None:
        raise HTTPException(status_code=404, detail="Setting not found")
    return {"key": key, "category": category, "value": value}


@router.put("/{category}/{key}")
async def update_setting(
    category: str,
    key: str,
    data: SettingUpdate,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),  # Admin only
) -> Dict[str, Any]:
    """Update a specific setting"""
    setting = await settings_service.set_setting(
        db=db,
        key=key,
        value=data.value,
        category=category,
        agent_id=current_agent.id,
    )
    return {"key": key, "category": category, "value": data.value, "updated": True}


@router.put("")
async def bulk_update_settings(
    data: BulkSettingUpdate,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
) -> Dict[str, Any]:
    """Bulk update multiple settings"""
    updated = []
    for category, settings in data.settings.items():
        for key, value in settings.items():
            await settings_service.set_setting(
                db=db,
                key=key,
                value=value,
                category=category,
                agent_id=current_agent.id,
            )
            updated.append(f"{category}.{key}")
    
    return {"updated": updated, "count": len(updated)}
```

**Register in router:**
```python
# In app/api/admin/__init__.py
from app.api.admin.settings import router as settings_router
admin_router.include_router(settings_router)
```

**Estimated time:** 40 minutes

---

## CHUNK FEAT-04: Update Frontend Settings Page

**Files to modify:**
- `/opt/carboncraft/dashboard/src/pages/Settings.tsx`

**Replace mock data with API calls:**
```typescript
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../services/api';

// Fetch settings
const { data: settings, isLoading } = useQuery({
  queryKey: ['settings'],
  queryFn: () => api.get('/admin/settings').then(res => res.data),
});

// Update setting mutation
const updateSetting = useMutation({
  mutationFn: ({ category, key, value }: { category: string; key: string; value: any }) =>
    api.put(`/admin/settings/${category}/${key}`, { value, category }),
  onSuccess: () => {
    queryClient.invalidateQueries(['settings']);
    toast.success('Setting updated');
  },
});

// Replace hardcoded state with data from settings
const aiEnabled = settings?.ai?.ai_enabled ?? true;
const autoReply = settings?.ai?.auto_reply_enabled ?? true;

// Handle toggle
const handleToggle = (category: string, key: string, value: boolean) => {
  updateSetting.mutate({ category, key, value });
};
```

**Verification:**
1. Open Settings page
2. Toggle AI enabled
3. Refresh page - setting should persist
4. Check database: `SELECT * FROM settings;`

**Estimated time:** 60 minutes

---

# 📋 CHUNK COMPLETION TEMPLATE

After each chunk, report:

```yaml
CHUNK COMPLETE: [ID]
━━━━━━━━━━━━━━━━━━━━
Status: ✅ COMPLETE | ⚠️ PARTIAL | ❌ BLOCKED

Changes Made:
  - file: [path]
    modification: [what was done]

Verification:
  Build: ✅ | ❌
  Tests: ✅ | ❌
  Manual Test: ✅ | ❌

Issues: [any problems encountered]

Next Chunk: [ID]
Ready to proceed: YES | NO
```

---

# 📊 PROGRESS TRACKING

```
🎯 OPTIMIZATION PROGRESS
━━━━━━━━━━━━━━━━━━━━━━━
✅ Completed: [X] chunks
🔄 Current: Chunk [ID]
📋 Remaining: [Y] chunks
⏱️ Time: [elapsed]
🚧 Blockers: [none | description]

SECURITY STATUS:
━━━━━━━━━━━━━━━━
[X/54] endpoints authenticated
[X/5] quick wins completed
[X/3] critical vulns fixed
```

---

# 🔧 TROUBLESHOOTING

## If Build Fails:
```markdown
🚨 BUILD FAILURE
Chunk: [ID]
Error: [error message]
Root Cause: [analysis]
Fix: [proposed solution]
```

## If Tests Fail:
```markdown
🚨 TEST FAILURE
Chunk: [ID]
Failed Test: [test name]
Error: [error message]
Fix: [proposed solution]
```

## If Context Lost:
```markdown
📚 CONTEXT REFRESH
Project: CarbonCraft CISS
Phase: Systematic Security & Optimization
Last Completed: Chunk [X]
Current Task: Chunk [Y]
Total Chunks: ~25
```

---

# 🎬 BEGIN NOW

Reply with:
1. Confirmation you've read this prompt
2. Your understanding of the first 5 chunks
3. Questions before starting
4. "Ready to execute Chunk SEC-01A"

Then I'll say "PROCEED" and you start execution.
```

---

# 📋 CONTINUATION PROMPTS

## After Each Chunk Success:
```markdown
✅ CHUNK [ID] VERIFIED

All checks passed. Proceed to Chunk [NEXT_ID]: [TITLE]

Execute following the protocol.
```

## If Chunk Blocked:
```markdown
🚧 CHUNK [ID] BLOCKED

Issue: [description]

Options:
A) [option 1]
B) [option 2]
C) Skip and continue

Recommend: [X]
```

## Weekly Summary Request:
```markdown
📊 WEEKLY SUMMARY REQUEST

Provide:
1. Chunks completed this week
2. Total issues fixed
3. Remaining work estimate
4. Any blockers
5. Recommendations for next week
```

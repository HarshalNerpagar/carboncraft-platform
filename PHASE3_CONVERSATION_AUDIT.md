# CarbonCraft CISS - Phase 3: Conversation & Inbox System Audit

**Audit Date:** December 8, 2025
**Auditor:** Claude (AI Security Auditor)
**Scope:** Conversation models, message handling, deduplication, locking, inbox UI, real-time communication
**Classification:** COMPREHENSIVE SECURITY & ARCHITECTURE AUDIT

---

## Executive Summary

The Conversation & Inbox System is the core functionality of CarbonCraft's WhatsApp automation platform. This audit reveals a **well-architected system** with proper concurrency controls and real-time capabilities, but identifies several **security vulnerabilities** and **performance concerns** that require attention.

### Overall Assessment: 76/100

| Category | Score | Status |
|----------|-------|--------|
| Data Model Design | 88/100 | Good |
| API Security | 65/100 | Needs Work |
| Concurrency Control | 92/100 | Excellent |
| Deduplication | 70/100 | Fair |
| Frontend Architecture | 80/100 | Good |
| Real-time (WebSocket) | 75/100 | Good |
| Performance | 68/100 | Needs Work |

---

## SECTION 1: Conversation Model Audit

### File: `/backend/app/models/conversation.py` (245 lines)

#### Schema Analysis

```python
class ConversationStatus(str, enum.Enum):
    UNREAD = "unread"           # New message, not seen by agent
    WAITING = "waiting"          # Needs agent attention (AI off or escalated)
    AI_HANDLING = "ai_handling"  # AI is handling this chat
    ACTIVE = "active"            # Agent actively handling (legacy/compat)
    CLOSED = "closed"            # Conversation resolved
    ESCALATED = "escalated"      # AI escalated, needs human
```

**Strengths:**
- Clean status enum with clear docstrings
- Proper foreign key relationships with CASCADE delete
- Comprehensive tracking fields for performance monitoring
- Rolling summary relationship for context management
- Conversation lock relationship for concurrency control

**Fields Analysis:**

| Field | Type | Index | Purpose |
|-------|------|-------|---------|
| `id` | UUID | PK | Primary identifier |
| `customer_id` | UUID | Yes | FK to customers |
| `status` | Enum | No | Conversation state |
| `channel` | Enum | No | WhatsApp/Instagram |
| `assigned_to_id` | UUID | Yes | FK to agents |
| `ai_handled` | Boolean | No | AI auto-reply flag |
| `needs_attention` | Boolean | No | Priority flag |
| `ai_confidence_low` | Boolean | No | AI uncertainty flag |
| `tags` | ARRAY(String) | No | Classification tags |
| `last_customer_message_at` | DateTime | No | Customer activity |
| `last_agent_reply_at` | DateTime | No | Agent activity |
| `last_ai_reply_at` | DateTime | No | AI activity |

**Issues Identified:**

1. **MISSING INDEX on status** (Line 84-88)
   - Status is frequently filtered but NOT indexed
   - Impact: Slow queries on status filters
   ```python
   status: Mapped[ConversationStatus] = mapped_column(
       Enum(ConversationStatus, ...),
       default=ConversationStatus.ACTIVE,
       nullable=False,
       # MISSING: index=True
   )
   ```

2. **MISSING INDEX on ai_handled** (Line 114-118)
   - Frequently filtered for AI handling view
   - No index defined

3. **MISSING INDEX on needs_attention** (Line 141-146)
   - Critical for priority queue filtering
   - No index defined

4. **Eager loading performance** (Lines 200-241)
   ```python
   messages: Mapped[List["Message"]] = relationship(
       "Message",
       lazy="selectin",  # Can cause N+1 in large conversations
       order_by="Message.created_at",
   )
   ```

---

## SECTION 2: Message Model Audit

### File: `/backend/app/models/message.py` (124 lines)

#### Schema Analysis

```python
class SenderType(str, enum.Enum):
    CUSTOMER = "customer"
    AI = "ai"
    AGENT = "agent"

class MessageType(str, enum.Enum):
    TEXT = "text"
    IMAGE = "image"
    AUDIO = "audio"
    VIDEO = "video"
    DOCUMENT = "document"
    STICKER = "sticker"
    LOCATION = "location"
```

**Strengths:**
- Clean separation of sender types
- Comprehensive message type support
- WhatsApp message ID tracking for deduplication
- Delivery status timestamps (delivered_at, read_at)

**Fields Analysis:**

| Field | Type | Index | Purpose |
|-------|------|-------|---------|
| `id` | UUID | PK | Primary identifier |
| `conversation_id` | UUID | Yes | FK to conversations |
| `sender_type` | Enum | No | Who sent message |
| `content` | Text | No | Message content |
| `message_type` | Enum | No | Content type |
| `whatsapp_message_id` | String(100) | Yes | WhatsApp dedup key |
| `media_url` | Text | No | Media reference |
| `created_at` | DateTime | Yes | Message timestamp |

**Issues Identified:**

1. **NO CONTENT LENGTH VALIDATION** (Line 72-75)
   ```python
   content: Mapped[str] = mapped_column(
       Text,
       nullable=False,  # Can store unlimited content
   )
   ```
   - No max length constraint at database level
   - Schema validates 4096 chars but DB allows unlimited

2. **MISSING INDEX on sender_type** (Line 68-71)
   - Frequently used to filter customer vs agent messages
   - No index defined

3. **POTENTIAL XSS in content** (Line 72-75)
   - Content stored as-is without sanitization
   - Frontend must handle escaping

---

## SECTION 3: Conversation Lock Model & Service Audit

### File: `/backend/app/models/conversation_lock.py` (152 lines)
### File: `/backend/app/services/conversation_lock_service.py` (410 lines)

#### Lock Model Analysis

```python
class LockType(str, enum.Enum):
    TYPING = "typing"        # 30s timeout
    RESPONDING = "responding"  # 120s timeout
    EDITING = "editing"      # 60s timeout

LOCK_TIMEOUTS = {
    LockType.TYPING: 30,
    LockType.RESPONDING: 120,
    LockType.EDITING: 60,
}
```

**Strengths:**
- **Excellent concurrency control** - prevents duplicate responses
- Unique constraint on conversation_id (one lock per conversation)
- Automatic expiration with configurable timeouts
- Lock type hierarchy (typing -> responding -> editing)
- PostgreSQL-native locking semantics

**Service Methods:**

| Method | Purpose | Thread-Safe |
|--------|---------|-------------|
| `acquire_lock()` | Get lock on conversation | Yes |
| `release_lock()` | Release held lock | Yes |
| `extend_lock()` | Heartbeat to keep lock | Yes |
| `cleanup_expired_locks()` | Background cleanup | Yes |
| `can_agent_send_message()` | Pre-send check | Yes |

**Security Analysis:**

1. **PROPER OWNERSHIP VERIFICATION** (Lines 180-184)
   ```python
   if existing_lock.locked_by_id != agent_id and not existing_lock.is_expired:
       raise LockOwnershipError(
           f"Cannot release lock owned by another agent"
       )
   ```

2. **SAFE EXPIRATION HANDLING** (Lines 107-125)
   ```python
   if existing_lock.is_expired or force:
       # Take over expired lock safely
       old_holder = existing_lock.locked_by_id
       existing_lock.locked_by_id = agent_id
   ```

**Issues Identified:**

1. **NO RATE LIMITING on lock acquisition** (Line 60-153)
   - An attacker could spam lock requests
   - Potential DoS on conversation access

2. **FORCE PARAMETER VULNERABILITY** (Line 66)
   ```python
   force: bool = False,  # Allows admin override
   ```
   - `force=True` can steal locks without proper authorization check
   - No audit logging for forced acquisitions

---

## SECTION 4: Deduplication Service Audit

### File: `/backend/app/services/deduplication_service.py` (257 lines)

#### Architecture Analysis

```
Deduplication Layers:
1. In-memory cache (whatsapp_message_id) - Fast rejection
2. In-memory cache (content hash) - Near-duplicate detection
3. Database check (whatsapp_message_id) - Persistent dedup
4. Database check (content + timestamp) - Sliding window
```

**Configuration:**

| Parameter | Value | Purpose |
|-----------|-------|---------|
| `NEAR_DUPLICATE_WINDOW_SECONDS` | 30 | Time window for content matching |
| `CONTENT_SIMILARITY_THRESHOLD` | 0.95 | Unused (no fuzzy matching) |
| `_cache_max_age` | 5 minutes | In-memory cache TTL |

**Strengths:**
- Multi-layer deduplication strategy
- Content hash for retry protection
- Sliding window for near-duplicates

**Critical Issues:**

1. **IN-MEMORY CACHE - NOT DISTRIBUTED** (Lines 66-71)
   ```python
   def __init__(self):
       # In production, this should be Redis
       self._recent_message_ids: dict[str, datetime] = {}
       self._recent_content_hashes: dict[str, tuple[UUID, datetime]] = {}
   ```
   - **CRITICAL**: Multiple backend instances won't share cache
   - Duplicates can occur across load-balanced instances
   - Comment acknowledges Redis should be used but isn't

2. **MEMORY LEAK POTENTIAL** (Lines 89-108)
   ```python
   def _cleanup_cache(self) -> None:
       # Called on each check_duplicate() - O(n) operation
       expired_ids = [
           mid for mid, timestamp in self._recent_message_ids.items()
           if timestamp < cutoff
       ]
   ```
   - Full iteration on every request
   - No max size limit on cache

3. **SINGLETON PATTERN** (Line 256)
   ```python
   deduplication_service = MessageDeduplicationService()
   ```
   - Works in single-process but not multi-worker

4. **NO HASH COLLISION HANDLING** (Lines 73-88)
   ```python
   def _compute_content_hash(...) -> str:
       return hashlib.sha256(hash_input.encode()).hexdigest()[:32]
   ```
   - Truncated to 32 chars (128 bits)
   - Collision probability increases with volume

---

## SECTION 5: Conversation API Audit

### File: `/backend/app/api/admin/conversations.py` (2145 lines)

#### Endpoint Inventory

| Endpoint | Method | Auth | Rate Limited |
|----------|--------|------|--------------|
| `GET /` | GET | **NONE** | No |
| `POST /filter` | POST | Yes | No |
| `GET /filter/counts` | GET | Yes | No |
| `GET /{id}` | GET | **NONE** | No |
| `GET /{id}/messages` | GET | **NONE** | No |
| `POST /{id}/messages` | POST | **NONE** | No |
| `POST /{id}/upload` | POST | **NONE** | No |
| `PATCH /{id}` | PATCH | **NONE** | No |
| `GET /{id}/media-urls` | GET | Yes | No |
| `GET /media/{id}` | GET | Yes | No |
| `POST /{id}/assign` | POST | Yes | No |
| `POST /{id}/unassign` | POST | Yes | No |
| `POST /{id}/transfer` | POST | Yes | No |
| `GET /tags/options` | GET | **NONE** | No |
| `PUT /{id}/tags` | PUT | Yes | No |
| `POST /{id}/tags/add` | POST | Yes | No |
| `DELETE /{id}/tags/{tag}` | DELETE | Yes | No |
| `GET /agent/my-conversations` | GET | Yes | No |
| `GET /agent/unassigned` | GET | Yes | No |
| `POST /{id}/ai-suggest` | POST | Yes | No |

### Critical Security Findings

#### FINDING 1: UNAUTHENTICATED ENDPOINTS (CRITICAL)

**8 endpoints have NO authentication:**

```python
# Line 144-257 - NO AUTH
@router.get("", response_model=PaginatedResponse)
async def get_conversations(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
):  # MISSING: current_agent: Agent = Depends(require_agent_or_admin)
```

**Vulnerable endpoints:**
1. `GET /` - List all conversations
2. `GET /{id}` - Get any conversation
3. `GET /{id}/messages` - Read any messages
4. `POST /{id}/messages` - Send messages without auth
5. `POST /{id}/upload` - Upload files without auth
6. `PATCH /{id}` - Modify any conversation
7. `GET /tags/options` - Minor (public OK)

**Impact:** Complete conversation data exposure, unauthorized message sending

#### FINDING 2: INSECURE PHONE NUMBER HANDLING (Lines 830-832)

```python
phone = conv.customer.phone
if not phone.startswith("91"):
    phone = f"91{phone}"
```
- Hardcoded country code assumption
- No phone number validation
- Could send messages to wrong numbers

#### FINDING 3: FILE UPLOAD PATH TRAVERSAL RISK (Lines 1063-1069)

```python
file_ext = os.path.splitext(filename)[1] or ".bin"
unique_filename = f"{uuid4().hex}{file_ext}"
local_file_path = UPLOADS_DIR / unique_filename
```
- Extension extracted from user input
- Mitigated by UUID filename, but extension not validated

#### FINDING 4: SQL INJECTION PROTECTION - OK

All queries use SQLAlchemy ORM properly:
```python
query = query.where(Customer.name.ilike(search_term))  # Safe
```

#### FINDING 5: MISSING PAGINATION LIMITS (Lines 727-728)

```python
page_size: int = Query(default=500, ge=1, le=1000),  # 1000 messages!
```
- Messages endpoint allows 1000 messages per page
- Memory/performance risk

---

## SECTION 6: Conversation Lock API Audit

### File: `/backend/app/api/admin/conversation_locks.py` (352 lines)

**All endpoints properly authenticated:**

| Endpoint | Method | Auth |
|----------|--------|------|
| `POST /{id}/acquire` | POST | Yes |
| `DELETE /{id}/release` | DELETE | Yes |
| `POST /{id}/extend` | POST | Yes |
| `GET /{id}/status` | GET | Yes |
| `GET /bulk-status` | GET | Yes |
| `GET /my-locks` | GET | Yes |
| `DELETE /my-locks/release-all` | DELETE | Yes |

**Strengths:**
- Proper 409 Conflict response for lock contention
- Bulk status endpoint for UI efficiency
- "Release all" for cleanup on logout

**Issues:**

1. **BULK STATUS LIMIT** (Lines 286-289)
   ```python
   if len(ids) > 50:
       raise HTTPException(
           status_code=status.HTTP_400_BAD_REQUEST,
           detail="Maximum 50 conversation IDs per request"
       )
   ```
   - Good limit, but sequential DB queries (N queries)
   - Should use batch query

---

## SECTION 7: Frontend Inbox Audit

### File: `/dashboard/src/pages/Inbox.tsx` (1400 lines)

#### Component Architecture

```
Inbox.tsx
├── Filter Sidebar (w-56)
│   ├── Inbox Section (status filters)
│   ├── Assignment Section (my/unassigned)
│   ├── AI Agents Section
│   ├── Tag Filters Section
│   └── Team Inbox Section
├── Conversation List (w-80)
│   ├── Search Header
│   └── ConversationItem (mapped)
├── Chat Panel (flex-1)
│   ├── Chat Header
│   ├── Message List
│   └── Message Input
└── Customer Details Panel (w-72)
    ├── Customer Info
    ├── Tags Management
    ├── Quick Actions
    └── AI Settings Toggle
```

#### State Management Analysis

```typescript
// Local state (not centralized)
const [selectedConversationId, setSelectedConversationId] = useState<string | null>(null);
const [messageInput, setMessageInput] = useState('');
const [searchQuery, setSearchQuery] = useState('');
const [selectedFilter, setSelectedFilter] = useState('all');
const [assignmentFilter, setAssignmentFilter] = useState<'all' | 'my' | 'unassigned'>('all');
const [selectedTag, setSelectedTag] = useState<string | null>(null);
```

**Issues Identified:**

1. **NO CONVERSATION LOCK INTEGRATION** (Line 238-250)
   ```typescript
   const handleSendMessage = async () => {
     if (!messageInput.trim() || !selectedConversationId) return;
     // MISSING: Lock acquisition before send
     try {
       await sendMessageMutation.mutateAsync({...});
   ```
   - Messages can be sent without acquiring lock
   - Race condition with other agents possible

2. **CLIENT-SIDE FILTERING** (Lines 421-451)
   ```typescript
   const filteredConversations = conversations.filter((conv: any) => {
     // All filtering done client-side
   ```
   - Full list fetched, then filtered in browser
   - Inefficient for large conversation counts

3. **HARDCODED PRICE LIST** (Lines 353-378)
   ```typescript
   const priceListMessage = `🏆 *CarbonCraft Metal Card Price List*
   💳 *Standard Cards*
   • Matte Black Metal Card: ₹2,999
   ```
   - Product info hardcoded in component
   - Should come from backend/config

4. **XSS SAFE - React auto-escapes:**
   ```typescript
   <p className="text-sm leading-relaxed">{msg.content}</p>
   ```

---

## SECTION 8: InboxContext & State Management

### File: `/dashboard/src/pages/Inbox/contexts/InboxContext.tsx` (318 lines)

**Strengths:**
- Proper React Context pattern
- Memoized values to prevent re-renders
- Centralized filter state management
- TypeScript interfaces well-defined

**Issues:**

1. **DUPLICATE STATE MANAGEMENT**
   - Both `Inbox.tsx` and `InboxContext.tsx` exist
   - `Inbox.tsx` doesn't use the context
   - Inconsistent patterns

2. **NO ERROR BOUNDARY**
   - WebSocket errors could crash component tree

---

## SECTION 9: Real-Time WebSocket Audit

### File: `/dashboard/src/hooks/useWebSocket.ts` (397 lines)

#### Event Types Supported

```typescript
export const EventType = {
  NEW_MESSAGE: 'new_message',
  MESSAGE_STATUS_UPDATE: 'message_status_update',
  CONVERSATION_UPDATE: 'conversation_update',
  CONVERSATION_ASSIGNED: 'conversation_assigned',
  CONVERSATION_UNASSIGNED: 'conversation_unassigned',
  CONVERSATION_CLOSED: 'conversation_closed',
  TYPING_INDICATOR: 'typing_indicator',
  LOCK_STATUS: 'lock_status',
  LOCK_ACQUIRED: 'lock_acquired',
  LOCK_RELEASED: 'lock_released',
  AGENT_PRESENCE: 'agent_presence',
  AGENT_ONLINE: 'agent_online',
  AGENT_OFFLINE: 'agent_offline',
  SYSTEM_NOTIFICATION: 'system_notification',
  ERROR: 'error',
  HEARTBEAT: 'heartbeat',
  CONNECTION_ESTABLISHED: 'connection_established',
};
```

**Configuration:**

| Parameter | Default | Purpose |
|-----------|---------|---------|
| `autoReconnect` | true | Auto-reconnect on disconnect |
| `reconnectInterval` | 3000ms | Wait between retries |
| `maxReconnectAttempts` | 10 | Give up after N attempts |
| `heartbeatInterval` | 25000ms | Keep-alive ping |

**Strengths:**
- Automatic reconnection with exponential backoff potential
- Heartbeat to detect dead connections
- Query cache invalidation on events
- Subscription management for specific conversations

**Issues:**

1. **TOKEN IN URL** (Lines 120-123)
   ```typescript
   const getWebSocketUrl = useCallback(() => {
     const baseUrl = config.apiUrl.replace(/^http/, 'ws');
     return `${baseUrl}/ws?token=${token}`;  // Token exposed in URL
   }, [token]);
   ```
   - Token visible in browser history
   - Token visible in server logs
   - Should use auth header or cookie

2. **NO MESSAGE VALIDATION** (Lines 147-217)
   ```typescript
   const handleMessage = useCallback((event: MessageEvent) => {
     try {
       const data: WebSocketEvent = JSON.parse(event.data);
       // Direct use without schema validation
       setLastEvent(data);
   ```
   - No validation of incoming message structure
   - Malicious server could inject bad data

3. **SUBSCRIPTION RACE CONDITION** (Lines 250-255)
   ```typescript
   subscribedConversations.forEach(convId => {
     ws.send(JSON.stringify({ type: 'subscribe', conversation_id: convId }));
   });
   ```
   - Re-subscribes on reconnect
   - No confirmation of subscription success

---

## SECTION 10: Conversation Lock Hook Audit

### File: `/dashboard/src/hooks/useConversationLock.ts` (321 lines)

**Heartbeat Configuration:**

```typescript
const HEARTBEAT_INTERVALS: Record<LockType, number> = {
  [LockType.TYPING]: 10000,      // 10s heartbeat for 30s lock
  [LockType.RESPONDING]: 45000,  // 45s heartbeat for 120s lock
  [LockType.EDITING]: 25000,     // 25s heartbeat for 60s lock
};
```

**Strengths:**
- Proper heartbeat mechanism to maintain locks
- Lock upgrade capability (typing -> responding)
- Automatic release on unmount
- Query cache integration

**Issues:**

1. **NOT USED IN INBOX.TSX**
   - Hook exists but Inbox.tsx doesn't use it
   - Race conditions still possible

2. **NO RETRY LOGIC** (Lines 107-132)
   ```typescript
   const acquireMutation = useMutation<...>({
     mutationFn: async ({ lockType, force = false }) => {
       // Single attempt, no retry
       const response = await api.post(...);
   ```
   - Single attempt to acquire lock
   - Network glitch = failed send

---

## Security Vulnerability Summary

### CRITICAL (P0)

| ID | Issue | Location | CVSS |
|----|-------|----------|------|
| CVE-P3-001 | Unauthenticated conversation access | conversations.py:144-257 | 9.1 |
| CVE-P3-002 | Unauthenticated message sending | conversations.py:789-875 | 9.1 |
| CVE-P3-003 | Unauthenticated file upload | conversations.py:904-1103 | 8.8 |

### HIGH (P1)

| ID | Issue | Location | CVSS |
|----|-------|----------|------|
| CVE-P3-004 | In-memory deduplication not distributed | deduplication_service.py:66-71 | 7.5 |
| CVE-P3-005 | WebSocket token in URL | useWebSocket.ts:120-123 | 7.2 |
| CVE-P3-006 | No lock integration in Inbox UI | Inbox.tsx:238-250 | 6.8 |

### MEDIUM (P2)

| ID | Issue | Location | Impact |
|----|-------|----------|--------|
| CVE-P3-007 | Missing database indexes | conversation.py:84,114,141 | Performance |
| CVE-P3-008 | Large page size allowed | conversations.py:727 | DoS |
| CVE-P3-009 | Force lock without audit | conversation_lock_service.py:66 | Audit |

### LOW (P3)

| ID | Issue | Location | Impact |
|----|-------|----------|--------|
| CVE-P3-010 | Hardcoded price list | Inbox.tsx:353-378 | Maintenance |
| CVE-P3-011 | No WebSocket message validation | useWebSocket.ts:147 | Integrity |
| CVE-P3-012 | Duplicate state management | Inbox.tsx vs InboxContext.tsx | Code quality |

---

## Performance Recommendations

### Database Optimizations

```sql
-- Add missing indexes
CREATE INDEX ix_conversations_status ON conversations(status);
CREATE INDEX ix_conversations_ai_handled ON conversations(ai_handled);
CREATE INDEX ix_conversations_needs_attention ON conversations(needs_attention);
CREATE INDEX ix_messages_sender_type ON messages(sender_type);

-- Composite index for common query pattern
CREATE INDEX ix_conversations_status_assigned ON conversations(status, assigned_to_id);
```

### Deduplication Service

```python
# Move from in-memory to Redis
import redis.asyncio as redis

class RedisDeduplicationService:
    def __init__(self, redis_client: redis.Redis):
        self.redis = redis_client

    async def check_duplicate(self, whatsapp_message_id: str) -> bool:
        # SET NX with TTL for atomic dedup
        result = await self.redis.set(
            f"dedup:{whatsapp_message_id}",
            "1",
            nx=True,
            ex=300  # 5 minute TTL
        )
        return result is None  # None means key existed (duplicate)
```

### Conversation List Pagination

```python
# Use cursor-based pagination for large lists
@router.get("/cursor")
async def get_conversations_cursor(
    cursor: Optional[str] = None,
    limit: int = Query(default=20, le=50),
):
    # Decode cursor to get last_seen timestamp
    # Filter by timestamp > last_seen
    # Return new cursor with last item's timestamp
```

---

## Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────┐
│                       Frontend (React/Vite)                      │
├─────────────────────────────────────────────────────────────────┤
│  Inbox.tsx (1400 lines) - Main Component                        │
│  ├── useConversations() - React Query                           │
│  ├── useConversationMessages() - React Query                    │
│  ├── useSendMessage() - Mutation                                │
│  ├── useWebSocket() - Real-time (NOT INTEGRATED)                │
│  └── useConversationLock() - Locking (NOT INTEGRATED)           │
├─────────────────────────────────────────────────────────────────┤
│                          WebSocket                               │
│  URL: ws://api/ws?token=<JWT>  <-- TOKEN EXPOSURE               │
│  Events: new_message, lock_status, typing_indicator             │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                    Backend (FastAPI)                             │
├─────────────────────────────────────────────────────────────────┤
│  /admin/conversations/*                                          │
│  ├── GET /              <-- NO AUTH (CRITICAL)                   │
│  ├── GET /{id}          <-- NO AUTH (CRITICAL)                   │
│  ├── GET /{id}/messages <-- NO AUTH (CRITICAL)                   │
│  ├── POST /{id}/messages<-- NO AUTH (CRITICAL)                   │
│  ├── POST /filter       <-- Has Auth                             │
│  └── POST /{id}/assign  <-- Has Auth                             │
├─────────────────────────────────────────────────────────────────┤
│  Services                                                        │
│  ├── ConversationLockService (410 lines) - Excellent             │
│  ├── DeduplicationService (257 lines) - IN-MEMORY ONLY           │
│  └── WhatsAppService - Message sending                           │
├─────────────────────────────────────────────────────────────────┤
│  Models                                                          │
│  ├── Conversation - Missing indexes on status, ai_handled        │
│  ├── Message - Missing index on sender_type                      │
│  └── ConversationLock - Well designed                            │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                    PostgreSQL + Redis                            │
│  ├── conversations table (indexed: id, customer_id)              │
│  ├── messages table (indexed: id, conversation_id, wa_msg_id)    │
│  ├── conversation_locks table (indexed: conversation_id)         │
│  └── Redis: NOT USED FOR DEDUP (should be)                       │
└─────────────────────────────────────────────────────────────────┘
```

---

## Remediation Priority Matrix

### Immediate (This Week)

| Priority | Issue | Action |
|----------|-------|--------|
| P0-1 | Unauthenticated endpoints | Add `Depends(require_agent_or_admin)` to all conversation endpoints |
| P0-2 | WebSocket token exposure | Move token to cookie or first message |
| P1-1 | Distributed deduplication | Implement Redis-based deduplication |

### Short-term (2 Weeks)

| Priority | Issue | Action |
|----------|-------|--------|
| P1-2 | Missing DB indexes | Add indexes via Alembic migration |
| P1-3 | Lock integration | Integrate useConversationLock in Inbox.tsx |
| P2-1 | Page size limits | Reduce max page_size to 100 |

### Medium-term (1 Month)

| Priority | Issue | Action |
|----------|-------|--------|
| P2-2 | Server-side filtering | Migrate all filtering to /filter endpoint |
| P2-3 | Audit logging | Add forced lock acquisition logging |
| P3-1 | Code cleanup | Consolidate Inbox.tsx and InboxContext |

---

## Conclusion

The Conversation & Inbox System demonstrates **strong architectural decisions** in areas like concurrency control (conversation locking) and real-time communication patterns. However, **critical security vulnerabilities** exist in the API layer where multiple endpoints lack authentication, exposing sensitive customer conversation data.

### Key Strengths:
1. Conversation locking system prevents race conditions
2. Comprehensive message type support
3. Well-designed schema with proper relationships
4. React Query integration for efficient data fetching

### Critical Gaps:
1. **8 unauthenticated API endpoints** - immediate fix required
2. **In-memory deduplication** - will fail in multi-instance deployment
3. **WebSocket token in URL** - security exposure
4. **Lock hook not integrated** - defeats purpose of lock system

The system is **not production-ready** without addressing the P0 authentication vulnerabilities. The deduplication architecture will fail at scale with multiple backend instances.

---

**Audit Completed:** December 8, 2025
**Next Phase:** Phase 4 - AI Services & Anthropic Integration
**Recommended Review:** Security team review of P0 findings before deployment

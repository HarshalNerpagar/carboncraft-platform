# CarbonCraft WhatsApp Automation System - Comprehensive Audit

**Audit Date:** January 19, 2026
**System:** CarbonCraft Intelligent Sales & Support System (CISS)
**Purpose:** Production-grade audit for AI tool consumption and system improvements

---

## EXECUTIVE SUMMARY

### System Overview
CarbonCraft is an **AI-powered WhatsApp sales automation system** for premium metal card customization in India, handling **1000+ daily customer queries** with intelligent automation and human handoff capabilities.

### Health Score: **82/100** (GOOD)

| Category | Score | Status |
|----------|-------|--------|
| Architecture | 90/100 | Excellent |
| AI Integration | 85/100 | Very Good |
| Real-time Communication | 88/100 | Very Good |
| Security | 80/100 | Good |
| Performance Optimization | 85/100 | Very Good |
| Human Handoff Logic | 82/100 | Good |
| Monitoring & Observability | 65/100 | Needs Improvement |
| Backup & Recovery | 75/100 | Good (post-incident) |

### Key Strengths
1. **Smart Context Management** - 56% token reduction while maintaining quality
2. **Distributed Conversation Locking** - Prevents race conditions across workers
3. **Teacher-Student AI Learning** - Continuous prompt optimization
4. **Multi-Model AI Routing** - Sarvam + Claude Haiku/Sonnet hybrid
5. **Real-time WebSocket** - Instant dashboard updates

### Critical Findings
1. No application-level metrics/tracing (Prometheus, Datadog)
2. Error recovery relies on lock expiration (not signal-based)
3. Rate limiting exists but needs tuning for scale

---

## 1. SYSTEM ARCHITECTURE

### 1.1 High-Level Architecture
```
                    [Cloudflare SSL]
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

### 1.2 Technology Stack

| Layer | Technology | Version |
|-------|------------|---------|
| Backend | FastAPI + SQLAlchemy (async) | Python 3.11 |
| Database | PostgreSQL | 15 |
| Cache | Redis | 7-alpine |
| Dashboard | React + Vite + TypeScript | React 19 |
| Website | Next.js (App Router) | 16 |
| AI Primary | Sarvam-M API | Latest |
| AI Fallback | Claude (Haiku/Sonnet) | claude-3.5 |
| Reverse Proxy | Caddy | 2-alpine |
| Container | Docker Compose | Latest |

### 1.3 Docker Services (6 Containers)

| Service | Health Check | Restart Policy |
|---------|--------------|----------------|
| carboncraft_postgres | `pg_isready` | always |
| carboncraft_redis | `redis-cli ping` | always |
| carboncraft_backend | `GET /health` | always |
| carboncraft_dashboard | `GET /` | always |
| carboncraft_website | `GET /api/health` | always |
| carboncraft_caddy | - | always |

---

## 2. WHATSAPP AUTOMATION FLOW

### 2.1 Complete Message Flow Diagram

```
CUSTOMER SENDS WHATSAPP MESSAGE
           |
           v
[Meta Cloud API Webhook] --> POST /api/webhooks/whatsapp
           |
           v
+------------------------------------------+
|     WEBHOOK HANDLER (Immediate)          |
|------------------------------------------|
| 1. Validate webhook token                |
| 2. Parse WhatsAppWebhookPayload          |
| 3. Return 200 OK immediately             |
+------------------------------------------+
           |
           v (Background Task)
+------------------------------------------+
|     MESSAGE PROCESSING PIPELINE          |
|------------------------------------------|
| Step 1: Parse message content            |
|   - Handle: text/image/audio/video/doc   |
|   - Extract media_id for downloads       |
|                                          |
| Step 2: Download media (if present)      |
|   - Fetch temporary URL from Meta        |
|   - Download immediately (URLs expire)   |
|   - Store as local:{uuid}.{ext}          |
|                                          |
| Step 3: Customer lookup/creation         |
|   - Normalize phone to 10-digit format   |
|   - Create or update customer record     |
|   - Track: is_new_customer flag          |
|                                          |
| Step 4: Conversation management          |
|   - Get or create conversation           |
|   - Reopen if previously closed          |
|   - Single conversation per customer     |
|                                          |
| Step 5: Deduplication (3 layers)         |
|   - Redis cache (distributed)            |
|   - Database unique constraint           |
|   - Content hash (30s window)            |
|   - SKIP if duplicate detected           |
|                                          |
| Step 6: Update conversation state        |
|   - If AI enabled: status = AI_HANDLING  |
|   - If AI disabled: status = WAITING     |
|   - Set needs_attention flag             |
|                                          |
| Step 7: Save message to database         |
|   - sender_type = CUSTOMER               |
|   - Commit before broadcast              |
|                                          |
| Step 8: WebSocket broadcast              |
|   - NEW_MESSAGE event to all agents      |
|   - Graceful failure (non-blocking)      |
|                                          |
| Step 9: Lead scoring (optional)          |
|   - Update customer.lead_score           |
|                                          |
| Step 10: New customer greeting           |
|   - Send branded image + caption         |
|   - Cost-optimized (not template)        |
+------------------------------------------+
           |
           v (Async Background Task)
+------------------------------------------+
|     AI RESPONSE GENERATION               |
|------------------------------------------|
| Route 1: Claude Agent Service            |
|   - External service call                |
|   - Fallback on timeout/error            |
|                                          |
| Route 2: Claude API (Hybrid)             |
|   - ClaudeRouter: Haiku vs Sonnet        |
|   - Extended context (50K tokens)        |
|   - Cost tracking                        |
|                                          |
| Route 3: Sarvam Smart Context            |
|   - Rolling summary + last 5 messages    |
|   - 56% token reduction                  |
|   - Intent-based knowledge               |
|                                          |
| Route 4: Sarvam Legacy                   |
|   - Full conversation history            |
|   - Backward compatibility               |
|                                          |
| Escalation Check (3 levels):             |
|   - Settings keywords                    |
|   - Context signals                      |
|   - Message content analysis             |
|                                          |
| If escalated:                            |
|   - Send handoff message                 |
|   - Set status = ESCALATED               |
|   - Notify agents via WebSocket          |
+------------------------------------------+
           |
           v
+------------------------------------------+
|     RESPONSE DELIVERY                    |
|------------------------------------------|
| 1. Send via WhatsApp API                 |
| 2. Save AI message to database           |
| 3. Broadcast via WebSocket               |
| 4. Update conversation timestamps        |
| 5. Generate rolling summary (optional)   |
+------------------------------------------+
```

### 2.2 Key Files & Entry Points

| Purpose | File | Key Function | Lines |
|---------|------|--------------|-------|
| Webhook Entry | `backend/app/api/webhooks/whatsapp.py` | `receive_webhook()` | 93-149 |
| Message Processing | `backend/app/api/webhooks/whatsapp.py` | `process_incoming_messages()` | 152-497 |
| AI Response | `backend/app/api/webhooks/whatsapp.py` | `_generate_and_send_ai_response()` | 674-851 |
| WhatsApp Client | `backend/app/integrations/whatsapp_client.py` | `send_text_message()` | 110-175 |
| Sarvam Client | `backend/app/integrations/sarvam_client.py` | `chat_completion()` | 149+ |
| Claude Integration | `backend/app/services/ai_service.py` | `generate_response_with_claude()` | 1052-1203 |

### 2.3 Phone Normalization Rules

All phone numbers stored in **10-digit format** (without country code):

| Input | Normalized |
|-------|------------|
| +918149804558 | 8149804558 |
| 918149804558 | 8149804558 |
| 08149804558 | 8149804558 |
| 8149804558 | 8149804558 |

**Critical:** Prevents duplicate customer records across different input formats.

---

## 3. AI INTEGRATION ARCHITECTURE

### 3.1 Multi-Model Routing Strategy

```
Incoming Message
       |
       v
+------------------+
|  Model Router    |
+------------------+
       |
       +-- Simple Query? --> Sarvam-M (cost-optimized)
       |
       +-- Complex/Sales? --> Claude Sonnet (quality)
       |
       +-- Standard Query? --> Claude Haiku (balance)
```

### 3.2 Smart Context System (56% Token Reduction)

**Before Optimization:**
```
Full history: 10 messages     ~500 tokens
Customer profile              ~150 tokens
System prompt                 ~800 tokens
Knowledge context             ~300 tokens
Current message               ~100 tokens
-----------------------------------
TOTAL:                       ~2,300 tokens
```

**After Optimization:**
```
Rolling summary               ~200 tokens
Compact profile               ~100 tokens
System prompt (compact)       ~200 tokens
Focused knowledge             ~200 tokens
Current message               ~100 tokens
-----------------------------------
TOTAL:                        ~800-1,000 tokens
```

**Cost Impact:** ~$0.03 → ~$0.01 per exchange (66% cost reduction)

### 3.3 Context Builder Components

| Component | Purpose | Token Budget |
|-----------|---------|--------------|
| Rolling Summary | Compressed conversation history | ~200 |
| Customer Profile | Persistent preferences | ~100 |
| Last 5 Messages | Recent context | ~300 |
| Intent Knowledge | Relevant FAQs/handlers | ~200 |
| System Prompt | Compact sales guide | ~200 |

**File:** `backend/app/services/context_builder.py` (728 lines)

### 3.4 Teacher-Student Learning System

```
Weekly Cycle:

[Student AI] --> Handles conversations --> [Transcripts]
     ^                                          |
     |                                          v
     |                                   [Teacher AI]
     |                                   Claude Opus 4.5
     |                                          |
     |                                          v
     +---- [PromptVersion] <---- Analyzes & optimizes prompts
           (is_active=True)

Data Tracked:
- conversations_handled (per prompt version)
- success_rate (conversion rate)
- objection_handling_success
- escalation_rate
```

### 3.5 AI Safety Rules (CRITICAL - Never Violated)

```
NEVER ASK FOR:
  - CVV (credit card security code)
  - PIN (debit card PIN)
  - OTP (one-time password)
  - Full card number
  - Bank password

SAFE TO ASK:
  - Card front photo (CVV hidden)
  - Name on card
  - Card expiry date
  - Shipping address
  - Design specifications
```

**Implementation:** Hardcoded in system prompts, no configuration override possible.

---

## 4. DASHBOARD ARCHITECTURE

### 4.1 Inbox Component Structure

```
/dashboard/src/pages/Inbox/
├── index.tsx                    # 4-column responsive layout
├── contexts/InboxContext.tsx    # Centralized state (425 lines)
├── types.ts                     # TypeScript interfaces
└── components/
    ├── ConversationList/        # Virtualized list
    ├── ChatPanel/
    │   ├── ChatHeader.tsx       # Assignment controls
    │   ├── MessageList.tsx      # Virtualized messages
    │   └── MessageInput/        # Composer + AI suggestions
    ├── CustomerPanel/           # Customer details + AI toggle
    └── FilterSidebar/           # Status/assignment filters
```

### 4.2 State Management

| State Type | Technology | Purpose |
|------------|------------|---------|
| Server State | React Query | Conversations, messages, counts |
| Local State | React Context | Filters, selection, mobile view |
| Real-time | WebSocket | Live message updates |
| Cache | React Query | Optimistic updates |

**Key Patterns:**
- Debounced search (300ms)
- Server-side counts (lightweight)
- WebSocket cache mutations (instant UI)
- Infinite scroll with virtualization

### 4.3 Real-time WebSocket Events

| Event | Trigger | Action |
|-------|---------|--------|
| NEW_MESSAGE | Customer/AI sends | Add to cache, invalidate lists |
| CONVERSATION_UPDATE | Status change | Refresh conversation |
| CONVERSATION_ASSIGNED | Agent takes | Update assignment |
| TYPING_INDICATOR | Agent typing | Show indicator |
| LOCK_ACQUIRED | Lock taken | Show lock status |
| LOCK_RELEASED | Lock freed | Clear lock status |

**Connection:** Cookie-based auth, 25s heartbeat, 10 reconnect attempts

### 4.4 Agent Workflow

```
Conversation Arrives (UNREAD)
         |
         v
   AI Enabled? ----Yes----> AI_HANDLING
         |                       |
         No                      v
         |              AI Responds
         v                       |
     WAITING                     v
         |              Escalation? ---Yes---> ESCALATED
         v                       |                  |
   Agent Views                   No                 v
         |                       |            Agent Notified
         v                       v                  |
   Agent Responds          AI Continues             v
         |                       |            Agent Takes Over
         v                       v                  |
   WAITING/ACTIVE          AI_HANDLING              v
         |                       |              WAITING
         v                       v                  |
     CLOSED                  CLOSED                 v
                                                CLOSED
```

---

## 5. DATA MODELS & RELATIONSHIPS

### 5.1 Core Entity Relationship

```
Customer (Primary Entity)
    |
    +---> 1:N Conversations
    |         |
    |         +---> 1:N Messages
    |         |
    |         +---> 1:1 RollingSummary
    |         |
    |         +---> 1:1 ConversationLock
    |         |
    |         +---> 1:N Orders
    |         |
    |         +---> M:1 AssignedAgent
    |
    +---> 1:N Orders
    |         |
    |         +---> 1:N Payments
    |         |
    |         +---> M:1 Agent (created_by, verified_by)
    |
    +---> 1:N ScoreHistory
```

### 5.2 Key Models Summary

| Model | Fields | Purpose |
|-------|--------|---------|
| **Customer** | phone, name, lead_score, preferred_language, total_orders, total_spent | Central customer record with learned preferences |
| **Conversation** | status, channel, ai_handled, assigned_to_id, needs_attention, tags | Chat session with state management |
| **Message** | content, sender_type, message_type, media_url, reply_to_message_id | Individual messages with threading |
| **Order** | status (12 states), card_type, amount, shipping_*, tracking_number | Full CRM order lifecycle |
| **ConversationLock** | conversation_id, locked_by_id, lock_type, expires_at | Distributed locking (30-120s) |
| **Agent** | email, role, is_online, conversations_handled, avg_response_time | Team member with performance metrics |

### 5.3 Conversation Status States

| Status | Description | AI Action |
|--------|-------------|-----------|
| UNREAD | New message, not viewed | AI may handle if enabled |
| WAITING | Needs agent attention | AI disabled or escalated |
| AI_HANDLING | AI actively responding | Generates responses |
| ESCALATED | AI transferred to human | No AI response |
| ACTIVE | Agent handling (legacy) | No AI response |
| CLOSED | Conversation resolved | No action |

### 5.4 Order Status Flow

```
PENDING --> CONFIRMED --> ADVANCE_RECEIVED --> DESIGN_PENDING
                                                      |
                                                      v
DELIVERED <-- OUT_FOR_DELIVERY <-- SHIPPED <-- READY_TO_SHIP
                                                      ^
                                                      |
                            QUALITY_CHECK <-- IN_PRODUCTION <-- DESIGN_APPROVED

Alternative: CANCELLED or REFUNDED (any stage)
```

---

## 6. HUMAN HANDOFF LOGIC

### 6.1 Escalation Triggers (4 Levels)

| Level | Source | Examples |
|-------|--------|----------|
| 1. Settings | Configurable keywords | "speak to human", "refund", "complaint" |
| 2. Context | Conversation analysis | Repeated similar questions, low confidence |
| 3. Knowledge | Pre-defined patterns | CAPS, !!!, abusive language, threats |
| 4. Router | Claude assessment | Policy/legal issues, security concerns |

### 6.2 Escalation Response

```
Hindi/Hinglish Message:
"Main aapko humari senior team se connect kar raha hoon -
wo better help kar payenge! Ek minute... 🙏"

Translation:
"I'm connecting you to our senior team - they'll help better!
One moment... 🙏"
```

### 6.3 Agent Assignment Flow

```
Escalation Triggered
        |
        v
conversation.status = ESCALATED
        |
        v
WebSocket: CONVERSATION_UPDATE event
        |
        v
Dashboard: Conversation appears in "Waiting" filter
        |
        v
Agent clicks "Assign to Me"
        |
        v
acquire_lock(conversation_id, agent_id, RESPONDING)
        |
        +-- Success --> Agent handles, sends response
        |
        +-- Locked by other --> Show "Locked by {name}, expires in {X}s"
```

### 6.4 AI Enable/Disable Control

| Control | Location | Persistence |
|---------|----------|-------------|
| Global Toggle | Settings page | SystemSettings table |
| Per-conversation | Customer Panel | conversation.ai_handled |
| Automatic | Escalation | Sets ai_handled=False |

---

## 7. CONCURRENCY & LOCKING

### 7.1 Problem Solved

```
Without Locking:
  Worker 1: Reads conversation, calls AI
  Worker 2: Reads conversation, calls AI (same time)
  Worker 1: Sends response
  Worker 2: Sends response
  Customer: Receives DUPLICATE messages!

With Locking:
  Worker 1: acquire_lock() --> Success
  Worker 2: acquire_lock() --> FAILS (LockAcquisitionError)
  Worker 1: Calls AI, sends response
  Worker 1: release_lock()
  Worker 2: Skips processing (no duplicate)
```

### 7.2 Lock Types & Timeouts

| Lock Type | Timeout | Use Case |
|-----------|---------|----------|
| TYPING | 30 seconds | Agent is typing |
| RESPONDING | 120 seconds | Agent/AI sending message |
| EDITING | 60 seconds | Agent editing customer info |

### 7.3 Lock Service API

| Method | Purpose |
|--------|---------|
| `acquire_lock(conv_id, agent_id, type)` | Get exclusive lock |
| `release_lock(conv_id, agent_id)` | Release lock |
| `extend_lock(conv_id, agent_id, seconds)` | Extend timeout |
| `get_lock_status(conv_id)` | Check current holder |
| `cleanup_expired_locks()` | Background cleanup |

**File:** `backend/app/services/conversation_lock_service.py` (410 lines)

---

## 8. SECURITY ARCHITECTURE

### 8.1 Authentication Flow

```
Login Request
      |
      v
POST /auth/login (email, password)
      |
      v
Verify credentials --> JWT token generated
      |
      v
Set HTTP-only cookie (COOKIE_NAME = "carboncraft_token")
      |
      v
Subsequent requests:
  1. Read token from cookie (primary)
  2. Fallback: Authorization header
      |
      v
Validate JWT --> Fetch Agent --> Check is_active
      |
      v
Protected endpoint access granted
```

### 8.2 Role-Based Access Control

| Role | Permissions |
|------|-------------|
| ADMIN | Full access, all endpoints |
| AGENT | Dashboard, conversation handling |
| VIEWER | Read-only access |

### 8.3 Security Measures

| Layer | Implementation |
|-------|----------------|
| SSL/TLS | Cloudflare (external), Caddy (internal) |
| CORS | Strict origin whitelist |
| Rate Limiting | 100 req/min per IP |
| Request Size | 20MB max (1MB for webhooks) |
| JWT | SECRET_KEY min 32 chars |
| Cookies | HTTP-only, Secure, SameSite |

---

## 9. PERFORMANCE METRICS

### 9.1 Query Optimizations

| Optimization | Implementation |
|--------------|----------------|
| Indexes | phone, status, last_customer_message_at, needs_attention |
| Eager Loading | `lazy="selectin"` for relationships |
| Pagination | Server-side, 50 items/page |
| Virtualization | Dashboard uses react-virtual |

### 9.2 Token Optimization Results

| Metric | Before | After | Improvement |
|--------|--------|-------|-------------|
| Tokens/exchange | 2,300 | 1,000 | 56% reduction |
| Cost/exchange | $0.03 | $0.01 | 66% reduction |
| Context quality | Good | Good/Better | Maintained |

### 9.3 Real-time Performance

| Metric | Value |
|--------|-------|
| WebSocket heartbeat | 25 seconds |
| Message broadcast | <100ms |
| Cache update | Instant (no refetch) |
| Reconnect attempts | 10 max |
| Search debounce | 300ms |

---

## 10. RECOMMENDATIONS FOR IMPROVEMENT

### 10.1 Critical (Immediate)

| Issue | Impact | Recommendation |
|-------|--------|----------------|
| No metrics/tracing | Blind to performance issues | Add Prometheus + Grafana |
| Lock expiration-based recovery | Slow recovery on crash | Add signal-based cleanup |
| No alerting | Miss critical errors | Add PagerDuty/Slack alerts |

### 10.2 High Priority (This Month)

| Issue | Impact | Recommendation |
|-------|--------|----------------|
| Rate limiting needs tuning | Potential abuse | Analyze traffic, adjust limits |
| Redis caching underutilized | Repeated DB queries | Add conversation caching |
| No request tracing | Hard to debug | Add OpenTelemetry |

### 10.3 Medium Priority (This Quarter)

| Issue | Impact | Recommendation |
|-------|--------|----------------|
| Single PostgreSQL instance | No failover | Add read replica |
| No load testing | Unknown capacity | Run k6/Locust tests |
| Manual deployment | Error-prone | Add CI/CD with rollback |

---

## 11. KEY FILES REFERENCE

### 11.1 Backend Core Files

| File | Lines | Purpose |
|------|-------|---------|
| `api/webhooks/whatsapp.py` | 851 | Webhook handler, message processing |
| `services/ai_service.py` | 1614 | AI generation, prompts, routing |
| `services/context_builder.py` | 728 | Smart context, token optimization |
| `services/conversation_lock_service.py` | 410 | Distributed locking |
| `integrations/whatsapp_client.py` | 854 | WhatsApp API client |
| `integrations/sarvam_client.py` | 200+ | Sarvam AI client |
| `websocket/manager.py` | 200+ | WebSocket connection manager |
| `websocket/events.py` | 252 | Event types and creation |

### 11.2 Dashboard Core Files

| File | Lines | Purpose |
|------|-------|---------|
| `pages/Inbox/index.tsx` | 445 | Main inbox layout |
| `pages/Inbox/contexts/InboxContext.tsx` | 425 | State management |
| `components/ChatPanel/index.tsx` | 241 | Chat interface |
| `components/ChatPanel/MessageList.tsx` | 230 | Virtualized messages |
| `components/ChatPanel/MessageInput/index.tsx` | 286 | Message composer |
| `contexts/WebSocketContext.tsx` | 368 | Real-time connection |
| `hooks/useApi.ts` | 700+ | React Query hooks |
| `services/api.ts` | 1290 | Axios client, 80+ endpoints |

### 11.3 Configuration Files

| File | Purpose |
|------|---------|
| `docker-compose.yml` | 6-service orchestration |
| `config/Caddyfile` | Reverse proxy config |
| `backend/app/core/config.py` | Environment validation |
| `.env` | Secrets (not in repo) |

---

## 12. API ENDPOINTS SUMMARY

### 12.1 Webhook Endpoints

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/api/webhooks/whatsapp` | GET | Webhook verification |
| `/api/webhooks/whatsapp` | POST | Message reception |

### 12.2 Admin Endpoints (Protected)

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/admin/conversations` | GET | List with filters |
| `/admin/conversations/{id}` | GET | Single conversation |
| `/admin/conversations/{id}/messages` | GET | Message history |
| `/admin/conversations/{id}/messages` | POST | Send message |
| `/admin/conversations/{id}/assign` | POST | Assign to agent |
| `/admin/conversations/{id}/unassign` | POST | Remove assignment |
| `/admin/conversations/{id}/ai` | PATCH | Toggle AI |
| `/admin/agents` | GET | List agents |
| `/admin/settings` | GET/PATCH | System settings |

### 12.3 WebSocket Endpoint

| Endpoint | Auth | Purpose |
|----------|------|---------|
| `/ws` | Cookie | Real-time events |

---

## 13. TESTING CHECKLIST

### 13.1 Automation Flow Testing

- [ ] Send WhatsApp message, verify webhook receives
- [ ] Verify customer creation with phone normalization
- [ ] Verify conversation creation/reopen logic
- [ ] Verify deduplication (send same message twice)
- [ ] Verify AI response generation
- [ ] Verify escalation triggers work
- [ ] Verify WebSocket broadcasts to dashboard

### 13.2 Dashboard Testing

- [ ] Login/logout flow
- [ ] Conversation list loading with filters
- [ ] Message sending from dashboard
- [ ] AI toggle functionality
- [ ] Assignment/transfer workflow
- [ ] Real-time message updates
- [ ] Mobile responsiveness

### 13.3 Concurrency Testing

- [ ] Two agents assign same conversation (lock should prevent)
- [ ] AI and agent respond simultaneously (lock should prevent)
- [ ] Worker crash and lock expiration recovery

---

## 14. GLOSSARY

| Term | Definition |
|------|------------|
| Smart Context | Token-optimized context building using rolling summaries |
| Rolling Summary | Progressive summary of conversation history |
| Teacher-Student | Claude Opus 4.5 optimizes prompts for Sarvam/Haiku |
| ConversationLock | Database-level mutex for concurrent access |
| Lead Score | 0-100 score based on engagement, intent, profile |
| Escalation | AI transfers conversation to human agent |
| Think Mode | Sarvam-M's reasoning-enhanced response generation |

---

## 15. CHANGE LOG

| Date | Change | Impact |
|------|--------|--------|
| Dec 2025 | Data loss incident, backup system added | High |
| Dec 2025 | 54+ endpoints secured with auth | High |
| Dec 2025 | WebSocket moved to cookie auth | Medium |
| Dec 2025 | Redis deduplication added | Medium |
| Dec 2025 | Dynamic settings system added | Medium |

---

## APPENDIX A: AI INTEGRATION DEEP-DIVE

### A.1 System Prompts (Full Content)

#### CARBONCRAFT_SYSTEM_PROMPT (Sarvam-M)
```
~800 tokens | Used for: Sarvam-M Think Mode

Identity:
- CarbonCraft founder (Harshal Nerpagar), 19yo CS/AI student
- Bilingual: Hindi/Hinglish (natural, not formal)

Products & Pricing:
| Product          | Price   | Notes               |
|------------------|---------|---------------------|
| Matte Black      | ₹2,999  | Most Popular        |
| Glossy Finish    | ₹3,499  |                     |
| Gold Metal       | ₹4,999  |                     |
| Rose Gold        | ₹5,999  |                     |
| NFC Tap-to-Pay   | +₹500   | Add-on              |
| Custom Design    | ₹2,999-7,999 | Varies        |

Ordering Process:
1. Customer confirms → ₹1,000 advance (UPI/Paytm/PhonePe)
2. Design confirmation (customer sends card photo)
3. Production (3-5 days)
4. Final photos → Remaining balance
5. Free shipping via Delhivery (3-5 days)

Safety Rules (HARDCODED):
- NEVER ask for: CVV, PIN, OTP, full card number, bank password
- ALLOWED: Card front photo (CVV hidden), name, expiry, address

Output Format Requirement:
<think>
[Reasoning about customer intent, objections, next steps]
</think>

[Response in Hindi/Hinglish]
```

#### CLAUDE_SALES_SYSTEM_PROMPT (Claude Models)
```
~2,500 tokens | Generated by Claude Opus 4.5 Teacher AI | v3.0

More conversational, cost-optimized for Claude's larger context window.
Includes:
- Compressed pricing table
- Service options (DIY vs Full Service)
- Objection handling templates
- NFC/tap-to-pay explanation
- GST/trust signals (GST registered, 6000+ customers)
- Same safety rules as Sarvam prompt
```

### A.2 Claude Router Logic

**File:** `backend/app/services/ai_service.py` (ClaudeRouter class)

```python
class ClaudeRouter:
    """Routes messages to appropriate Claude model based on complexity."""

    HAIKU_TRIGGERS = [
        # Simple queries - use cheap model
        "hi", "hello", "thanks", "ok", "bye",
        "price", "cost", "kitna", "shipping",
        "address", "delivery", "track"
    ]

    SONNET_TRIGGERS = [
        # Complex/sales-critical - use quality model
        "objection", "expensive", "compare", "why should",
        "payment problem", "not sure", "think about",
        "discount", "offer", "bulk order"
    ]

    def route(self, message: str, context: dict) -> RouteResult:
        # Check for buying signals (always Sonnet for closing)
        if context.get("is_buying_signal"):
            return RouteResult(model="sonnet", reason="buying_signal")

        # Check for escalation signals (skip AI, escalate)
        if self._should_escalate(message, context):
            return RouteResult(model=None, escalate=True, reason="escalation_needed")

        # Route based on message complexity
        message_lower = message.lower()

        # Check Sonnet triggers first (higher priority)
        for trigger in self.SONNET_TRIGGERS:
            if trigger in message_lower:
                return RouteResult(model="sonnet", reason=f"trigger:{trigger}")

        # Check Haiku triggers
        for trigger in self.HAIKU_TRIGGERS:
            if trigger in message_lower:
                return RouteResult(model="haiku", reason=f"trigger:{trigger}")

        # Default: Use context size to decide
        if context.get("message_count", 0) > 10:
            return RouteResult(model="sonnet", reason="long_conversation")

        return RouteResult(model="haiku", reason="default")
```

### A.3 Token Optimization Implementation

#### Rolling Summary Generation
```python
# backend/app/services/conversation_summary_service.py

class ConversationSummaryService:
    """Generates progressive summaries to reduce token usage."""

    SUMMARY_PROMPT = """
    Summarize this conversation in 3-5 bullet points:
    - Customer intent and interest level
    - Products discussed and objections raised
    - Current status (ready to buy, needs info, objection, etc.)
    - Key preferences mentioned

    Keep under 100 words. Hindi/Hinglish terms OK.
    """

    async def generate_rolling_summary(
        self,
        db: AsyncSession,
        conversation_id: UUID,
        new_messages: List[Message]
    ) -> RollingSummary:
        # Get existing summary
        existing = await self._get_existing_summary(db, conversation_id)

        if existing and len(new_messages) < 5:
            # Append to existing (efficient for small updates)
            return await self._append_to_summary(existing, new_messages)
        else:
            # Regenerate full summary (every 20 messages)
            all_messages = await self._get_all_messages(db, conversation_id)
            return await self._generate_fresh_summary(all_messages)

    async def _generate_fresh_summary(self, messages: List[Message]) -> str:
        # Use Haiku for summarization (cheap, fast)
        response = await claude_client.chat(
            model="claude-3-haiku-20240307",
            messages=[
                {"role": "system", "content": self.SUMMARY_PROMPT},
                {"role": "user", "content": self._format_messages(messages)}
            ],
            max_tokens=200  # Force brevity
        )
        return response.content
```

#### Smart Context Assembly
```python
# backend/app/services/context_builder.py

async def build_context(
    self,
    db: AsyncSession,
    conversation_id: UUID,
    customer_id: UUID,
    new_message: str
) -> Dict[str, Any]:
    """Build token-optimized context for AI generation."""

    # Parallel fetches for efficiency
    customer, summary, recent_messages, knowledge = await asyncio.gather(
        self._get_customer_profile(db, customer_id),
        self._get_rolling_summary(db, conversation_id),
        self._get_recent_messages(db, conversation_id, limit=5),
        self._get_intent_knowledge(new_message)
    )

    # Detect intent for focused knowledge retrieval
    intent = self._detect_intent(new_message, summary)

    # Build optimized context
    context = {
        # Customer context (~100 tokens)
        "customer": {
            "name": customer.name,
            "preferred_language": customer.preferred_language,
            "lead_score": customer.lead_score,
            "total_orders": customer.total_orders,
            "common_objections": customer.common_objections[:2],  # Top 2 only
        },

        # Conversation summary (~200 tokens)
        "summary": summary.content if summary else None,

        # Recent messages only (~300 tokens for 5 messages)
        "recent_messages": [
            {"role": m.sender_type.value, "content": m.content[:500]}
            for m in recent_messages
        ],

        # Intent-specific knowledge (~200 tokens)
        "knowledge": knowledge,

        # Current message
        "current_message": new_message,

        # Signals
        "detected_intent": intent,
        "is_buying_signal": self._is_buying_signal(new_message),
        "should_escalate": self._should_escalate(new_message, summary),
    }

    return context
```

### A.4 Think Mode Implementation

**File:** `backend/app/integrations/sarvam_client.py`

```python
class SarvamClient:
    """Sarvam-M API client with Think Mode support."""

    async def chat_completion_with_thinking(
        self,
        messages: List[Dict],
        system_prompt: str,
        reasoning_effort: ReasoningEffort = ReasoningEffort.MEDIUM
    ) -> Tuple[str, Optional[str]]:
        """
        Generate response with optional thinking extraction.

        Returns: (response, thinking)
        """

        # Build request
        payload = {
            "model": "sarvam-m",
            "messages": [
                {"role": "system", "content": system_prompt},
                *messages
            ],
            "temperature": 0.5,  # Consistent for Think Mode
            "max_tokens": 5000,  # Prevent truncation of thinking
        }

        # Add Think Mode parameters
        if reasoning_effort != ReasoningEffort.NONE:
            payload["reasoning_effort"] = reasoning_effort.value

        # Make request
        response = await self._make_request("/chat/completions", payload)

        # Extract thinking (if present)
        full_text = response["choices"][0]["message"]["content"]
        thinking, response_text = self._extract_thinking(full_text)

        return response_text, thinking

    def _extract_thinking(self, text: str) -> Tuple[Optional[str], str]:
        """Extract <think>...</think> block from response."""

        think_match = re.search(r'<think>(.*?)</think>', text, re.DOTALL)

        if think_match:
            thinking = think_match.group(1).strip()
            response = text.replace(think_match.group(0), '').strip()
            return thinking, response

        return None, text
```

### A.5 Intent Detection & Knowledge Retrieval

```python
# backend/app/services/knowledge_service.py

class KnowledgeService:
    """Intent-based knowledge retrieval from JSON knowledge base."""

    INTENT_PATTERNS = {
        "pricing": ["price", "cost", "kitna", "paisa", "rupee", "₹", "amount"],
        "process": ["order", "kaise", "how", "process", "step", "delivery", "ship"],
        "safety": ["safe", "secure", "trust", "fake", "scam", "legitimate", "real"],
        "features": ["nfc", "tap", "material", "quality", "difference", "compare"],
        "objection_handling": ["expensive", "mehenga", "costly", "discount", "offer"],
        "general": []  # Fallback
    }

    def detect_intent(self, message: str) -> Dict:
        """Detect primary intent and gather relevant context."""

        message_lower = message.lower()

        result = {
            "primary_intent": "general",
            "is_greeting": any(g in message_lower for g in ["hi", "hello", "namaste"]),
            "is_pricing_query": False,
            "is_order_intent": False,
            "is_safety_concern": False,
            "is_nfc_question": False,
            "is_process_question": False,
            "is_objection": False,
            "objection_type": None,
            "mentioned_product": None,
            "relevant_faqs": [],
            "objection_handler": None,
        }

        # Check each intent pattern
        for intent, patterns in self.INTENT_PATTERNS.items():
            if any(p in message_lower for p in patterns):
                result["primary_intent"] = intent
                result[f"is_{intent}_query"] = True
                break

        # Get relevant knowledge
        result["relevant_faqs"] = self._get_faqs_for_intent(result["primary_intent"])

        # Check for objection
        objection = self._detect_objection(message_lower)
        if objection:
            result["is_objection"] = True
            result["objection_type"] = objection["type"]
            result["objection_handler"] = objection["handler"]

        # Check for product mention
        result["mentioned_product"] = self._detect_product(message_lower)

        return result

    def _detect_objection(self, message: str) -> Optional[Dict]:
        """Detect specific objection type."""

        OBJECTION_HANDLERS = {
            "price": {
                "triggers": ["expensive", "mehenga", "costly", "too much"],
                "handler": "Compare with bank debit card replacement cost (₹500). Our card lasts 10+ years, premium feel."
            },
            "trust": {
                "triggers": ["scam", "fake", "fraud", "trust"],
                "handler": "Show GST registration, 6000+ customers, website testimonials, COD option available."
            },
            "need": {
                "triggers": ["why need", "already have", "bank card"],
                "handler": "Impression matters! Premium card shows success. Great for business meetings, dates."
            }
        }

        for obj_type, data in OBJECTION_HANDLERS.items():
            if any(t in message for t in data["triggers"]):
                return {"type": obj_type, "handler": data["handler"]}

        return None
```

---

## APPENDIX B: DASHBOARD WORKFLOWS DEEP-DIVE

### B.1 Complete Inbox State Machine

```typescript
// dashboard/src/pages/Inbox/contexts/InboxContext.tsx

interface InboxState {
  // Auth
  agent: Agent | null;
  isAdmin: boolean;

  // Filters
  searchQuery: string;          // Debounced 300ms
  selectedFilter: StatusFilter; // 'all' | 'active' | 'ai_handling' | 'waiting' | 'unread'
  assignmentFilter: AssignmentFilter; // 'all' | 'my' | 'unassigned'
  selectedTag: string | null;

  // Selection
  selectedConversationId: string | null;
  selectedConversation: Conversation | null;  // Memoized lookup

  // Data (React Query managed)
  conversations: Conversation[];              // Flattened infinite pages
  filteredConversations: Conversation[];      // Client-filtered subset
  counts: ConversationCounts;                 // Server-side badge counts

  // Infinite Scroll
  hasNextPage: boolean;
  isFetchingNextPage: boolean;
  fetchNextPage: () => void;
  totalConversations: number;

  // Mobile
  isMobile: boolean;
  mobileView: 'list' | 'chat';
  showCustomerSheet: boolean;
  showFilterSheet: boolean;
}

// State transitions
type InboxAction =
  | { type: 'SET_SEARCH_QUERY'; query: string }
  | { type: 'SET_FILTER'; filter: StatusFilter }
  | { type: 'SET_ASSIGNMENT_FILTER'; filter: AssignmentFilter }
  | { type: 'SELECT_CONVERSATION'; id: string }
  | { type: 'CLEAR_SELECTION' }
  | { type: 'SET_MOBILE_VIEW'; view: 'list' | 'chat' }
  | { type: 'TOGGLE_CUSTOMER_SHEET' }
  | { type: 'TOGGLE_FILTER_SHEET' }
  | { type: 'REFRESH_CONVERSATIONS' };
```

### B.2 Agent Interaction Flows

#### Flow 1: View Conversation
```
Agent clicks conversation in list
        |
        v
setSelectedConversationId(id)
        |
        v
useConversationMessages(id) triggers
        |
        +-- Cache hit --> Use cached messages
        |
        +-- Cache miss --> Fetch from API
        |
        v
MessageList renders (virtualized)
        |
        v
Scroll to bottom (useEffect)
        |
        v
Mark conversation as viewed (PATCH /conversations/{id}/view)
        |
        v
Update agent_last_viewed_at
```

#### Flow 2: Send Message
```
Agent types in MessageInput
        |
        v
Local state: messageContent
        |
        v
Agent clicks Send (or Enter)
        |
        v
useSendMessage mutation
        |
        v
POST /admin/conversations/{id}/messages
{
  "content": "message text",
  "reply_to_message_id": optional  // If replying
}
        |
        v
Backend:
  1. Validate agent permission
  2. Acquire RESPONDING lock
  3. Save message (sender_type: AGENT)
  4. Send via WhatsApp API
  5. Broadcast WebSocket event
  6. Release lock
        |
        v
Frontend receives WebSocket NEW_MESSAGE
        |
        v
queryClient.setQueriesData() adds to cache
        |
        v
Message appears instantly in MessageList
```

#### Flow 3: Assign to Self
```
Agent clicks "Assign to Me" in ChatHeader
        |
        v
assignMutation.mutateAsync({
  conversationId,
  agentId: currentAgent.id
})
        |
        v
POST /admin/conversations/{id}/assign
        |
        v
Backend:
  1. acquire_lock(conversation_id, agent_id, RESPONDING)
  2. conversation.assigned_to_id = agent_id
  3. conversation.assigned_at = now
  4. Broadcast CONVERSATION_ASSIGNED event
        |
        v
WebSocket: CONVERSATION_ASSIGNED received
        |
        v
queryClient.invalidateQueries(['conversations'])
        |
        v
UI updates: Shows "Assigned to You"
```

#### Flow 4: Toggle AI
```
Agent clicks AI toggle in CustomerPanel
        |
        v
useToggleConversationAI mutation
        |
        v
PATCH /admin/conversations/{id}/ai
{ "ai_enabled": true/false }
        |
        v
Backend:
  1. conversation.ai_handled = value
  2. If enabling: status = AI_HANDLING
  3. If disabling: status = WAITING
  4. Broadcast CONVERSATION_UPDATE event
        |
        v
WebSocket: CONVERSATION_UPDATE received
        |
        v
UI updates: Toggle reflects new state
```

### B.3 WebSocket Event Handling

```typescript
// dashboard/src/contexts/WebSocketContext.tsx

const handleWebSocketMessage = (event: MessageEvent) => {
  const data = JSON.parse(event.data);

  switch (data.type) {
    case 'new_message':
      // Add message to cache without refetch
      queryClient.setQueriesData(
        ['conversation', data.data.conversation_id, 'messages'],
        (old: Message[] | undefined) => {
          if (!old) return old;
          // Check if already exists (prevent duplicates)
          if (old.some(m => m.id === data.data.message_id)) return old;
          return [...old, data.data];
        }
      );
      // Invalidate conversation list (update last_message preview)
      queryClient.invalidateQueries({ queryKey: ['conversations'] });
      break;

    case 'conversation_update':
      // Refresh single conversation
      queryClient.invalidateQueries({
        queryKey: ['conversation', data.data.conversation_id]
      });
      // Refresh lists to update badges/counts
      queryClient.invalidateQueries({ queryKey: ['conversations'] });
      queryClient.invalidateQueries({ queryKey: ['conversation-counts'] });
      break;

    case 'conversation_assigned':
      // Same as update
      queryClient.invalidateQueries({ queryKey: ['conversations'] });
      break;

    case 'typing_indicator':
      // Update typing state (local state, not cache)
      setTypingIndicators(prev => ({
        ...prev,
        [data.data.conversation_id]: data.data.is_typing
          ? { agent_name: data.data.agent_name }
          : null
      }));
      break;

    case 'lock_status':
      // Update lock state for UI display
      setLockStatus(prev => ({
        ...prev,
        [data.data.conversation_id]: data.data.is_locked
          ? { locked_by: data.data.locked_by_name, expires_at: data.data.expires_at }
          : null
      }));
      break;

    case 'heartbeat':
      // Reset reconnect timer
      lastHeartbeatRef.current = Date.now();
      break;
  }
};
```

### B.4 Component Hierarchy & Props

```
<Inbox>
├── <InboxProvider>                     # Context provider
│   ├── <FilterSidebar>                 # Left: 224px
│   │   ├── <StatusFilters>             # All, Active, AI, Waiting, Unread
│   │   ├── <AssignmentFilters>         # My Chats, Unassigned
│   │   ├── <TagFilters>                # Dynamic from API
│   │   └── <TeamList>                  # Agent list
│   │
│   ├── <ConversationList>              # Second: 320px
│   │   ├── <SearchInput>               # Debounced search
│   │   ├── <VirtualizedList>           # react-virtual
│   │   │   └── <ConversationItem>      # Per conversation row
│   │   │       ├── CustomerName
│   │   │       ├── LastMessage (truncated)
│   │   │       ├── StatusBadge
│   │   │       ├── LeadScoreBadge
│   │   │       └── Timestamp
│   │   └── <LoadMoreButton>            # Infinite scroll
│   │
│   ├── <ChatPanel>                     # Third: flex-1
│   │   ├── <ChatHeader>
│   │   │   ├── CustomerName
│   │   │   ├── AssignmentControls      # Assign/Unassign/Transfer
│   │   │   ├── StatusBadge
│   │   │   └── AIStatusIndicator
│   │   │
│   │   ├── <MessageList>               # Virtualized
│   │   │   └── <MessageBubble>         # Per message
│   │   │       ├── Avatar (Customer/AI/Agent)
│   │   │       ├── Content
│   │   │       ├── MediaPreview        # Image/video/audio
│   │   │       ├── ReplyPreview        # If replying to message
│   │   │       └── Timestamp
│   │   │
│   │   └── <MessageInput>
│   │       ├── <ReplyPreview>          # If replying
│   │       ├── <AttachButton>          # File upload
│   │       ├── <TextArea>              # Auto-resize
│   │       ├── <EmojiPicker>           # 8x8 grid
│   │       ├── <AISuggestionsPopover>  # Sparkle icon
│   │       └── <SendButton>
│   │
│   └── <CustomerPanel>                 # Right: 288px
│       ├── <CustomerInfo>
│       │   ├── Name, Phone
│       │   ├── LeadStatus badge
│       │   └── LeadScore progress bar
│       │
│       ├── <AISettings>
│       │   └── AI Toggle switch
│       │
│       ├── <TagsManager>
│       │   └── Multi-select tags
│       │
│       └── <QuickActions>
│           ├── Create Order button
│           ├── Send Payment Link
│           └── Quick Replies modal
│
└── <MobileViews>                       # Responsive
    ├── <BottomSheet filter>
    └── <BottomSheet customer>
```

### B.5 React Query Cache Keys

```typescript
// Query key structure for cache management

const QUERY_KEYS = {
  // Conversation lists
  conversations: ['conversations'],
  myConversations: ['my-conversations'],
  unassignedConversations: ['unassigned-conversations'],
  infiniteConversations: (filters: Filters) =>
    ['infinite-conversations', filters],

  // Single conversation
  conversation: (id: string) => ['conversation', id],
  conversationMessages: (id: string) => ['conversation', id, 'messages'],
  conversationMediaUrls: (id: string) => ['conversation', id, 'media-urls'],

  // Counts (sidebar badges)
  conversationCounts: ['conversation-counts'],

  // Agents
  agents: ['agents'],
  agentById: (id: string) => ['agent', id],

  // Tags
  tagOptions: ['tags', 'options'],

  // Settings
  systemSettings: ['system-settings'],
};

// Invalidation patterns
const INVALIDATION_PATTERNS = {
  onMessageSent: [
    QUERY_KEYS.conversations,
    QUERY_KEYS.myConversations,
    QUERY_KEYS.conversationCounts,
    // Specific conversation messages invalidated separately
  ],

  onConversationAssigned: [
    QUERY_KEYS.conversations,
    QUERY_KEYS.myConversations,
    QUERY_KEYS.unassignedConversations,
    QUERY_KEYS.conversationCounts,
  ],

  onAIToggled: [
    QUERY_KEYS.conversations,
    QUERY_KEYS.conversationCounts,
    // Specific conversation invalidated separately
  ],
};
```

---

## APPENDIX C: API SPECIFICATIONS

### C.1 Authentication Endpoints

#### POST /auth/login
```
Request:
{
  "email": "agent@carboncraft.in",
  "password": "secure_password"
}

Response (200 OK):
{
  "agent": {
    "id": "uuid",
    "email": "agent@carboncraft.in",
    "name": "John Doe",
    "role": "AGENT",
    "is_active": true,
    "is_online": true
  }
}
+ Set-Cookie: carboncraft_token=<jwt>; HttpOnly; Secure; SameSite=Strict

Errors:
401: { "detail": "Invalid credentials" }
403: { "detail": "Account locked. Try again in 15 minutes." }
```

#### POST /auth/logout
```
Request: (empty, cookie-based)

Response (200 OK):
{ "message": "Logged out successfully" }
+ Clear-Cookie: carboncraft_token
```

#### POST /auth/refresh
```
Request: (cookie-based)

Response (200 OK):
{
  "agent": { ... }  // Same as login
}
+ Set-Cookie: carboncraft_token=<new_jwt>

Errors:
401: { "detail": "Invalid or expired token" }
```

### C.2 Conversation Endpoints

#### GET /admin/conversations
```
Query Parameters:
  - page: int (default: 1)
  - limit: int (default: 50, max: 100)
  - status: string[] (UNREAD, WAITING, AI_HANDLING, ESCALATED, CLOSED)
  - channel: string[] (WHATSAPP, INSTAGRAM)
  - assigned_to_me: bool
  - unassigned_only: bool
  - ai_enabled: bool
  - needs_attention: bool
  - tags: string[]
  - search: string (customer name/phone)
  - sort_by: string (LAST_ACTIVITY, CREATED_AT, LEAD_SCORE)
  - sort_order: string (asc, desc)

Response (200 OK):
{
  "items": [
    {
      "id": "uuid",
      "customer": {
        "id": "uuid",
        "phone": "8149804558",
        "name": "Rahul Sharma",
        "lead_score": 75
      },
      "status": "AI_HANDLING",
      "channel": "WHATSAPP",
      "ai_handled": true,
      "assigned_to": null,
      "needs_attention": false,
      "last_message": {
        "content": "Thanks, I'll share my card...",
        "sender_type": "CUSTOMER",
        "created_at": "2026-01-19T10:30:00Z"
      },
      "last_customer_message_at": "2026-01-19T10:30:00Z",
      "tags": ["interested", "matte_black"],
      "created_at": "2026-01-19T10:00:00Z"
    }
  ],
  "total": 1523,
  "page": 1,
  "limit": 50,
  "pages": 31
}
```

#### GET /admin/conversations/{id}
```
Response (200 OK):
{
  "id": "uuid",
  "customer": {
    "id": "uuid",
    "phone": "8149804558",
    "name": "Rahul Sharma",
    "email": null,
    "lead_score": 75,
    "lead_status": "HOT_LEAD",
    "preferred_language": "hinglish",
    "total_orders": 0,
    "total_spent": 0,
    "created_at": "2026-01-19T10:00:00Z"
  },
  "status": "AI_HANDLING",
  "channel": "WHATSAPP",
  "ai_handled": true,
  "assigned_to": null,
  "needs_attention": false,
  "tags": ["interested"],
  "message_count": 15,
  "last_customer_message_at": "2026-01-19T10:30:00Z",
  "last_agent_reply_at": null,
  "last_ai_reply_at": "2026-01-19T10:31:00Z",
  "started_at": "2026-01-19T10:00:00Z",
  "rolling_summary": "Customer interested in Matte Black card...",
  "lock": null  // or { "locked_by": "uuid", "locked_by_name": "John", "expires_at": "..." }
}

Errors:
404: { "detail": "Conversation not found" }
```

#### GET /admin/conversations/{id}/messages
```
Query Parameters:
  - page: int (default: 1)
  - limit: int (default: 100)

Response (200 OK):
{
  "items": [
    {
      "id": "uuid",
      "content": "Hi, I want a metal card",
      "sender_type": "CUSTOMER",
      "message_type": "TEXT",
      "media_url": null,
      "reply_to_message_id": null,
      "created_at": "2026-01-19T10:00:00Z",
      "delivered_at": null,
      "read_at": null
    },
    {
      "id": "uuid",
      "content": "Namaste! Welcome to CarbonCraft...",
      "sender_type": "AI",
      "message_type": "TEXT",
      "media_url": null,
      "reply_to_message_id": null,
      "created_at": "2026-01-19T10:00:05Z"
    }
  ],
  "total": 15,
  "page": 1
}
```

#### POST /admin/conversations/{id}/messages
```
Request:
{
  "content": "Your order is confirmed! We'll send photos soon.",
  "reply_to_message_id": null  // Optional: UUID of message being replied to
}

Response (201 Created):
{
  "id": "uuid",
  "content": "Your order is confirmed!...",
  "sender_type": "AGENT",
  "message_type": "TEXT",
  "created_at": "2026-01-19T11:00:00Z",
  "whatsapp_message_id": "wamid.xxx"
}

Errors:
400: { "detail": "Content is required" }
409: { "detail": "Conversation is locked by John Doe. Expires in 45 seconds." }
500: { "detail": "Failed to send WhatsApp message" }
```

#### POST /admin/conversations/{id}/assign
```
Request:
{
  "agent_id": "uuid"  // Agent to assign to
}

Response (200 OK):
{
  "message": "Conversation assigned successfully",
  "assigned_to": {
    "id": "uuid",
    "name": "John Doe"
  }
}

Errors:
404: { "detail": "Agent not found" }
409: { "detail": "Already assigned to another agent" }
```

#### POST /admin/conversations/{id}/unassign
```
Request: (empty)

Response (200 OK):
{
  "message": "Conversation unassigned"
}
```

#### PATCH /admin/conversations/{id}/ai
```
Request:
{
  "ai_enabled": true  // or false
}

Response (200 OK):
{
  "id": "uuid",
  "ai_handled": true,
  "status": "AI_HANDLING"
}
```

#### PATCH /admin/conversations/{id}/tags
```
Request:
{
  "tags": ["interested", "matte_black", "price_objection"]
}

Response (200 OK):
{
  "id": "uuid",
  "tags": ["interested", "matte_black", "price_objection"]
}
```

### C.3 Counts & Filters

#### GET /admin/conversations/counts
```
Response (200 OK):
{
  "all": 1523,
  "my": 45,
  "unassigned": 120,
  "active": 85,
  "waiting": 35,
  "ai_handling": 200,
  "escalated": 15,
  "unread": 50,
  "tag_counts": {
    "interested": 340,
    "matte_black": 180,
    "price_objection": 90
  }
}
```

### C.4 Agent Endpoints

#### GET /admin/agents
```
Response (200 OK):
{
  "items": [
    {
      "id": "uuid",
      "name": "John Doe",
      "email": "john@carboncraft.in",
      "role": "AGENT",
      "is_active": true,
      "is_online": true,
      "conversations_handled": 1250,
      "avg_response_time_seconds": 45,
      "current_satisfaction_score": 4.8
    }
  ]
}
```

### C.5 Settings Endpoints

#### GET /admin/settings
```
Response (200 OK):
{
  "ai_enabled": true,
  "ai_temperature": 0.5,
  "ai_model": "sarvam_think",
  "escalation_keywords": ["human", "refund", "complaint", "angry"],
  "max_context_messages": 5,
  "updated_at": "2026-01-15T10:00:00Z"
}
```

#### PATCH /admin/settings
```
Request:
{
  "ai_enabled": false,
  "escalation_keywords": ["human", "refund", "complaint"]
}

Response (200 OK):
{
  "ai_enabled": false,
  "escalation_keywords": ["human", "refund", "complaint"],
  "updated_at": "2026-01-19T11:00:00Z"
}

Errors:
403: { "detail": "Admin access required" }
```

### C.6 WebSocket Protocol

#### Connection
```
URL: wss://api-test.carboncraft.in/ws
Auth: Cookie-based (carboncraft_token)

Connection Message (server → client):
{
  "type": "connection_established",
  "data": {
    "agent_id": "uuid",
    "agent_name": "John Doe",
    "connection_id": "uuid",
    "message": "Connected to CarbonCraft WebSocket"
  }
}
```

#### Events (server → client)

```json
// New Message
{
  "type": "new_message",
  "data": {
    "message_id": "uuid",
    "conversation_id": "uuid",
    "customer_id": "uuid",
    "content": "Message text",
    "message_type": "TEXT",
    "direction": "inbound",
    "sender_name": "Rahul Sharma",
    "media_url": null,
    "created_at": "2026-01-19T10:30:00Z",
    "is_ai_generated": false
  }
}

// Conversation Update
{
  "type": "conversation_update",
  "data": {
    "conversation_id": "uuid",
    "status": "ESCALATED",
    "assigned_to_id": null,
    "assigned_to_name": null,
    "ai_enabled": false,
    "needs_attention": true,
    "tags": ["escalated"],
    "update_type": "status_change"
  }
}

// Typing Indicator
{
  "type": "typing_indicator",
  "data": {
    "conversation_id": "uuid",
    "agent_id": "uuid",
    "agent_name": "John Doe",
    "is_typing": true
  }
}

// Lock Status
{
  "type": "lock_status",
  "data": {
    "conversation_id": "uuid",
    "is_locked": true,
    "locked_by_id": "uuid",
    "locked_by_name": "John Doe",
    "lock_type": "RESPONDING",
    "expires_at": "2026-01-19T10:32:00Z"
  }
}

// Heartbeat
{
  "type": "heartbeat",
  "data": {
    "status": "alive"
  }
}
```

### C.7 Webhook Endpoints

#### GET /api/webhooks/whatsapp
```
Query Parameters (from Meta):
  - hub.mode: "subscribe"
  - hub.challenge: string
  - hub.verify_token: string

Response (200 OK):
  hub.challenge (plain text)

Errors:
403: "Forbidden" (token mismatch)
```

#### POST /api/webhooks/whatsapp
```
Request (from Meta Cloud API):
{
  "object": "whatsapp_business_account",
  "entry": [{
    "id": "WHATSAPP_BUSINESS_ACCOUNT_ID",
    "changes": [{
      "value": {
        "messaging_product": "whatsapp",
        "metadata": {
          "display_phone_number": "919876543210",
          "phone_number_id": "PHONE_NUMBER_ID"
        },
        "contacts": [{
          "profile": { "name": "Customer Name" },
          "wa_id": "918149804558"
        }],
        "messages": [{
          "id": "wamid.xxx",
          "from": "918149804558",
          "timestamp": "1705665000",
          "type": "text",
          "text": { "body": "Hi, I want a metal card" }
        }]
      },
      "field": "messages"
    }]
  }]
}

Response (200 OK):
{ "status": "ok" }
```

### C.8 Error Response Format

All errors follow this format:
```json
{
  "detail": "Human-readable error message",
  "error_code": "OPTIONAL_ERROR_CODE",
  "field_errors": {  // For validation errors
    "email": ["Invalid email format"],
    "password": ["Must be at least 8 characters"]
  }
}

HTTP Status Codes:
- 400: Bad Request (validation error)
- 401: Unauthorized (not logged in)
- 403: Forbidden (insufficient permissions)
- 404: Not Found
- 409: Conflict (lock, duplicate, etc.)
- 422: Unprocessable Entity (Pydantic validation)
- 429: Too Many Requests (rate limited)
- 500: Internal Server Error
```

---

**END OF AUDIT DOCUMENT**

*This audit is designed to be consumed by AI tools for further analysis and improvement recommendations. All file paths, line numbers, and technical details are accurate as of the audit date.*

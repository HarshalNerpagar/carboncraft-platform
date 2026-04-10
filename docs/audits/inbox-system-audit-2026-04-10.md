# CarbonCraft Inbox System Audit

**Date:** 2026-04-10
**Scope:** Full dashboard Inbox system + all wired backend services
**Context:** AI is disabled, system is human-agent-only. 6+ agents actively handling customers daily.

---

## Architecture Overview

The Inbox is a **4-panel responsive layout**:
```
FilterSidebar (w-56) -> ConversationList (w-80) -> ChatPanel (flex-1) -> CustomerPanel (w-72)
```

**Tech Stack:** React 19 + TypeScript + Vite + Tailwind CSS + React Query + WebSocket

**State Management:** `InboxContext` provider with ~30 state values, React Query for server state, WebSocket for real-time.

**Component Tree:**
```
Inbox (Provider wrapper)
  -> InboxProvider (Context + State)
        -> InboxContent (Main layout orchestrator)
              |-- FilterSidebar (Desktop: fixed left, Mobile: bottom sheet)
              |   -> FilterButton (memoized)
              |
              |-- ConversationList (Desktop: fixed center-left, Mobile: full screen)
              |   -> ConversationItem (virtualized, memoized)
              |
              |-- ChatPanel (Desktop: flex-1 center, Mobile: full screen)
              |   |-- ChatHeader (memoized)
              |   |-- MessageList (memoized)
              |   |   -> MessageBubble (memoized, supports media types)
              |   -> MessageInput (memoized)
              |       -> File upload + AI suggestions display
              |
              -> CustomerPanel (Desktop: fixed right, Mobile: bottom sheet)
                  -> CustomerPanelContent (memoized)
                      |-- CustomerInfo (memoized)
                      |-- TagsManager (memoized, API-backed tags)
                      |-- QuickActions (memoized)
                      -> AISettings (memoized, toggle switch)

        Modals (overlays):
        |-- TransferModal
        |-- CreateOrderModal
        -> ShortcutsHelp
```

**File Structure:**
```
dashboard/src/pages/Inbox/
|-- index.tsx                     # Main page with responsive layout logic
|-- types.ts                      # Centralized type definitions
|-- contexts/
|   -> InboxContext.tsx            # Context provider + hooks
-> components/
    |-- FilterSidebar/
    |   -> index.tsx
    |-- ConversationList/
    |   -> index.tsx
    |-- ChatPanel/
    |   |-- index.tsx
    |   |-- ChatHeader.tsx
    |   |-- MessageList.tsx
    |   |-- MessageInput.tsx
    |   |-- QuickReplies.tsx
    |   |-- SentimentIndicator.tsx
    |   -> MessageInput/
    |       -> index.tsx           # Alternate implementation (duplicate)
    -> CustomerPanel/
        |-- index.tsx
        |-- CustomerInfo.tsx
        |-- TagsManager.tsx
        |-- QuickActions.tsx
        |-- QuickRepliesModal.tsx
        -> AISettings.tsx
```

---

## What's Working Well

| Area | Details |
|------|---------|
| **Component architecture** | Clean separation, proper memoization, lazy loading, virtualized conversation list |
| **Conversation API** | 25+ endpoints covering list, filter, assign, transfer, tags, locks, media |
| **Conversation locking** | Fully implemented with TYPING/RESPONDING/EDITING lock types + auto-expiry |
| **Tag system** | Database-backed, emoji + color support, full CRUD, works end-to-end |
| **Quick Replies** | 8 categories, API-backed, modal picker inserts into composer |
| **Create Order** | 5-step wizard, links order to conversation, fully functional |
| **Search** | Server-side, 300ms debounced, searches name + phone |
| **Pagination** | Infinite scroll with virtualization (50/page) |
| **Deduplication** | 4-layer system (Redis + DB + content hash + content match) |
| **Media handling** | Downloads immediately from WhatsApp, stores locally, signed URLs for access |
| **Auth** | HTTP-only cookies, secure, proper refresh flow |
| **Optimistic mutations** | Instant UI feedback for send, assign, tag, AI toggle |
| **Agent performance metrics** | Comprehensive daily snapshots, targets, ratings |
| **Responsive design** | Full mobile support with bottom sheets and touch targets |

---

## CRITICAL Issues

### C1. WebSocket Subscriptions Never Initiated
**Impact:** Real-time messages delayed ~30 seconds

The `WebSocketContext` has `subscribe(conversationId)` but ChatPanel never calls it. Messages only arrive via React Query's 30s staleTime refetch, not real-time WebSocket push. This is the single biggest UX problem -- agents don't see new messages instantly.

**Files:**
- `dashboard/src/pages/Inbox/components/ChatPanel/index.tsx` (missing subscribe call)
- `dashboard/src/contexts/WebSocketContext.tsx` (subscribe method exists, unused)

**Root Cause:** Integration between ChatPanel and WebSocketContext was never wired up.

**Fix:** Call `subscribe()` when conversation is selected, `unsubscribe()` on deselect.

---

### C2. AI + Agent Race Condition
**Impact:** Customer receives duplicate messages

No synchronization between AI auto-response and agent manual response. Conversation lock service exists but is NOT integrated into the message send path or AI response path. If AI is processing while agent sends, customer gets two messages.

**Files:**
- `backend/app/api/webhooks/whatsapp.py` (lines 470-536, AI response triggering)
- `backend/app/services/conversation_lock_service.py` (lock service exists but unused in message flow)
- `backend/app/api/admin/conversations.py` (send message endpoint, no lock check)

**Root Cause:** Lock service was built but never integrated into the critical paths.

**Fix:** Acquire lock before AI response, check lock before sending from either path.

---

### C3. 4,318 Conversations Stuck in "AI Handling"
**Impact:** Conversations invisible to agents in wrong filter

Conversations created before AI was disabled retain `ai_handled=True` and `status=AI_HANDLING`. No migration ran when AI was disabled. No bulk migration endpoint exists.

**Files:**
- `backend/app/api/admin/conversations.py` (lines 156-210, counts query uses `status == AI_HANDLING OR ai_handled == True`)
- `backend/app/services/whatsapp_service.py` (lines 173-205, initial status logic)

**Root Cause:** No migration logic when global AI setting changes. Old conversations retain stale state.

**Fix:** Create migration endpoint + run bulk update. Change counts query to not use OR condition.

---

### C4. Only First Page of Messages Loaded
**Impact:** Agents can't see older messages in long conversations

`page=1` is hardcoded in message fetch. No "load more" or pagination for messages. Large conversations truncated to ~50 messages.

**Files:**
- `dashboard/src/hooks/useApi.ts` -- `useConversationMessages()` hardcodes page=1
- Backend supports pagination (`page_size=500, max=1000`) but frontend doesn't use it

**Root Cause:** Message pagination was never implemented on the frontend.

**Fix:** Implement infinite scroll or "Load Older" button for messages.

---

### C5. WebSocket Broadcasts to ALL Agents (No Subscription Filtering)
**Impact:** Privacy leak + unnecessary bandwidth

Backend uses `broadcast_to_all()` instead of `send_to_conversation_subscribers()`. Every agent receives every message from every conversation. The subscription infrastructure exists but is unused.

**Files:**
- `backend/app/api/webhooks/whatsapp.py:423` (uses `broadcast_to_all`)
- `backend/app/websocket/manager.py` (`send_to_conversation_subscribers()` exists but unused)

**Root Cause:** Subscription-based delivery was built but broadcast path was never updated to use it.

**Fix:** Use `send_to_conversation_subscribers()` + always broadcast to conversation list updates separately.

---

## HIGH Priority Issues

### H1. Assigned Conversations Orphaned When Agent Goes Offline
Agent logout releases locks but conversations stay assigned. They don't return to the unassigned pool. Other agents can't pick them up without admin intervention.

**Files:**
- `backend/app/services/conversation_lock_service.py` (releases locks only, not assignments)
- `backend/app/api/auth.py` (logout handler)

---

### H2. "Human Handling" Filter Has a Gap
Logic: `ai_handled=FALSE AND assigned_to_id IS NOT NULL`. Conversations with AI disabled + unassigned fall through -- they appear in neither "AI Handling" nor "Human Handling."

**Files:**
- `backend/app/api/admin/conversations.py` (lines 189-194, human_handling count)
- `dashboard/src/pages/Inbox/contexts/InboxContext.tsx` (lines 231-232, client-side filter)

---

### H3. Three-Dot Menu Non-Functional
Button exists in ChatHeader but has no onClick handler, no dropdown menu. Missing: mark resolved, archive, export chat.

**File:** `dashboard/src/pages/Inbox/components/ChatPanel/ChatHeader.tsx`

---

### H4. No Message Status Tracking (Sent/Delivered/Read)
`delivered_at` and `read_at` fields exist in DB model but WhatsApp status webhooks aren't processed to update them. No delivery/read indicators in UI.

**Files:**
- `backend/app/models/message.py` (fields exist)
- `backend/app/api/webhooks/whatsapp.py` (status updates not processed)
- `dashboard/src/pages/Inbox/components/ChatPanel/MessageList.tsx` (no status UI)

---

### H5. `needs_attention` Flag Never Auto-Cleared
Once set, it stays forever. Conversations pile up in "Needs Escalation" with no timeout or auto-resolution.

**Files:**
- `backend/app/api/webhooks/whatsapp.py` (sets flag)
- No cleanup logic anywhere

---

### H6. No Typing Indicator UI
Backend broadcasts `TypingIndicatorEvent`, frontend receives it but does nothing (`break;` with comment).

**Files:**
- `backend/app/websocket/events.py` (event defined)
- `dashboard/src/contexts/WebSocketContext.tsx` (lines 205-207, event ignored)

---

### H7. Stale WebSocket Connection Cleanup Never Runs
`cleanup_stale_connections()` is defined in WebSocket manager but never called -- no startup hook, no background task. Dead connections accumulate.

**File:** `backend/app/websocket/manager.py` (lines 436-464)

---

### H8. No Permission Checks on WebSocket Subscriptions
Any agent can subscribe to any conversation -- no check on assignment or admin status.

**File:** `backend/app/websocket/routes.py` (lines 151-168)

---

## MEDIUM Priority Issues

| # | Issue | File(s) |
|---|-------|---------|
| M1 | Filter interaction UX: selecting assignment filter resets status filter | `InboxContext.tsx` |
| M2 | Tag counts inaccurate: calculated client-side from loaded ~50 conversations | `InboxContext.tsx` lines 199-217 |
| M3 | Team Inbox hardcoded: shows static "Sales Assistant: Active" | `FilterSidebar/index.tsx` lines 209-222 |
| M4 | Team members hardcoded: static Rohit/Anita/Karan array | `types.ts` lines 174-179 |
| M5 | No file upload progress: generic "Uploading file..." overlay | `ChatPanel/index.tsx` |
| M6 | No optimistic message send: message doesn't appear until server confirms | `ChatPanel/index.tsx` |
| M7 | 4 keyboard shortcuts unimplemented: Toggle AI, Mark Resolved, Mark Unread, Command Palette | `Inbox/index.tsx` lines 141-179 |
| M8 | No customer notes/annotations | Missing feature |
| M9 | No conversation audit trail: no history of status/assignment changes | Missing feature |
| M10 | No bulk operations: can't select multiple conversations | Missing feature |
| M11 | Duplicate MessageInput implementations: file + folder versions | `ChatPanel/MessageInput.tsx` + `ChatPanel/MessageInput/index.tsx` |
| M12 | No auto-assignment/routing: all manual, no round-robin | Missing feature |
| M13 | Large context dependency array: ~30 deps in useMemo | `InboxContext.tsx` lines 367-401 |
| M14 | MessageList not virtualized: react-virtual configured but unused in render | `MessageList.tsx` |
| M15 | No error boundaries: component crash takes down entire inbox | `Inbox/index.tsx` |

---

## Status System Diagnosis

### Current Status Enum
```python
class ConversationStatus(str, enum.Enum):
    UNREAD = "unread"           # New message, not seen by agent
    WAITING = "waiting"         # Needs agent attention
    AI_HANDLING = "ai_handling" # AI is handling (MEANINGLESS when AI disabled)
    ACTIVE = "active"           # Agent actively handling
    CLOSED = "closed"           # Resolved
    ESCALATED = "escalated"     # Needs human intervention
```

### Problems for Human-Only Workflow
- `AI_HANDLING` is meaningless when AI is off
- `ai_handled` boolean + `status` field = redundant state
- Frontend "waiting" maps to backend "ESCALATED" (confusing naming)
- `WAITING` status only set when AI is disabled -- should be default
- No `NEEDS_ASSIGNMENT` or `IN_PROGRESS` states for agent workflow

### Current Filter Counts (from screenshot)
- All: 9,745
- AI Handling: 4,318 (mostly stuck/legacy conversations)
- Human Handling: 1,900 (only assigned + ai_handled=false)
- Needs Escalation: 541 (needs_attention flag never cleared)
- My Chats: 1
- Unassigned: 7,832

---

## Data Flow

### Inbound Message Flow
```
Customer sends WhatsApp message
  -> Meta Webhook -> POST /whatsapp
  -> Parse & Validate
  -> Reaction? -> Yes -> reaction_service.process_reaction() -> broadcast -> DONE
  -> Media? -> Yes -> download from WhatsApp -> save local (/uploads/)
  -> Deduplication Check (Redis + DB + content hash + content match)
  -> Get/Create Customer (normalize phone to 10-digit)
  -> Get/Create Conversation (reopen if closed)
  -> Update conversation tracking (last_customer_message_at, status)
  -> Save Message (COMMIT before broadcast)
  -> Register in dedup cache
  -> WebSocket Broadcast (to ALL agents -- no filtering)
  -> Lead Scoring (async, non-fatal)
  -> AI Response (if enabled, batched or immediate, async background)
```

### Outbound Message Flow
```
Agent types message -> Ctrl+Enter
  -> POST /conversations/{id}/messages
  -> Validate conversation exists
  -> Format phone with 91 prefix
  -> Send via WhatsApp API (send_text_message)
  -> Save to DB (sender_type=AGENT)
  -> Update conversation (last_agent_reply_at, status=ACTIVE, needs_attention=False)
  -> COMMIT
  -> WebSocket Broadcast (NewMessageEvent)
  -> Return message details
```

### Real-Time Flow (BROKEN)
```
WebSocket connect -> cookie auth -> heartbeat 25s
  -> subscribe() NEVER CALLED by ChatPanel
  -> Messages arrive via React Query 30s stale refetch instead
  -> Events handled: new_message, message_reaction, conversation_update,
     typing_indicator (ignored), lock_status, agent_presence
```

---

## Backend API Endpoints (Inbox-Related)

### Conversation CRUD
| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/conversations` | List with filters, pagination, search |
| GET | `/conversations/{id}` | Single conversation with customer |
| GET | `/conversations/{id}/messages` | Paginated messages |
| POST | `/conversations/{id}/messages` | Send text message |
| POST | `/conversations/{id}/upload` | Send media file |
| PATCH | `/conversations/{id}` | Update status/AI toggle |
| GET | `/conversations/counts` | Sidebar badge counts |
| POST | `/conversations/filter` | Advanced filtering |
| GET | `/conversations/filter/counts` | Filter option counts |

### Assignment
| Method | Endpoint | Purpose |
|--------|----------|---------|
| POST | `/conversations/{id}/assign` | Assign to agent |
| POST | `/conversations/{id}/unassign` | Return to pool |
| POST | `/conversations/{id}/transfer` | Transfer between agents |
| GET | `/conversations/agent/my-conversations` | My assigned |
| GET | `/conversations/agent/unassigned` | Unassigned pool |

### Tags
| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/conversations/tags/options` | Available tags |
| PUT | `/conversations/{id}/tags` | Update all tags |
| POST | `/conversations/{id}/tags/add` | Add single tag |
| DELETE | `/conversations/{id}/tags/{tag}` | Remove tag |

### Locks
| Method | Endpoint | Purpose |
|--------|----------|---------|
| POST | `/conversations/locks/{id}/acquire` | Get lock |
| DELETE | `/conversations/locks/{id}/release` | Release lock |
| POST | `/conversations/locks/{id}/extend` | Heartbeat |
| GET | `/conversations/locks/{id}/status` | Check status |
| GET | `/conversations/locks/bulk-status` | Batch check |

### Media
| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/conversations/{id}/media-urls` | Batch signed URLs |
| GET | `/conversations/media/{message_id}` | Download media |

---

## Customer Panel Features

| Feature | Status | Notes |
|---------|--------|-------|
| Name/Phone display | Working | Read-only |
| Lead Status badge | Working | 4 color states (new_lead, qualified, engaged, other) |
| Lead Score progress | Working | Read-only, 0-100% |
| Tag Management | Fully Working | Add/remove, emoji, colors, database-backed |
| Message Count | Working | Read-only |
| Channel Display | Working | WhatsApp/Instagram |
| Create Order | Fully Working | 5-step wizard |
| Quick Replies | Fully Working | 8 categories, API-backed |
| Mark as Hot Lead | Working | Changes lead_status |
| AI Auto-Reply Toggle | Working | On/off switch per conversation |
| Customer Notes | NOT IMPLEMENTED | Missing feature entirely |
| Lead Score Adjustment | NOT IN PANEL | Available in separate admin scoring page only |

---

## Key Files Reference

| Purpose | Path |
|---------|------|
| Inbox page + layout | `dashboard/src/pages/Inbox/index.tsx` |
| State management | `dashboard/src/pages/Inbox/contexts/InboxContext.tsx` |
| Filter sidebar | `dashboard/src/pages/Inbox/components/FilterSidebar/index.tsx` |
| Conversation list | `dashboard/src/pages/Inbox/components/ConversationList/index.tsx` |
| Chat panel | `dashboard/src/pages/Inbox/components/ChatPanel/index.tsx` |
| Chat header | `dashboard/src/pages/Inbox/components/ChatPanel/ChatHeader.tsx` |
| Message list | `dashboard/src/pages/Inbox/components/ChatPanel/MessageList.tsx` |
| Message input | `dashboard/src/pages/Inbox/components/ChatPanel/MessageInput.tsx` |
| Customer panel | `dashboard/src/pages/Inbox/components/CustomerPanel/index.tsx` |
| Customer info | `dashboard/src/pages/Inbox/components/CustomerPanel/CustomerInfo.tsx` |
| Tags manager | `dashboard/src/pages/Inbox/components/CustomerPanel/TagsManager.tsx` |
| Quick actions | `dashboard/src/pages/Inbox/components/CustomerPanel/QuickActions.tsx` |
| AI settings | `dashboard/src/pages/Inbox/components/CustomerPanel/AISettings.tsx` |
| WebSocket context | `dashboard/src/contexts/WebSocketContext.tsx` |
| Auth context | `dashboard/src/contexts/AuthContext.tsx` |
| API hooks | `dashboard/src/hooks/useApi.ts` |
| Conversation filters hook | `dashboard/src/hooks/useConversationFilters.ts` |
| Conversation lock hook | `dashboard/src/hooks/useConversationLock.ts` |
| Optimistic mutations | `dashboard/src/hooks/useOptimisticMutations.ts` |
| API service | `dashboard/src/services/api.ts` |
| Dashboard config | `dashboard/src/config.ts` |
| Types | `dashboard/src/pages/Inbox/types.ts` |
| WhatsApp webhook | `backend/app/api/webhooks/whatsapp.py` |
| Conversation endpoints | `backend/app/api/admin/conversations.py` |
| WhatsApp service | `backend/app/services/whatsapp_service.py` |
| Conversation model | `backend/app/models/conversation.py` |
| Message model | `backend/app/models/message.py` |
| Agent model | `backend/app/models/agent.py` |
| Lock model | `backend/app/models/conversation_lock.py` |
| Lock service | `backend/app/services/conversation_lock_service.py` |
| Dedup service | `backend/app/services/deduplication_service.py` |
| WebSocket manager | `backend/app/websocket/manager.py` |
| WebSocket routes | `backend/app/websocket/routes.py` |
| WebSocket events | `backend/app/websocket/events.py` |
| Settings service | `backend/app/services/settings_service.py` |
| WhatsApp client | `backend/app/integrations/whatsapp_client.py` |

---

## Summary Statistics

- **Total Issues Found:** 28
- **Critical:** 5 (WebSocket not connected, AI race condition, stuck conversations, no message pagination, broadcast-to-all)
- **High:** 8 (orphaned assignments, filter gap, non-functional menu, no message status, stale flags, no typing UI, stale connections, no permission checks)
- **Medium:** 15 (filter UX, hardcoded data, missing features, code quality)
- **Working Well:** 14 areas confirmed solid

---

*Audit conducted 2026-04-10. All findings based on current codebase state on branch `cleanup/remove-dead-code`.*

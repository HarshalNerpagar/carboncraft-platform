# CarbonCraft Inbox - Critical Fixes Implementation Plans

**Date:** 2026-04-10
**Scope:** All critical (C1-C5) and high-priority (H1-H3, H5, H7-H8) fixes
**Approach:** Direct production fixes with Git traceability as safety net

---

## Fix Execution Order (Recommended)

The fixes have dependencies. This is the optimal execution sequence:

### Wave 1: Foundation (No dependencies, safe to deploy independently)
1. **C3: Stuck AI Conversations** — Data migration + query fixes
2. **H5: needs_attention Cleanup** — Clear stuck flags + add auto-clear logic
3. **H7+H8: WebSocket Cleanup + Permissions** — Background task + security fix

### Wave 2: Core Real-Time (Depends on Wave 1 for clean data)
4. **C1: WebSocket Subscriptions** — Wire subscribe/unsubscribe + fix query key mismatch
5. **C5: Dual Broadcast** — Switch from broadcast_to_all to subscription-based delivery

### Wave 3: Message Experience
6. **C4: Message Pagination** — Load older messages with reverse infinite scroll
7. **H3: Three-Dot Menu** — Mark Resolved, Mark Unread, keyboard shortcuts

### Wave 4: Agent Workflow
8. **C2: AI Race Condition** — Lock integration into send paths
9. **H1: Orphaned Assignments** — Grace-period unassignment on disconnect
10. **H2: Filter Gap** — Fix Human Handling filter + context-aware labels

---

## C1: WebSocket Subscriptions Fix

### Problem
ChatPanel never calls `subscribe(conversationId)`. Messages delayed ~30 seconds.

### Root Cause (TWO bugs)
1. ChatPanel doesn't import or use `useWebSocketContext()` — never subscribes
2. Query key mismatch: WebSocket invalidates `['conversations']` but Inbox uses `['infinite-conversations']`

### Implementation Steps

**Step 1.1: Fix query key mismatch (deploy first, immediate improvement)**

File: `dashboard/src/contexts/WebSocketContext.tsx`

In the `handleMessage` callback, after NEW_MESSAGE and CONVERSATION_UPDATE cases, add:
```typescript
queryClient.invalidateQueries({ queryKey: ['infinite-conversations'] });
queryClient.invalidateQueries({ queryKey: ['conversation-counts'] });
```

**Step 1.2: Add subscribe/unsubscribe to ChatPanel**

File: `dashboard/src/pages/Inbox/components/ChatPanel/index.tsx`

- Import `useWebSocketContext` from `../../../../contexts/WebSocketContext`
- Add `useRef` to React imports
- Add useEffect after line 49:
```typescript
const { subscribe, unsubscribe, isConnected } = useWebSocketContext();
const previousConversationIdRef = useRef<string | null>(null);

useEffect(() => {
  if (previousConversationIdRef.current && previousConversationIdRef.current !== selectedConversationId) {
    unsubscribe(previousConversationIdRef.current);
  }
  if (selectedConversationId && isConnected) {
    subscribe(selectedConversationId);
  }
  previousConversationIdRef.current = selectedConversationId;
  return () => {
    if (selectedConversationId) unsubscribe(selectedConversationId);
  };
}, [selectedConversationId, isConnected, subscribe, unsubscribe]);
```

**Step 1.3: Add reconnection recovery**

File: `dashboard/src/contexts/WebSocketContext.tsx`

In `ws.onopen` handler, after re-subscribing, add:
```typescript
subscribedConversations.forEach(convId => {
  queryClient.invalidateQueries({ queryKey: ['conversation', convId, 'messages'] });
});
```

### Files Changed
- `dashboard/src/pages/Inbox/components/ChatPanel/index.tsx`
- `dashboard/src/contexts/WebSocketContext.tsx`

---

## C2: AI + Agent Race Condition Fix

### Problem
No synchronization between AI auto-response and human agent response. Customer can get duplicate messages.

### Root Cause
Lock service exists but is NOT integrated into message send paths or AI response paths.

### Implementation Steps

**Phase 1: Backend lock checks (P0 — prevents race condition)**

Step 2.1: Internal AI send endpoint — add lock check
File: `backend/app/api/internal/whatsapp.py`
- Before sending, check `conversation_lock_service.get_lock_status(db, conversation_id)`
- If locked by agent, return `suppressed_by_lock` instead of sending

Step 2.2: Agent send endpoint — add lock check + cancel AI batch
File: `backend/app/api/admin/conversations.py`
- In `send_message` (line 872), after conversation validation:
  - Check `can_agent_send_message()` — if locked by another agent, return 409
  - Cancel pending AI batch: `message_batch_service._cleanup_conversation()`
  - After successful send, acquire RESPONDING lock (120s)

Step 2.3: Batch processor worker — add lock check
File: `backend/app/workers/batch_processor_worker.py`
- Before processing batch, check if agent holds lock — if so, drain and discard batch

Step 2.4: Webhook AI trigger — add lock check
File: `backend/app/api/webhooks/whatsapp.py`
- Before queueing to batch service, check lock — skip AI if agent has lock

**Phase 2: Frontend lock integration (P1)**

Step 2.5: Wire `useConversationLock` into ChatPanel
File: `dashboard/src/pages/Inbox/components/ChatPanel/index.tsx`
- Acquire TYPING lock on first keystroke (debounced)
- Check `canSend` before sending
- Show "Agent X is typing..." when another agent holds lock

Step 2.6: Add lock indicator to MessageInput
File: `dashboard/src/pages/Inbox/components/ChatPanel/MessageInput.tsx`
- When `canSend=false`, disable input and show lock holder name

**Phase 3: Lock cleanup on disconnect**

Step 2.7: Release locks when agent's last WebSocket connection drops
File: `backend/app/websocket/routes.py` — in `WebSocketDisconnect` handler:
```python
async with async_session_maker() as db:
    await conversation_lock_service.release_all_agent_locks(db, agent.id)
```

### Files Changed
- `backend/app/api/internal/whatsapp.py`
- `backend/app/api/admin/conversations.py`
- `backend/app/workers/batch_processor_worker.py`
- `backend/app/api/webhooks/whatsapp.py`
- `dashboard/src/pages/Inbox/components/ChatPanel/index.tsx`
- `dashboard/src/pages/Inbox/components/ChatPanel/MessageInput.tsx`
- `backend/app/websocket/routes.py`

---

## C3: Stuck AI Conversations Fix

### Problem
4,318 conversations stuck in AI Handling after AI was disabled. No migration ran.

### Root Cause Chain
1. Settings toggle never migrates existing conversations
2. `ai_handled` boolean never bulk-updated
3. Counts query uses overly broad OR: `status == AI_HANDLING OR ai_handled == True`
4. Human Handling requires `ai_handled == False AND assigned_to_id IS NOT NULL`
5. Unassign endpoint blindly re-enables AI: `conv.ai_handled = True`
6. Conversation reopen doesn't check current AI setting

### Implementation Steps

**Step 3.1: One-time migration script**
File: `backend/scripts/fix_stuck_ai_conversations.py`
- Accepts `--dry-run` and `--confirm` flags
- Logs all modified conversation IDs for rollback
- Updates: `ai_handled=False`, `status=WAITING`, `needs_attention=True` for all non-closed conversations with `ai_handled=True`
- Cleans closed conversations: `ai_handled=False`

**Step 3.2: Settings toggle integration**
File: `backend/app/services/settings_service.py`
- Add `migrate_conversations_for_ai_toggle(db, ai_enabled)` method
- When AI toggled OFF: bulk update `ai_handled=False, status=WAITING, needs_attention=True` for non-closed AI conversations
- When AI toggled ON: update unassigned non-closed conversations to `ai_handled=True, status=AI_HANDLING`
- Call from `update_settings()` when `ai_enabled` value changes

**Step 3.3: Fix counts query**
File: `backend/app/api/admin/conversations.py` (lines 178-197)
```python
# AI Handling: ai_handled == True AND status != CLOSED
# Human Handling: ai_handled == False AND status != CLOSED  (REMOVE assigned_to_id requirement)
```

**Step 3.4: Fix conversation reopening**
File: `backend/app/services/whatsapp_service.py` (lines 261-278)
- When reopening closed conversation, check current global AI setting
- Set `ai_handled` and `status` based on current setting, not stale value

**Step 3.5: Fix unassign endpoint**
File: `backend/app/api/admin/conversations.py` (line 1743)
- Check `settings_service.is_ai_enabled(db)` before setting `ai_handled`
- Only set `ai_handled=True` if AI is actually globally enabled

**Step 3.6: Fix frontend filter**
File: `dashboard/src/pages/Inbox/contexts/InboxContext.tsx` (line 231)
- Change: `return !conv.ai_enabled && conv.status !== 'resolved'` (remove `assigned_to_id` requirement)

### Deploy Sequence
1. Deploy backend changes (Steps 3.2-3.5) — prevents recurrence
2. Run migration script (Step 3.1) with `--dry-run`, verify, then `--confirm`
3. Deploy frontend (Step 3.6)

### Files Changed
- `backend/scripts/fix_stuck_ai_conversations.py` (new)
- `backend/app/services/settings_service.py`
- `backend/app/api/admin/conversations.py`
- `backend/app/services/whatsapp_service.py`
- `dashboard/src/pages/Inbox/contexts/InboxContext.tsx`

---

## C4: Message Pagination Fix

### Problem
Only first page of messages loaded (page=1 hardcoded). Can't see older messages.

### Design Decision
WhatsApp-style reverse infinite scroll: load newest first, scroll up for older.

### Implementation Steps

**Step 4.1: Backend — add `sort_order` parameter**
File: `backend/app/api/admin/conversations.py` (line 780)
- Add `sort_order: str = Query(default="asc", regex="^(asc|desc)$")`
- Reduce default `page_size` from 500 to 50
- When `sort_order=desc`, order by `Message.created_at.desc()` — page 1 = newest

**Step 4.2: Frontend API — update function signature**
File: `dashboard/src/services/api.ts` (line 210)
- Add `pageSize` and `sortOrder` parameters to `getConversationMessages`

**Step 4.3: New infinite hook**
File: `dashboard/src/hooks/useApi.ts`
- Add `useInfiniteConversationMessages` using `useInfiniteQuery`
- `sort_order=desc`, `getNextPageParam` returns next page for older messages
- Same queryKey prefix for WebSocket cache compatibility

**Step 4.4: ChatPanel — wire new hook**
File: `dashboard/src/pages/Inbox/components/ChatPanel/index.tsx`
- Replace `useConversationMessages` with `useInfiniteConversationMessages`
- Flatten and reverse pages for chronological display
- Pass `fetchNextPage`, `hasNextPage`, `isFetchingNextPage` to MessageList

**Step 4.5: MessageList — add "Load Older Messages" button**
File: `dashboard/src/pages/Inbox/components/ChatPanel/MessageList.tsx`
- Add button at TOP of message list
- Fix scroll position preservation when older messages prepend
- Track previous scroll height, restore after DOM update
- Only auto-scroll to bottom on NEW messages if user is near bottom

**Step 4.6: WebSocket — update cache mutation for infinite query structure**
File: `dashboard/src/contexts/WebSocketContext.tsx`
- Update `setQueriesData` to work with `{ pages: [{ items: [...] }] }` structure
- New messages prepend to first page (newest page in desc order)
- Update reaction handler similarly

### Files Changed
- `backend/app/api/admin/conversations.py`
- `dashboard/src/services/api.ts`
- `dashboard/src/hooks/useApi.ts`
- `dashboard/src/pages/Inbox/components/ChatPanel/index.tsx`
- `dashboard/src/pages/Inbox/components/ChatPanel/MessageList.tsx`
- `dashboard/src/contexts/WebSocketContext.tsx`

---

## C5: Broadcast-to-All Fix (Dual Broadcast)

### Problem
Every message broadcast to ALL agents — privacy leak + wasted bandwidth.

### Design
Dual broadcast: full message to subscribers only, lightweight list update to all.

### Implementation Steps

**Step 5.1: New event type**
File: `backend/app/websocket/events.py`
- Add `CONVERSATION_LIST_UPDATE` enum value
- Add `ConversationListUpdateEvent` class with truncated preview (80 chars max)

**Step 5.2: Helper method for dual broadcast**
File: `backend/app/websocket/manager.py`
- Add `broadcast_new_message(conversation_id, full_event, list_event, assigned_agent_id)`
- Sends full event to subscribers + assigned agent
- Sends lightweight list event to all

**Step 5.3: Update 5 call sites**
- `webhooks/whatsapp.py:423` — inbound customer messages → dual broadcast
- `webhooks/whatsapp.py:862` — legacy AI response → dual broadcast
- `internal/whatsapp.py:278` — Claude Agent response → dual broadcast
- `admin/conversations.py:993` — agent messages → dual broadcast
- `webhooks/whatsapp.py:218` — reactions → subscribers only (no list update)
- `admin/conversations.py:1322` — status updates → keep broadcast_to_all (metadata only)

**Step 5.4: Frontend — handle new event**
File: `dashboard/src/contexts/WebSocketContext.tsx`
- Add `CONVERSATION_LIST_UPDATE` case — invalidate list queries only
- Modify `NEW_MESSAGE` case — remove list invalidation (now handled by list update event)

**Step 5.5: Frontend — add subscribe calls (shared with C1)**
File: `dashboard/src/pages/Inbox/components/ChatPanel/index.tsx`
- Same subscribe/unsubscribe logic as C1

### Files Changed
- `backend/app/websocket/events.py`
- `backend/app/websocket/manager.py`
- `backend/app/api/webhooks/whatsapp.py`
- `backend/app/api/internal/whatsapp.py`
- `backend/app/api/admin/conversations.py`
- `dashboard/src/contexts/WebSocketContext.tsx`
- `dashboard/src/pages/Inbox/components/ChatPanel/index.tsx`

---

## H1: Orphaned Assignments Fix

### Problem
Agent logout releases locks but conversations stay assigned. Other agents can't pick them up.

### Design Decision
- **Explicit logout**: Immediately unassign all non-closed conversations
- **WebSocket disconnect**: 5-minute grace period (configurable), then unassign

### Implementation Steps

**Step H1.1: Create ConversationAssignmentService**
File: `backend/app/services/conversation_assignment_service.py` (new)
- `unassign_agent_conversations(db, agent_id, reason)` — bulk UPDATE with RETURNING
- `get_agent_assignment_count(db, agent_id)` — count query
- `broadcast_unassignment_events(conversation_ids)` — WebSocket notification

**Step H1.2: Modify auth_service.logout()**
File: `backend/app/services/auth_service.py`
- After `is_online = False`, call `unassign_agent_conversations(reason="explicit_logout")`
- Also release all locks

**Step H1.3: Grace-period disconnect handler**
File: `backend/app/websocket/manager.py`
- On last connection drop: set Redis key `agent:offline:{agent_id}` with timestamp
- Schedule `asyncio.sleep(300)` task, then check if key still exists
- If still offline: call `unassign_agent_conversations(reason="offline_timeout")`
- On reconnect: delete Redis key (cancels pending unassignment)

**Step H1.4: Add `last_seen_at` to Agent model**
File: `backend/app/models/agent.py` + Alembic migration
- New nullable DateTime field, updated on disconnect/logout

**Step H1.5: Admin visibility endpoint**
File: `backend/app/api/admin/dashboard.py`
- `GET /admin/dashboard/orphaned-conversations` — shows offline agents with assigned counts
- `POST /admin/dashboard/agents/{id}/unassign-all` — manual bulk unassign

### Files Changed/Created
- `backend/app/services/conversation_assignment_service.py` (new)
- `backend/app/services/auth_service.py`
- `backend/app/websocket/manager.py`
- `backend/app/models/agent.py`
- `backend/app/api/admin/dashboard.py`
- New Alembic migration

---

## H2: Human Handling Filter Gap Fix

### Problem
Conversations with AI disabled + unassigned appear in neither AI Handling nor Human Handling.

### Implementation Steps

**Step H2.1: Fix backend counts query**
File: `backend/app/api/admin/conversations.py` (lines 185-189)
- Change: `ai_handled == False AND status != CLOSED` (remove `assigned_to_id IS NOT NULL`)
- Add `ai_globally_enabled: bool` to response

**Step H2.2: Fix frontend client-side filter**
File: `dashboard/src/pages/Inbox/contexts/InboxContext.tsx` (line 231)
- Change: `return !conv.ai_enabled` (remove `&& conv.assigned_to_id !== null`)

**Step H2.3: Context-aware sidebar labels**
File: `dashboard/src/pages/Inbox/components/FilterSidebar/index.tsx`
- When AI globally disabled: hide "AI Handling" filter, rename "Human Handling" to "Active Conversations"

**Step H2.4: Make filters combinable**
File: `dashboard/src/pages/Inbox/contexts/InboxContext.tsx`
- Remove mutual exclusion: stop resetting status filter when assignment filter changes

**Step H2.5: Move status filtering server-side (follow-up)**
File: `backend/app/api/admin/conversations.py` (line 218)
- Support virtual filter values: `ai_handling`, `human_handling`, `needs_escalation`

### Files Changed
- `backend/app/api/admin/conversations.py`
- `dashboard/src/services/api.ts`
- `dashboard/src/pages/Inbox/contexts/InboxContext.tsx`
- `dashboard/src/pages/Inbox/components/FilterSidebar/index.tsx`

---

## H3: Three-Dot Menu + Mark Resolved Fix

### Problem
Three-dot menu button exists but has no dropdown or functionality.

### Implementation Steps

**Step H3.1: Backend — extend PATCH endpoint**
File: `backend/app/api/admin/conversations.py`
- Add `needs_attention: Optional[bool]` to `UpdateConversationRequest`

**Step H3.2: New ConversationMenu component**
File: `dashboard/src/pages/Inbox/components/ChatPanel/ConversationMenu.tsx` (new)
- Uses `@headlessui/react` `Menu` component
- Items: Mark Resolved, Reopen, Mark Unread, Transfer to Agent
- Shows keyboard shortcut hints

**Step H3.3: Wire into ChatHeader**
File: `dashboard/src/pages/Inbox/components/ChatPanel/ChatHeader.tsx`
- Replace inert button with `<ConversationMenu>`
- Show on both desktop and mobile

**Step H3.4: Wire mutations in ChatPanel**
File: `dashboard/src/pages/Inbox/components/ChatPanel/index.tsx`
- `handleMarkResolved` — confirm dialog + PATCH status=resolved + navigate to next
- `handleReopen` — PATCH status=active
- `handleMarkUnread` — PATCH needs_attention=true + navigate to next

**Step H3.5: Wire keyboard shortcuts**
File: `dashboard/src/pages/Inbox/index.tsx`
- Replace TODO at line 148-149 (MARK_RESOLVED) with actual mutation
- Replace TODO at line 151-152 (MARK_UNREAD) with actual mutation
- Replace TODO at line 141-142 (TOGGLE_AI) with actual mutation

**Step H3.6: Mobile bottom sheet**
File: `dashboard/src/pages/Inbox/index.tsx`
- Add actions BottomSheet for mobile with same menu items

### Files Changed/Created
- `backend/app/api/admin/conversations.py`
- `dashboard/src/pages/Inbox/components/ChatPanel/ConversationMenu.tsx` (new)
- `dashboard/src/pages/Inbox/components/ChatPanel/ChatHeader.tsx`
- `dashboard/src/pages/Inbox/components/ChatPanel/index.tsx`
- `dashboard/src/pages/Inbox/index.tsx`
- `dashboard/src/hooks/useApi.ts`
- `dashboard/src/services/api.ts`

---

## H5: needs_attention Cleanup Fix

### Problem
Flag set on customer message but never auto-cleared. 541 stuck in escalation queue.

### When to Clear
- Agent sends message (already done)
- Agent assigns conversation (**ADD**)
- Conversation closed/resolved (**ADD**)
- Conversation transferred (**ADD**)
- Agent uploads file (**ADD**)
- AI re-enabled on conversation (**ADD**)
- Conversation unassigned (returned to AI) (**ADD**)

### Implementation Steps

**Step H5.1-H5.6: Add `needs_attention = False` to 6 endpoints**
File: `backend/app/api/admin/conversations.py`
- `assign_conversation` (line 1686)
- `update_conversation` — when closing or re-enabling AI
- `transfer_conversation` (line 1830)
- `upload_and_send_file` (line 1220)
- `unassign_conversation` (line 1744)

**Step H5.7: One-time cleanup migration**
- Clear for CLOSED conversations
- Clear for assigned conversations where agent already replied
- Clear for ai_handled=True conversations

**Step H5.8: Rename filter**
File: `dashboard/src/pages/Inbox/components/FilterSidebar/index.tsx`
- "Needs Escalation" → "Needs Reply"

### Files Changed
- `backend/app/api/admin/conversations.py`
- `dashboard/src/pages/Inbox/components/FilterSidebar/index.tsx`
- New Alembic migration for data cleanup

---

## H7+H8: WebSocket Cleanup + Permission Checks

### H7: Stale Connection Cleanup

**Step H7.1: Add background cleanup task to WebSocketManager**
File: `backend/app/websocket/manager.py`
- Add `start_cleanup_task()`, `stop_cleanup_task()`, `_cleanup_loop()`
- Cleanup interval: 120s, max heartbeat age: 180s
- Enhanced per-connection logging

**Step H7.2: Wire into application lifespan**
File: `backend/app/main.py`
- Add `connection_manager.start_cleanup_task()` to startup
- Add `connection_manager.stop_cleanup_task()` to shutdown

### H8: Permission Checks

**Step H8.1: Create permission check helper**
File: `backend/app/websocket/routes.py`
- `check_conversation_subscribe_permission(agent_id, agent_role, conversation_id, db)`
- Admin/Viewer: always allowed (no DB query)
- Agent assigned: allowed
- Unassigned conversation: allowed (pickup pool)
- Assigned to other agent: denied

**Step H8.2: Modify subscribe handler**
File: `backend/app/websocket/routes.py` (lines 151-167)
- Add permission check before `subscribe_to_conversation()`
- Send `subscribe_denied` response on failure
- Use fresh `async_session_maker()` session (not stale WebSocket session)

**Step H8.3: Frontend handling (optional)**
File: `dashboard/src/contexts/WebSocketContext.tsx`
- Handle `subscribe_denied` event — remove from subscribed set

### Files Changed
- `backend/app/websocket/manager.py`
- `backend/app/main.py`
- `backend/app/websocket/routes.py`
- `dashboard/src/contexts/WebSocketContext.tsx`

---

## Total File Impact Summary

| File | Fixes Touching It |
|------|-------------------|
| `backend/app/api/admin/conversations.py` | C2, C3, C4, H2, H3, H5 |
| `backend/app/api/webhooks/whatsapp.py` | C2, C5 |
| `backend/app/websocket/manager.py` | C5, H1, H7 |
| `backend/app/websocket/routes.py` | C2, H8 |
| `backend/app/websocket/events.py` | C5 |
| `backend/app/main.py` | H7 |
| `backend/app/services/settings_service.py` | C3 |
| `backend/app/services/whatsapp_service.py` | C3 |
| `backend/app/services/auth_service.py` | H1 |
| `backend/app/api/internal/whatsapp.py` | C2, C5 |
| `backend/app/models/agent.py` | H1 |
| `dashboard/src/contexts/WebSocketContext.tsx` | C1, C4, C5, H7, H8 |
| `dashboard/src/pages/Inbox/components/ChatPanel/index.tsx` | C1, C2, C4, C5, H3 |
| `dashboard/src/pages/Inbox/components/ChatPanel/MessageList.tsx` | C4 |
| `dashboard/src/pages/Inbox/components/ChatPanel/ChatHeader.tsx` | H3 |
| `dashboard/src/pages/Inbox/contexts/InboxContext.tsx` | C3, H2 |
| `dashboard/src/pages/Inbox/components/FilterSidebar/index.tsx` | H2, H5 |
| `dashboard/src/pages/Inbox/index.tsx` | H3 |
| `dashboard/src/hooks/useApi.ts` | C4, H3 |
| `dashboard/src/services/api.ts` | C4, H2, H3 |

---

*Plans created 2026-04-10. All based on current codebase at commit 1ccd644.*

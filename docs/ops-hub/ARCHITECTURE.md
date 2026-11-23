# Mira Ops Hub: build architecture (v1, 2026-11-23)

This is the contract every build agent codes against. Background: `mira-ops-plan.html` (the approved plan), `T1` (Telegram
Bot API 10.5 facts), `T2` (backend ops surface, file:line), `T3` (how the team works).

## 0. Founder rulings (23 Nov, after the plan)
- **Approved:** build it. The founder tests first in their own group, then we bring the team in.
- **Full customer phone numbers may appear in team chats.** The team is trusted, mostly family.
- **Card details may appear in team chats.** Show them **on demand** (a "Card details" button, ephemeral or DM to an allowed
  role), never pushed onto every card. That is a UX choice, not secrecy: the cards stay short.
- **UX quality is the top priority.** Frictionless and beautiful for the team. Every frontend gets real design care.

## 1. Principles (non-negotiable)
1. **The DB is the single source of truth.** Telegram, the board and WhatsApp are views and remote controls. A rendered card can
   always be regenerated from the DB.
2. **There is one write path:** `ops.engine.apply(...)`. Telegram buttons, the board, the dashboard status PATCH and Mira's ops brain
   all go through it. It validates (stage machine + role), writes an `ops_order_events` row, updates `orders`, and enqueues
   re-renders and side effects **in the same transaction** (transactional outbox).
3. **Mira proposes, people confirm money.** The LLM only creates `ops_actions` proposals. Execution needs a tap by an allowed
   role, or a deterministic auto-rule (e.g. a payment exactly matched by UTR and amount).
4. **Edit in place, never spam.** One live card per order, per active stage. A stage change edits the old card into a one-line
   "→ moved to 📦 Dispatch" and posts the new card in the next topic. At most one bot message per human message.
5. **Not tied to one channel.** Rendering targets a neutral `Card` model. Telegram is one adapter; WhatsApp fallback and the board
   read the same read-models. If Telegram is unreachable, the engine still works.
6. **Behaviour behind flags, default off.** Everything new ships dark (`ops_config.enabled=false`) and is switched on by the
   orchestrator. No customer-visible change without a flag.
7. **Existing systems are reused, not forked:**
   - owed tasks (`customer_pilot_tasks`) and payment approvals (`payment_approvals`) get a Telegram **channel**;
   - shipments go through `shipment_service`;
   - payments go through `PaymentService.verify_payment`.

## 2. Components and module layout
```
backend/app/
  models/ops.py                    # all new tables (§3)
  services/ops/
    __init__.py
    config.py        # ops_config read/write, flags, defaults, cached 30 s
    staff.py         # identity: telegram user ↔ ops_staff ↔ agents ↔ task-owner key; roles; permissions matrix
    stages.py        # stage machine: stages, transitions, guards, role rules, OrderStatus mapping (pure, no IO)
    engine.py        # apply(order_id, transition|action, actor, params, source) → Result; the only writer
    actions.py       # proposals: create / confirm / reject / expire / execute
    queries.py       # read models: order summary, queues per stage, balances, search (code/phone/name), timelines, my tasks
    memory.py        # notes, customer facts, playbook rules (proposed→active), staff facts; timeline assembly
    cards.py         # Card / Button / Line neutral model + builders per stage (pure)
    digest.py        # morning plan, 9 PM summary, weekly scorecard (pure builders over queries)
    reminders.py     # SLA timers, overdue nudges, quiet hours
    intake.py        # which orders are "live" in the hub; adoption of new paid orders; initial stage inference
    bridges.py       # owed-task + payment-approval channel adapters (Telegram as an extra channel)
    telegram/
      client.py      # thin async httpx Bot API client (no aiogram); typed helpers for the methods we use; 429/retry_after aware
      render.py      # Card → Telegram HTML + InlineKeyboardMarkup (callback_data protocol §5)
      webhook.py     # FastAPI router POST /webhooks/telegram (secret header, dedupe by update_id, fast inline handling)
      dispatcher.py  # update → handler (callback, command, message, photo/document, reaction, chat_member, my_chat_member)
      outbox.py      # durable sender: drains ops_outbox, rate limits (global 25/s, per chat 1/s, per group 18/min), retries
      setup.py       # /setup in the group: creates topics, pins the welcome, stores ids; /join deep-link onboarding
      ephemeral.py   # private replies in groups (Bot API 10.2+ receiver_user_id) with DM fallback
    brain/
      parse.py       # deterministic fast parser for the team's message patterns (§7), Marathi/Hinglish/English
      provider.py    # LLM provider interface: anthropic (key in env) | fake (tests); flag-gated; cost log
      agent.py       # intent → tools → proposal/answer; read-only tools over queries/memory; propose_action tool
      prompts.py     # system prompt (team language, roles, rules), tool schemas
  api/ops.py                       # /api/v1/ops/* for the board: auth (initData HMAC + one-time login link), read + action endpoints
dashboard/src/ops/                 # the Ops Board (Telegram Mini App + plain web), route /ops, its own shell and auth
backend/alembic/versions/2026112x_ops_hub.py   # one migration chain owned by the foundation agent
backend/tests/test_ops_*.py
docs/ops-hub/*.md                  # handoffs per workstream
```
Workers: add arq cron jobs in `queue/worker.py`. Each is a **no-op unless `ops_config.enabled`**:
- `ops_outbox_tick` runs every second. It drains the outbox under a time budget.
- `ops_minute_tick` runs every minute. It handles reminders, intake of new paid orders, card reconciliation and digests at
  configured times.

## 3. Data model (one migration, additive only)
Use the existing naming and timestamp style (timezone-aware, `created_at` default now). UUID PKs unless noted.

| Table | Columns (key ones) | Notes |
|---|---|---|
| `ops_config` | key text PK, value jsonb, updated_at, updated_by | Rows: `hub` (enabled, chat_id, topic ids, quiet hours, digest times, cutover date), `roles` (permissions overrides), `brain` (enabled, models, daily cost cap) |
| `ops_staff` | id, key varchar(24) unique (= task owner string: sayali, hitesh, piyush, father/kaka, founder), display_name, roles text[] (founder, payments, production, dispatch, sales, viewer), telegram_user_id bigint unique null, telegram_username, phone, agent_id FK agents null, lang (mr/hi/en), hours jsonb, active bool, joined_at | Unifies the 3 identity systems. Seed: founder, sayali, hitesh, piyush, father (display "Kaka", **confirm = Jitendra**) |
| `ops_order_state` | order_id PK FK orders, stage varchar(32), stage_since, hold_reason, assignee_staff_id null, due_at null, promised_date null, live bool, last_activity_at, version int (bumped on every apply; used by buttons), flags jsonb (needs_design_approval, full_service, card_received, cod_approved, intl) | Fine-grained ops state. `orders.status` stays the coarse status (§4 mapping) |
| `ops_order_events` | id bigserial, order_id, kind (transition, note, photo, file, payment, shipment, message_link, assignment, hold, undo), from_stage, to_stage, actor_staff_id null, actor_kind (staff, mira, system, customer, webhook), source (telegram, board, dashboard, whatsapp, system), payload jsonb, note text, created_at | Append-only. Also written for dashboard status PATCH (fixes the missing audit) |
| `ops_actions` | id (short base32, 8 chars) PK, kind, order_id null, params jsonb, proposed_by (mira, system, staff key), allowed_roles text[], status (pending, confirmed, rejected, expired, executed, failed), decided_by_staff_id, decided_at, expires_at, result jsonb, created_at | The "Mira proposes" primitive |
| `ops_tg_messages` | id, chat_id bigint, message_id int, thread_id int null, kind (order_card, action, digest, alert, welcome, reply), order_id null, action_id null, stage, render_hash, created_at, edited_at, superseded bool | Registry for edit-in-place and reconciliation. Unique (chat_id, message_id) |
| `ops_tg_updates` | update_id bigint PK, kind, from_user_id, chat_id, received_at, processed_at, error text, payload jsonb (trimmed) | Idempotency and audit. Prune after 30 days |
| `ops_outbox` | id bigserial, channel (telegram), method, chat_id, thread_id, payload jsonb, dedupe_key unique null, priority smallint, status (queued, sent, failed, dead), attempts, next_attempt_at, result jsonb, created_at | Transactional outbox |
| `ops_memory` | id, scope_type (order, customer, staff, global), scope_id null, kind (note, fact, rule, preference), text, status (proposed, active, retired), source (telegram, board, mira, founder), source_ref, author_staff_id, approved_by_staff_id, created_at, retired_at | Playbook = global rules. Add-only; retire, never delete |
| `ops_files` | id, order_id null, kind (proof_photo, label_pdf, design, payment_screenshot, card_photo, other), storage_path, tg_file_id, tg_file_unique_id, sha256, mime, bytes, uploaded_by_staff_id, created_at | Reuse the existing attachment storage helper for the path. Dedupe on (sha256, order_id) |

**Indexes:**
- `ops_order_state(stage) where live`
- `ops_order_events(order_id, created_at)`
- `ops_outbox(status, next_attempt_at)`
- `ops_actions(status, expires_at)`
- `ops_staff(telegram_user_id)`

## 4. Stage machine (`stages.py`, pure)
Stages: `awaiting_payment`, `awaiting_details`, `awaiting_card`, `design`, `ready_for_production`, `in_production`, `made`,
`awaiting_balance`, `ready_to_ship`, `label_ready`, `packed`, `shipped`, `delivered`, plus side states `on_hold`, `returned`,
`refund_requested`, `cancelled`.

```
awaiting_payment ─(payment verified)→ awaiting_details ─(details submitted)→ [awaiting_card if full_service & !card_received]
   → [design if needs_design_approval] → ready_for_production ─(start)→ in_production ─(made + optional photo)→ made
made ─(balance due)→ awaiting_balance ─(balance paid | COD approved)→ ready_to_ship
made ─(no balance)→ ready_to_ship ─(book shipment)→ label_ready ─(packed, scan)→ packed ─(handed to courier)→ shipped
shipped ─(tracking delivered)→ delivered          any ─(hold/resume, return, refund request, cancel)→ side states
```
- **Guards are data-driven** (balance from `amount − advance_paid − balance_paid`, flags, card details present).
- **Every transition declares:**
  - `allowed_roles`;
  - `auto` (the system may do it alone);
  - `undo_window_s` (60 s for taps);
  - `orders.status` mapping;
  - its side effects (e.g. `ready_to_ship` enqueues "send balance-paid receipt" behind a flag).
- **Mapping to `orders.status`:**
  - **Conservative:** use only the values existing readers already handle (`pending`, `advance_received`, `confirmed`,
    `in_production`, `shipped`, `delivered`, `cancelled`).
  - **Unused values:** `quality_check`, `ready_to_ship` and `refunded` may be used **only after** the foundation agent greps every
    reader of `OrderStatus` (Mira context, desk lanes, dashboard filters, stats, shipment guards) and proves they are safe.
    Otherwise map `made` / `awaiting_balance` / `ready_to_ship` / `label_ready` / `packed` → `in_production`.
- **Shipping behaviour:**
  - `shipped` sets `shipped_at`, `tracking_number` and `courier`, and reuses the existing tracking-template path (flagged).
  - The existing `shipment_service._mirror_shipped` (AWB ⇒ shipped) must be reconciled. For hub-live orders, AWB ⇒ `label_ready`;
    `shipped` happens at handover.

## 5. Telegram interaction contract
**Webhook**
- URL: `POST https://api-dashboard.carboncraft.in/webhooks/telegram`.
- Verify the `X-Telegram-Bot-Api-Secret-Token` header against env `TELEGRAM_OPS_WEBHOOK_SECRET`.
- `allowed_updates`: message, edited_message, callback_query, message_reaction, chat_member, my_chat_member.
- Insert into `ops_tg_updates` with ON CONFLICT DO NOTHING; a conflict means it's a duplicate, so return 200.
- Handle callbacks inline and answer within 1 s.
- Enqueue anything slow (LLM, file download) to arq.
- The bot token lives in env `TELEGRAM_OPS_BOT_TOKEN`. It is never logged; redact `bot<token>` in URLs.

**callback_data (≤ 64 bytes)**
- `t1:<order_number>:<transition>:<version>` is a stage transition on an order card. It is validated against the current stage,
  version and role. If the version is stale, re-render and toast "Card was updated, check again".
- `a1:<action_id>:<choice>` is a proposal decision (yes / no / alt).
- `n1:<kind>:<arg>` is navigation (show details, show card details, open timeline, assign, snooze).
- On the first tap, answer the callback with a short toast, e.g. "Marked made ✓ · undo on card for 60 s".

**Permissions:** `staff.can(staff, transition|action)` is checked for every tap. If it fails, show the toast "Only Payments can
confirm this", with no state change and an event logged.

**Group layout** (created by `/setup`, which the founder runs in the group):

| Topic | Purpose |
|---|---|
| 📋 Today | digest, morning plan |
| 💰 Payments | |
| 🎨 Design | |
| 🏭 Production | |
| 📦 Dispatch | |
| 🔁 Pickups & returns | |
| 💸 Refunds & disputes | |
| 🚨 Escalations | sentinels and SLA |
| 💬 Team chat | |

Topic ids go into `ops_config.hub`. Mira needs admin with `can_manage_topics`, `can_pin_messages`, `can_delete_messages`,
`can_invite_users` and `can_manage_tags`. `/setup` must be idempotent: it reuses existing topics found in the config.

**Onboarding**
- The founder taps "Invite team" and Mira returns `t.me/mira_carboncraft_bot?start=join_<code>` plus the group invite link.
- A new person who opens the deep link is asked "Which one are you?" with buttons listing the seeded staff without a Telegram id.
- The founder gets an approve card. On approval, the person's `telegram_user_id` is linked, their member tag is set, and they get
  a 4-line personal welcome in their language.

**Card format** (Telegram HTML, ≤ 12 lines, scannable on a phone)
- Line 1: `<b>CC-2611-0042</b> · <stage word in caps> · due/age badge`.
- Then 3–6 lines: what to make (design, colour, card type, DIY / FULL SERVICE in caps, chip), money (paid/total, balance),
  customer (name + full phone, tap-to-call as a `tel` link), and a blocker if any.
- Buttons: at most 2 per row, the primary action first, colour styles (`success` / `danger` / `primary`, 9.4) where supported.
- Mentions: @mention only the person whose action it is.

**Ephemeral:** `/where`, `/mytasks`, card details and "did you mean…?" replies go only to the requester, using 10.2
`receiver_user_id`. Fall back to a DM if the call fails.

**Quiet hours:** default 21:30–09:30 IST. During quiet hours, outbox messages to the group are sent with
`disable_notification=true`, except in 🚨.

**Language:** reply in the language of the message (mr / hi / en; Devanagari or Roman). Button labels are short English plus an
emoji. Per-staff `lang` controls DM copy.

## 6. Ops Board (Telegram Mini App + web)
- **Hosting:** `https://dashboard.carboncraft.in/ops`, a separate route tree and shell inside the existing Vite / React 19 /
  Tailwind / framer-motion / lucide app. It is **not** behind the admin guard.
- **Auth:**
  1. **Telegram initData** HMAC-validated by `POST /api/v1/ops/auth/telegram`, mapped to `ops_staff`, returning a short-lived JWT
     (ops scope).
  2. A **one-time login link** from `/board` in a DM, for plain browsers if Telegram is blocked.
  3. The existing dashboard JWT for admins.
- **Screens:**
  - **Today:** my tasks, counts per stage.
  - **Board:** stage columns, swipeable on a phone, as a kanban on desktop.
  - **Order sheet:** header, what to make, money, customer, timeline, files, actions with the same buttons as the Telegram card.
  - **Search:** code, phone, name.
  - **Scan:** QR on the job slip or label opens the order.
  - **Capture photo:** proof → `ops_files`.
  - **Triage:** confirm the stage of live orders at cutover.
- **Design:**
  - Native to Telegram: follow `themeParams` (light/dark), haptics on actions, `BackButton`, `MainButton` for the primary action.
  - A calm, premium metal-card aesthetic. Big tap targets (≥44 px), no layout jank, optimistic updates with undo, skeletons on
    loading, and empty states that say what to do.
- **API:** `/api/v1/ops/*` read-models from `queries.py`; actions call `engine.apply`. ETag or version for optimistic concurrency.

## 7. Mira Ops brain
**Deterministic parser first** (`parse.py`). It recognises the team's existing phrases:
- `<phone> remaining payment and shipment|shippment` → propose `made` for that order;
- `<phone> shipment|ship|courier` → propose `book shipment` or `ready_to_ship`;
- `<phone> COD Rs.X|X cod lav` → propose a COD approval for X;
- `<phone> refund [X]` → refund request;
- `<phone> pickup` → pickup task;
- `<phone> DIY|full service|self transfer` → service-type change;
- "advance aley ka / payment aala ka / verify" → payment status answer;
- "kona kade … photo / ahe ka" → asset or stock question, sent to the LLM.

Phones are normalised (+91, spaces). A phone resolves to the live order(s). If there are 2+, ask "which one?" with buttons.

**LLM fallback** (`provider.py`): Anthropic API, using `ANTHROPIC_API_KEY` from env (present; the orchestrator verifies it works).
- Models: `claude-haiku-5-5` for intent classification and `claude-sonnet-5-5` for Q&A and digests. Both are configurable.
- Daily cost cap in `ops_config.brain`.
- Flag default off. With the flag off, the parser alone works and anything unknown is ignored.
- Tools are read-only: `find_orders`, `order_timeline`, `queue`, `balances`, `staff_tasks`, `playbook`, `search_memory`. The only
  write tool is `propose_action` (creates `ops_actions`; the human confirms). No tool sends to customers.
- Never answer a number from memory; always use a tool. Short replies in the user's language.

**Photos and files in the group:**
- If the message replies to a card, or the caption has a phone or order code → attach it to that order (`ops_files`).
- A shipping-label PDF → extract the AWB with a regex on the filename or PDF text → attach it and propose `label_ready`.
- A payment screenshot → attach it and hand it to the existing payment-proof flow.

**Memory:**
- Notes on an order come from a reply to its card with text, or from `/note`.
- Mira proposes playbook rules from decisions she sees in chat ("international = self transfer only"). The founder approves them in
  a DM with a button. They are add-only.
- Active rules are injected into the ops brain, and later into sales Mira through the lessons service, behind the existing gate.

## 8. Phase-4 hooks (built dark, flags off)
- Sales Mira reads `ops_order_state` (stage, promised date, tracking) in `customer_pilot_orders.context`. This lets her answer
  "where is my card".
- Auto balance chase via the existing balance-payment path.
- Auto shipment booking on `ready_to_ship` (`shipment_service`, needs the Shiprocket login).
- Auto tracking message to the customer.

## 9. Test and quality bar
- **Unit tests:** stages (every transition, guard and role), parser (a real phrase corpus from `T3`, Marathi included), render
  (golden HTML snapshots, ≤ 4096 chars, callback_data ≤ 64 bytes), outbox rate limiting and 429 handling, webhook dedupe and
  secret check, initData HMAC, engine transaction plus the outbox write.
- **Fake Telegram:** a `FakeBot` that records calls and returns realistic responses. No live Telegram calls from tests.
- **Test runner:** `scripts/test.sh --root <worktree> --changed`, plus targeted `test_ops_*`. Private throwaway DBs. Zero new
  failures.
- **Frontend:** `npm run build` passes; a visual check of key screens at 390 px in light and dark.

## 10. Build sequence and ownership
- **Stage 1, foundation (1 agent, `council-ops-core`):**
  - §3 migration and models;
  - `config`, `staff`, `stages`, `engine`, `actions`, `queries` (core), `cards` (model only), `telegram/client.py`, `FakeBot`;
  - the dashboard status PATCH writes events;
  - tests.
  - **Freezes the interfaces** in `docs/ops-hub/INTERFACES.md`.
- **Stage 2, parallel, each in its own worktree branched from core:**
  - **gateway**: webhook, dispatcher, outbox, setup, onboarding, ephemeral, reactions, worker ticks.
  - **flows**: stage card builders and render, transitions UX, undo, digests, reminders, intake and initial-stage inference,
    owed-task and payment-approval bridges, sentinels → 🚨.
  - **brain**: parse, provider, agent, memory, files and photos, `/where`, `/mytasks`, `/note`.
  - **board**: `api/ops.py` plus `dashboard/src/ops/*` Mini App and web.
- **Stage 3, orchestrator:**
  - merge, full tests, release dark;
  - set the token and webhook;
  - founder test group with flags on;
  - fix, then onboard the team.

**Shared-file rules:**
- Only core touches `models/ops.py` and the migration. Stage-2 agents that need a column write the request into their handoff
  instead of migrating. One exception: a stage-2 agent may add a **new** migration file chained after core's head, but must say
  so in its handoff.
- `queue/worker.py`, `api/__init__.py` and `App.tsx`: append-only, minimal hunks.

## 11. Live identifiers (captured 23 Nov, 23:35 IST)
- Ops group "CarbonCraft Ops": chat_id `-1004398189595` (supergroup, forum on). The bot is admin.
- Founder Telegram: user id `8372390253`, @harshal_nerpagar. Bot @mira_carboncraft_bot (token at `/etc/carboncraft/telegram-ops.token`, 0600).
- Kaka = Jitendra = the "father" payment approver (founder confirmed). Role defaults confirmed.
- Anthropic key in `.env` is INVALID (authentication_error). The brain stays parser-only until the founder gives a new key.

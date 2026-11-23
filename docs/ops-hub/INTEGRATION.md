# Ops Hub, Stage 3 integration (2026-11-24)

- **Branch:** `ops/integration-20261124` (core + gateway + flows + brain + board merged at `910e369`).
- **Worktree:** `/opt/carboncraft-worktrees/ops-integration`.
- **Read with:** `ARCHITECTURE.md`, `INTERFACES.md`, `core.md`, `gateway.md`, `flows.md`, `brain.md`, `board.md`.

## 1. Precedence model (one owner per key)
`engine.PLUGIN_MODULES` loads, in this order: flows, intake, bridges, reminders, memory, outbox, brain.agent, board, digest,
dispatcher. The registry replaces entries by name, so **one module owns each key**.
`tests/test_ops_integration_registry.py` loads every plugin in one process and fails when two modules claim a key.

**Message handlers** (hub group; the first that returns True stops the chain):

| Prio | Handler | Owns |
|---|---|---|
| 10 | `flows.prompt_reply` | Answers to flows' force-reply prompts, from the prompted person only. Another person's reply falls through. |
| 40 | `brain.media` | Photos and documents. |
| 50 | `brain.parse` | Free text: action → proposal, question → answer, reply to an **order card** → note. Chit-chat stays silent. |

- **Reply context** (`brain/files.py`, `CONTEXT_KINDS` / `NOTE_KINDS`):
  - A reply gives order context only when it replies to an `order_card` or an `alert` (a reminder about that order).
  - Replies to prompts and proposals (`action`), digests, welcomes and the brain's own replies carry no order context.
  - "Reply to a card = note" applies **only** to `order_card`. A reply to someone else's AWB prompt is therefore neither
    an answer nor a note.
- **Commands:**
  - gateway: `/help`, `/start`, `/invite`, `/setup`, `/status`;
  - brain: `/where`, `/find`, `/mytasks`, `/note`, `/rule`, `/rules`, `/brain`;
  - board: `/board`.
  - No command name is shared.

**Callbacks:**

| Prefix | Owner | Notes |
|---|---|---|
| `t1` | flows | Card transitions. |
| `a1` | **brain** (`agent.on_action_tap`) | Every proposal. The gateway's default `a1` registers only if nobody else did, so it is a fallback when the brain fails to import. Other teams add behaviour per proposal kind with `actions.register_executor`, never by re-registering `a1`. |
| `n1:<kind>` | one owner per kind | flows: `undo`, `det`, `tl`, `card`, `photo`, `asg`, `snz`. bridges: `owd`, `pay`. brain: `fat`, `rret`. gateway: `join`, `link`, `myq`, `fm`, `done`, `expired`. There is no bare `n1` handler; the registry test checks every kind. |

**One human action → at most one new bot message:**
- A brain proposal is either one ephemeral confirmation, or one visible message in the role's topic (for example
  Payments for COD).
- The tap then produces flows' single card move: one new card plus edits of the old card.
- Brain's outcome is an *edit* of its registered proposal (`meta.kind="action"` is registered by the gateway).
- The COD test's "2 rows" was **not** a duplicate. The second row was flows' card for the test's own `adopt()`.
  The end-to-end tests assert the exact counts.

## 2. What was fixed

**Test isolation only** (the unit suites now pin their own plugins with `tests/ops_plugin_support.py`):

| Failing test(s) | Cause |
|---|---|
| gateway dispatch ×3, webhook ×1 | Flows' real `t1` / `n1` handlers replaced the test's handlers. The brain's `a1` replaced the gateway default that the test exercises. |
| brain COD (2 rows vs 1) | Flows posted the adopted order's card. |

**Real behaviour conflicts:**
- **Flows journey "someone else's reply is not an answer"**:
  - Cause: the brain treated a reply to a flows prompt as a note.
  - Fix: reply context and notes follow the kind rules in §1.
- **`/mytasks`**:
  - Before: the list silently cut at 5 per stage and 15 lines.
  - Now: orders assigned to me come first, then the soonest due (`queries.my_tasks`). The list shows "… +N more" per
    stage and "… +N more · open /board for the full list" at the end.
  - The test is now deterministic: it adds 6 extra MAKING orders and assigns the order under test.

**Cross-team requests done:**
- Gateway:
  - honours `meta.ephemeral_fallback_dm`. With `hub.flags.ephemeral=false`, brain outbox replies go straight to the
    DM. When Telegram refuses an ephemeral send (4xx), the row is re-queued once as a DM.
  - `ephemeral_message_parameters` passes through unchanged.
  - `meta.kind="action"` + `action_id` registration was already in `outbox.registration()`. The end-to-end test
    verifies it.
- `queue/worker.py` registers `ops_brain_fetch_file`.
- Flows' outbox contract (register, inline b64, `on_edit_target_missing`, topic → `message_thread_id`) was already in
  the gateway. It is exercised end to end.
- Board's nginx request: `dashboard/nginx.conf` gains `location /ops`. It sends
  `Content-Security-Policy: frame-ancestors https://web.telegram.org https://*.telegram.org 'self'` and no
  X-Frame-Options; the other headers and the no-cache shell are unchanged.

**Founder ruling: Mira writes plain, simple English only.** She still understands Marathi and Hinglish (the parser and
its corpus are unchanged).
- Removed:
  - the Marathi line from the 9 `/setup` topic welcomes (now 3 lines);
  - the mr/hi onboarding welcomes;
  - the mr/hi brain reply copy and confirm verbs (`prompts.t` / `prompts.verb` ignore `lang`);
  - the mr/hi payment answer;
  - per-staff `lang` in `/mytasks`.
- The LLM answer and digest prompts now say "plain, simple English". The intent schema still returns `lang`, but only as
  information. `lang` stays in the model.
- Re-running `/setup` edits each pinned welcome to the new text (`queue_welcome` compares `render_hash`). Tested.
- `test_no_devanagari_in_any_output_string` scans every string literal in `services/ops/**` except `brain/parse.py`.
  `test_no_devanagari_in_rendered_output` covers every stage card, the welcomes, the digests, the reminders, and every
  brain reply in en/mr/hi. The end-to-end tests also check every message sent.

**New tests** (`test_ops_integration_registry.py`, 11):
- the plugin graph has no clashes; `a1` is owned by the brain;
- handler precedence;
- the worker function is registered;
- English only (static and rendered);
- `/mytasks` counts what it hides;
- **end to end:**
  1. A card tap posted to `/webhooks/telegram` goes through the dispatcher, flows, `engine.apply`, the outbox and
     `drain()` on FakeBot. The card moves to 💰 with exactly 1 new message, and the old card is edited.
  2. `98xxxxxxxx remaining payment and shippment` gets one ephemeral proposal. Tapping Yes runs `made`, and the card
     moves.
  3. A reply to someone else's prompt is neither a note nor a message.
  4. `/setup` re-run edits an old welcome.
  5. The ephemeral DM fallback works.

## 3. Test results
- `tests/test_ops_*.py` (18 files): **1053 passed, 0 failed, 0 skipped**. It was 1035 passed and 7 failed at
  `910e369`.
- `scripts/test.sh --changed` (base: live `e7fa492`): **4202 passed, 0 failed**, no new failures (§6).
- `cd dashboard && VITE_API_URL=https://api-dashboard.carboncraft.in npm run build` (tsc + vite) passes. `dist/` is not
  committed.

## 4. Remaining requests (not done; none blocks the founder test)
1. **Ephemeral proposals keep their buttons after a tap.** Editing them needs Bot API `editEphemeralMessage*`. A second
   tap toasts "already handled". Visible topic proposals are edited.
2. **Core:**
   - `engine.assign`;
   - dashboard status sync runs no effects (cards follow within 1 minute via `reconcile`);
   - an `svc` transition for DIY ↔ full service.
3. **Brain:** payment screenshots → `order_payment_proofs` (needs a Telegram entry point). Reading AWBs from label PDFs
   needs a PDF library. `order_attachments` rows for hub files.
4. **Board:** fonts (`index.css` `@import` order, pre-existing). Card photos are reachable under the static `/uploads`
   mount (pre-existing design).
5. **Gateway:**
   - `RateLimitMiddleware` does not exclude `/webhooks/telegram` (300/min tier).
   - `setChatMemberTag` and `BotCommand.is_ephemeral` field names are unconfirmed (best effort).
6. **Flows → board:** use `board.open_link()` for an "Open on board" button. Consider not sending cards for board
   adopts made while the hub is off.
7. **Docs:** `gateway.md` and `flows.md` still mention the Marathi welcome line and Marathi copy. This file supersedes
   them.

## 5. Final deploy checklist (orchestrator)
Prod today: the live release `e7fa492` (`opshub-w1-gateway`) already carries core and gateway, plus the compose env
pass-through (`ea9f426`). `ops_hub_001` is applied and `hub.enabled` is on. Steps already done in w1 are marked *(w1)*:
verify them, don't redo them.

1. **Merge** `ops/integration-20261124` into the release branch. Run `check-release-schema.py` and
   `check-release-checkout.py`.
2. **Migration:** `alembic upgrade ops_brain_001`, from the release image, before switching images.
   - It adds only `ops_brain_jobs`.
   - Rollback: `alembic downgrade ops_hub_001`.
3. **Env** *(w1: compose already passes these to backend, scheduler and queue-worker; check they are set)*. Never echo
   or commit these.
   - `TELEGRAM_OPS_BOT_TOKEN`: the contents of `/etc/carboncraft/telegram-ops.token`.
   - `TELEGRAM_OPS_WEBHOOK_SECRET`: a new `openssl rand -hex 32`.
   - Optional: `OPS_BOARD_URL`. The default is `https://dashboard.carboncraft.in/ops`.
   - The brain bridge hash goes into `ops_config.brain.worker_token_sha256` (step 7), so the compose file does not change.
4. **Release the backend**: API, queue-worker and scheduler on the new image. Compared with w1, this adds:
   - flows, brain and board as plugins;
   - the `/api/v1/ops` router and `/internal/ops/brain/*`;
   - the worker function `ops_brain_fetch_file`.

   The webhook and the worker crons are already live.
   - **Effect:** because the hub is already enabled, the minute tick starts at once:
     - the digests post to 📋 Today once `chat_id` is set;
     - reminders fire for hub-live orders;
     - the brain parser is on by default.
   - Nothing posts until `hub.chat_id` is set (`/setup`).
5. **Release the dashboard:** `scripts/release-dashboard.sh ops-board`, from `/opt/carboncraft` after the merge. It
   carries the board and the nginx `/ops` framing change.
6. **Wire Telegram** *(w1, if done: run `info` only)* with
   `docker exec -i carboncraft_backend python scripts/ops_telegram.py …`:
   1. `seed-staff`;
   2. `link --key founder --tg 8372390253 --username harshal_nerpagar`;
   3. `set-chat --chat-id -1004398189595`;
   4. `set-webhook --url https://api-dashboard.carboncraft.in/webhooks/telegram --drop-pending`;
   5. `info`, which should show 0 pending and the founder ✓.

   Then the founder types `/setup` in the group. Fix any missing admin rights and re-run; a re-run edits the English
   welcomes in place. Finish with `/status` in the founder's DM.
7. **Brain runner (optional for the founder test; the parser works without it).** Follow `brain.md` "Deploy steps" 2–4:
   - create the system user and directories;
   - install `runner.py` and the unit;
   - create `/etc/carboncraft/claude-ops.env` with `CLAUDE_CODE_OAUTH_TOKEN` and a fresh `OPS_BRAIN_BRIDGE_TOKEN`;
   - `config.patch(db, "brain", {"worker_token_sha256": <sha256>, "intent_model": "haiku", "answer_model": "sonnet"})`;
   - `runner.py --check`, then `--smoke` (one haiku call);
   - only when wanted: `systemctl enable --now carboncraft-ops-brain`, then `brain.enabled=true`.
8. **BotFather (board):**
   - Configure Mini App with URL `https://dashboard.carboncraft.in/ops`;
   - `/newapp` with short name `board`;
   - then `config.patch(db, "board", {"app_short_name": "board"})`.

**Flags for the founder test, in order.** The hub is already on, and `intake` stays **off**, so only hand-picked orders
appear.

| # | Flag | Needed? | Effect |
|---|---|---|---|
| 1 | — | — | After `/setup`, the hub has `chat_id` and `topics`. |
| 2 | — | — | Adopt **one test order**: board → Triage → adopt (the founder always has board access, no flag), or `intake.adopt_many(db, [(order_id, None)], Actor.system())`. Its card appears in its stage topic. Tap through it: Made → Balance → Book (AWB prompt) → Packed → Shipped. Undo works for 60 s. |
| 3 | — | — | Brain: in Production, `<10-digit phone> remaining payment and shippment` gets an ephemeral "Mark made?". Yes moves the card. `brain.parser_enabled` is already true by default. |
| 4 | `hub.flags.auto_advance` | Optional | Moves money, details and settle steps that the DB already proves. |
| 5 | `hub.flags.board` | For the team | Team access to the board (the founder already has it). |
| 6 | Later, team rollout | — | `payment_bridge` → `owed_bridge` → `shipment_sync` → `intake` (with `hub.cutover_date`) → `brain.enabled` (with the runner). |

Leave `hub.flags.ephemeral` at its default (true). Set it to false only if ephemeral messages misbehave; replies then go
to DMs.

**Rollback:**
- Instant: `ops_telegram.py disable`, and/or `delete-webhook`.
- Brain: `brain.parser_enabled=false`.
- Code: revert the merge, and `alembic downgrade ops_hub_001` for the brain table.
- Dashboard: `release-dashboard.sh --rollback`.

## 6. `--changed` run
- Command: `scripts/test.sh --root /opt/carboncraft-worktrees/ops-integration --changed -j 3`.
- Base: the merge-base with the live release, `e7fa492`. There were 71 changed files and 152 selected test files.
- Result: **4202 passed, 0 failed, 0 skipped**, "no new failures". The known load-flaky
  `test_old_exact_uuid_brief_binds_source` passed in this run.

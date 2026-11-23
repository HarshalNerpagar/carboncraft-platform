# Ops Hub, Stage 2 gateway: handoff (2026-11-24)

- **Branch:** `ops/gateway-20261123` (from `ops/core-20261123`, core `d6f269b` merged for `scheduler.py`).
- **Worktree:** `/opt/carboncraft-worktrees/ops-gateway`.
- **Scope:** webhook, dispatcher, outbox, `/setup` + `/status`, onboarding, ephemeral replies, worker ticks, admin CLI.
  Nothing in flows / brain / board files was touched.

## What was built
| File | What |
|---|---|
| `services/ops/telegram/webhook.py` | `POST /webhooks/telegram`. Secret header (constant time), fail closed (no env → 404, bad secret → 403). `ops_tg_updates` insert ON CONFLICT DO NOTHING (redelivery → 200). Hub off → row stored with `error='hub_disabled'`, nothing else. Media → arq. Everything else is dispatched inline; the request waits ≤ 2 s and then returns 200 while the handler finishes in the background (never cancelled half-way). Claim-once: `processed_at` is set by an atomic `UPDATE … WHERE processed_at IS NULL`. Also `ops_process_update_task`, `ops_minute_tick_task`, the sweep and the 30-day prune |
| `services/ops/telegram/dispatcher.py` | Builds `registry.UpdateContext` (staff, topic key, `/cmd@bot args`, real replies vs the forum-root implicit reply, hub-group check), loads plugins, routes callbacks / commands / messages / events. Implements `ctx.reply`, `ctx.toast`, `ctx.defer`. Gateway commands: `/help`. Default `a1` proposal handler (only if no one else registers `a1`), `n1:done`, `n1:expired` |
| `services/ops/telegram/outbox.py` | `drain()`, `send_now()`, `process_row()`, rate limiter, quiet hours, RetryAfter / not-modified / edit-target-missing / 4xx / 5xx handling, `ops_tg_messages` registration, `on_edit_target_missing`, coloured-button fallback, inline base64 files, `recover_stuck`, `backlog`, `ops_outbox_tick_task` |
| `services/ops/telegram/setup.py` | `/setup` (founder, group) and `/status` (founder, group or DM) |
| `services/ops/telegram/onboarding.py` | `/invite`, `/start` (join deep link, staff hello, founder menu), `staff_link` executor, "My queue" |
| `services/ops/telegram/ephemeral.py` | Ephemeral send → DM fallback + "📬 Sent to your DM" pointer → "open the bot once" line |
| `api/__init__.py` (+4 lines) | Mounts the router at `/webhooks` |
| `queue/worker.py` (+10 lines) | Two crons + two functions (below) |
| `backend/scripts/ops_telegram.py` | Orchestrator CLI |
| `tests/test_ops_gateway_*.py`, `tests/ops_gateway_support.py` | 76 tests |

## Interfaces exposed
**Dispatcher / context** (registry contract unchanged)
- `ctx.reply(text, *, buttons=None, ephemeral=None, parse_mode="HTML", reply_to=True, silent=False) -> message_id | None`.
  Private chat → DM. Group + `ephemeral=True` (or a command registered `ephemeral=True`, when `ephemeral` is left None)
  → Bot API 10.2 `ephemeral_message_parameters={receiver_user_id, callback_query_id?}` in the same topic; on any error
  → DM + pointer line (no pointer when answering a tap: toast instead) → if the DM fails too, one "open @bot and tap
  Start" line. Flag `hub.flags.ephemeral=false` skips straight to DM. Group non-ephemeral replies thread into the
  topic and reply to the triggering message. Interactive sends go through `outbox.send_now` (durable + rate-limited;
  a send over budget stays queued and the worker sends it within ~0.5 s).
- `ctx.toast(text="", *, alert=False)`: `answerCallbackQuery`, ≤ 200 chars, once per tap. A handler that did not toast
  gets "✓". Errors toast "Something went wrong — try again".
- `ctx.defer(name, **kw)`: `"redispatch"` → re-run the whole update in the worker (`ctx.extra["deferred"] = True`);
  a name registered with `dispatcher.job(name)` (`fn(db, **kw)`) → arq `ops_job_task`; anything else → arq job by name
  (must be in `WorkerSettings.functions`).
- `ctx.extra`: `hub` (HubConfig), `update_id`, `staff_id`, `deferred`, `ephemeral_default`, `toasted`.
- `ctx.bot` is the real `TelegramClient`. **Direct `ctx.bot.*` calls (flows' force_reply prompts after commit) work,
  but bypass the outbox limiter**; keep them to one call per tap.
- Media messages (photo/document/video/voice…) are always handled in the worker (`ctx.extra["deferred"]` is True), so
  message handlers may download files there. Edited messages go to `registry.on_event("edited_message")` only.
- Strangers: only `/start` in DM and `n1:join:*` taps reach handlers. Other DMs get one warm line per person per day;
  their group messages are ignored and their taps toast "Ask the founder to add you 🙏". Only the hub group and private
  chats are served; exception: the founder's `/setup` in a supergroup while `hub.chat_id` is unset (bootstrap).
- A failing message/event handler is rolled back and `ctx.staff` is reloaded before the next handler runs.

**Outbox (flows contract, implemented exactly)**
1. `sendMessage` / `sendPhoto` (any send method) with `meta.register = {kind, order_id, action_id, stage, render_hash}`
   → after a successful send, insert `OpsTgMessage(chat_id, message_id from the result, thread_id=row.thread_id, kind,
   order_id, action_id, stage, render_hash)`. Flows owns all other bookkeeping of those rows (superseded, edited_at); the
   gateway never touches them afterwards.
2. Inline files: `photo` (also document/video/animation/audio/voice) = `{"_b64": "<base64>", "filename": "x.jpg",
   "mime": "image/jpeg"}` is decoded to `(filename, bytes, mime)` and uploaded as multipart.
3. `outbox.on_edit_target_missing(fn)`, `async fn(db, row) -> None`: called (after commit; the gateway commits after
   each hook) when an edit (`editMessageText`, `editMessageReplyMarkup`, caption/media) fails with "message to edit not
   found" / "message can't be edited" / MESSAGE_ID_INVALID. The row is marked `failed` with
   `last_error='edit_target_missing: …'`.
4. Other `meta` keys: `urgent` (rings in quiet hours), `best_effort` (dead at the first 4xx; used for member tags),
   `pin` (pin silently after sending). Gateway-owned rows use top-level `kind` (+ `supersedes`, edit bookkeeping).
- Rate limits: global ≤ 25/s, per chat ≤ 1 visible call/s, any group ≤ 18 visible calls/min including edits and pins.
  Accounting is in-process plus DB-backed (sent rows in the last 60 s; for sent rows `next_attempt_at` = send time).
- RetryAfter → that row and every queued row of the chat wait `retry_after`. ChatMigrated → queued rows and
  `hub.chat_id` follow the new id. MessageNotModified → sent. 4xx → retried (30 s × attempts), dead after 3.
  5xx/network → exponential backoff, dead after 8. A rejected coloured/emoji button is retried once as a plain button.
- Quiet hours (`hub.quiet_hours`, IST, overnight-aware): group sends get `disable_notification=true`, except
  `meta.urgent` and the 🚨 topic. DMs are untouched.
- Status values: `queued`, `sending` (claimed; re-queued after 120 s if a process died), `sent`, `failed`, `dead`.

**Other**: `dispatcher.job(name)`, `dispatcher.send_api(bot, method, chat_id, payload, …)`,
`outbox.get_bot()/set_bot()`, `setup.publish_commands(db, bot, chat_id)`, `setup.status_text`,
`onboarding.my_queue_text`, `webhook.ALLOWED_UPDATES`.

**Callback data used by the gateway**: `n1:join:<code>:<staff_key>`, `n1:link:<action_id>:yes|no`, `n1:myq:`,
`n1:fm:status|invite|today`, `n1:done:`, `n1:expired:`. All ≤ 64 bytes.

**Config used**: `ops_config.hub` (enabled, chat_id, topics, quiet_hours, digest_times, bot_username, flags.ephemeral);
new key `ops_config.invites` = `{"codes": {code: {by, exp, uses}}}` (7 days, 10 uses; expired codes pruned on create).

## Worker wiring (deviation, on purpose)
```python
cron(ops_outbox_tick_task, second=0, unique=True, timeout=65),   # drains every 0.5 s for 55 s
cron(ops_minute_tick_task, second=5, unique=True, timeout=55),
functions += [ops_process_update_task, ops_job_task]
```
INTERFACES §11 suggested a cron every second. arq starts crons ~1 s late and logs two lines per run (172k lines/day in
the worker log; disk is at 89 %). One job per minute that loops gives ≤ 0.5 s latency with one log pair per minute. It
returns at once while the hub is off. The minute tick: expire proposals (and swap their buttons for "⌛ Expired"),
`scheduler.run_minute`, re-queue stuck outbox rows, sweep updates nobody claimed (30 s – 1 h old), prune
`ops_tg_updates` older than 30 days at 03:00 IST.

## /setup UX
Founder types `/setup` in the group. Mira binds the chat, checks rights (`can_manage_topics`, `can_pin_messages`,
`can_delete_messages`, `can_invite_users`, `can_manage_tags`), creates the 9 topics (6-colour palette; ids saved one by
one), queues one 4-line welcome per topic (what lands here · who acts · a Marathi line), pins each, and publishes menus:
all private chats, the group, the group's admins (+ founder-only commands), the founder's DM. The founder gets a private
summary. Re-running reuses topics (an `editForumTopic` probe; a deleted topic is re-created), edits a welcome only if its
text changed, and posts nothing twice. A hand-deleted pinned welcome is re-posted via the edit-missing hook. Custom emoji
icons were not used (needs `getForumTopicIconStickers` + Premium); names carry the emoji.

## Tests
- `scripts/test.sh tests/test_ops_gateway_*.py`: **76 passed, 0 failed** across pure, dispatch, webhook, outbox
  (incl. the flows contract), setup and onboarding. FakeBot only, fake ids/phones.
- `scripts/test.sh --root /opt/carboncraft-worktrees/ops-gateway --changed` (base `dfeb668`, 144 files): **3799 passed,
  0 failed, 0 skipped, no new failures**. No baseline failures in the selection.

## Deploy steps (orchestrator)
1. Merge core, then this branch. Migration: core's `ops_hub_001` only (the gateway adds none).
2. Env for the `backend` **and** `queue-worker` containers (never commit, never echo):
   - `TELEGRAM_OPS_BOT_TOKEN` = contents of `/etc/carboncraft/telegram-ops.token`;
   - `TELEGRAM_OPS_WEBHOOK_SECRET` = a new random value, e.g. `openssl rand -hex 32` (Telegram allows `A-Za-z0-9_-`,
     1–256 chars).
3. Release backend + queue-worker as usual. Everything stays dark (`hub.enabled=false`; the route answers 404 until the
   secret env exists).
4. In the backend container (`docker exec -i carboncraft_backend python scripts/ops_telegram.py …`):
   1. `seed-staff`
   2. `link --key founder --tg 8372390253 --username harshal_nerpagar`
   3. `set-chat --chat-id -1004398189595`
   4. `set-webhook --url https://api-dashboard.carboncraft.in/webhooks/telegram --drop-pending`
   5. `info` (webhook URL, 0 pending, staff founder✓)
   6. `enable` (caches refresh within 30 s)
5. Founder types `/setup` in "CarbonCraft Ops", reads the private summary, fixes any missing admin right, re-runs.
6. Founder `/status` (DM) → webhook OK, outbox empty. `/invite` when ready for the team.

## Verification
- `SELECT kind, error, processed_at IS NOT NULL FROM ops_tg_updates ORDER BY received_at DESC LIMIT 5;`
- `SELECT status, count(*) FROM ops_outbox GROUP BY 1;` (no `dead` after setup).
- 9 topics with a pinned welcome each; `/help` in the group shows the menu.

## Rollback
`scripts/ops_telegram.py disable` (instant, within 30 s) and/or `delete-webhook`. Code: revert the merge (the
`api/__init__.py` and `worker.py` hunks are additive).

## Caddy / edge check
`config/Caddyfile` (same as live): `api-dashboard.carboncraft.in` → `reverse_proxy backend:8000`, no auth, body limit
25 MB; only `/internal/customer-pilot*` is blocked. App side: `APIKeyMiddleware` exempts `/webhooks/`;
`RequestSizeLimitMiddleware` caps `/webhooks/*` at 1 MB (Telegram updates are a few KB). **One caveat:**
`RateLimitMiddleware` does not exclude `/webhooks/` (only `/api/v1/webhooks`), so Telegram's IP gets the default
`high` tier: 300 requests/min. Fine for this team; if bursts ever 429, add `"/webhooks/telegram"` to its
`exclude_paths` (shared file, not changed here).

## Open questions / requests
1. `setChatMemberTag` parameter names (`chat_id, user_id, tag`) are not confirmed in T1; it is best effort (dead after
   the first error, nothing else breaks). Same for `BotCommand.is_ephemeral` (falls back without it).
2. Unknown DMs get the warm line once per day; a second `/start` the same day gets silence. OK?
3. Per-chat 1 msg/s also applies to DMs; a reply that would break it is delivered by the worker ≤ 0.5 s later.
4. Flows: if you register your own `a1` handler, the gateway's default steps aside. Staff-link approvals use
   `n1:link`, not `a1`, so they never collide.

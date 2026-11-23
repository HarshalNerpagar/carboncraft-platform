# Ops Hub, Stage 2 brain: handoff (2026-11-24)

- **Branch:** `ops/brain-20261123` (from `ops/core-20261123`, merged up to `d6f269b` for `scheduler.py`).
- **Worktree:** `/opt/carboncraft-worktrees/ops-brain`.
- **Scope:** ARCHITECTURE §7 — Mira understanding the team's messages, photos and questions, plus operational memory.
- **Model ruling (founder):** no Anthropic API key. Model calls run on the founder's Claude subscription through the
  official Claude Code CLI on the host, exactly like the nightly autopsy, through a job queue (below).

## What was built

| File | What |
|---|---|
| `backend/app/services/ops/brain/parse.py` | Pure parser. Phones (+91, spaces, dashes, 10/11/12 digits, glued to words, Devanagari digits, international), order codes (`CC-2611-0042`, `cc 2611 42`, `2611-0042`, `#0042`), amounts (`Rs.3599`, `3,599/-`, `₹2400`, `2400 cod`, `1000rs`), AWBs from label file names. 15 intents incl. Marathi/Hinglish/Devanagari phrasing. Output `Intent(kind, order_refs, amount, confidence, needs_llm, service, courier, lang, ...)` |
| `brain/agent.py` | Plugin. Handlers, `plan_for` (pure, stage-aware), proposals, "Which one?", the generic `a1` tap handler, commands, the `chain` executor, brain-job continuations, scheduler jobs |
| `brain/files.py` | Photos/documents → order (reply to card, caption ref, AWB match, else "Which order is this for?"), `ops_files` + timeline event, deferred byte fetch (≤ 20 MB) into `FileService.UPLOAD_BASE_DIR/<images|documents|videos>/` |
| `brain/provider.py` | `Provider` interface, `ClaudeCodeJobsProvider` (queue), `FakeProvider` (tests), gates, the worker side of the queue (claim/complete/fail/heartbeat/sweep/status), continuation registry |
| `brain/prompts.py` | Fixed system prompts + JSON schemas (`ops_intent_v1`, `ops_answer_v1`, `ops_digest_v1`, `ops_rule_v1`), the schema validator, reply copy in en/mr/hi |
| `brain/tools.py` | Read-only facts (retrieve-then-ask), `ungrounded_numbers` (an answer with a number not in the facts is dropped), deterministic renderers |
| `backend/app/services/ops/memory.py` | Plugin. Notes, facts, playbook rules (propose → founder approves → active; retire, never delete; lessons-service safety checks), `context_for(order_id)` |
| `backend/app/models/ops_brain.py` + `alembic/versions/20261124_ops_brain.py` | **New table `ops_brain_jobs`, revision `ops_brain_001`, down_revision `ops_hub_001`** (additive; downgrade drops only it) |
| `backend/app/api/ops_internal.py` | `/internal/ops/brain/{claim,jobs/{id}/complete,jobs/{id}/fail,heartbeat,status}` (bearer, SHA-256 hash compare) |
| `ops/brain-runner/runner.py`, `carboncraft-ops-brain.service` | Host worker (stdlib, Python 3.10 OK) + systemd unit (**not installed**) |
| shared hunks | `models/__init__.py` +1 line (register `OpsBrainJob`); `api/__init__.py` +4 lines (include the router) |

## How a message flows
```
team text in the hub group (known staff, not a forward/bot)
  parse ── confident action + order ref ──► plan_for(stage) ──► ops_actions proposal
  │                                          ├ sender may do it → ephemeral "Mark CC-2611-0042 made? [Yes ✅][Different order]"
  │                                          └ needs another role → one visible message in that role's topic (Payments…)
  ├── 2+ live orders for that phone ──────► "Which order?" one button per order (one tap picks AND confirms; siblings closed)
  ├── question (advance aley ka / kuthe ahe / tracking / kiti cod / stats) ─► deterministic answer from the ledger
  ├── reply to a card with plain text ─────► note (ops_memory + timeline)
  ├── ref + unknown words / asset question ► brain job (only if brain.enabled) → result → same pipeline via the outbox
  └── chit-chat / greetings / "ok" / no ref ► silence
```
- One bot message per human message (enforced in `CtxOut`/`OutboxOut`).
- Plans: `made`/`ship` on QUEUED → chain `start → made`; MAKING → `made`; BALANCE DUE with nothing due → `bal_paid`;
  LABEL READY → `packed`; PACKED → `shipped`; `cod` → `cod_ok(cod_amount)` (amount typed, else the **ledger** balance;
  a mismatch is shown as "⚠️ ledger balance is ₹X"); MAKING + COD → chain `made → cod_ok` (Payments confirms);
  `refund` → `refund_req`; `return` → `return`; `make` → `start` / `design_ok` / `details`; `pickup`, `service` → note
  only (no stage machine path; see open questions).
- Money: every money step is a proposal confirmed by a Payments tap; `engine.apply` re-checks roles and guards.
- Files: label PDF with AWB on a READY TO SHIP order → "Mark shipment booked?" (`book`, awb); photo replying to a
  MAKING card (or captioned "ready/zala") → "Mark made?" (`made`, `photo_file_id`); payment screenshot → attached +
  "Payments: verify on the portal" (no clean Telegram-capable payment-proof capture function exists:
  `order_payment_proofs` is bound to WhatsApp conversations/messages).

## The model path (Claude Code on the subscription)
```
handler ─ provider.submit() ─► ops_brain_jobs (queued, input has masked phones, continuation never sent to the model)
host runner ─ POST /internal/ops/brain/claim (long-poll ≤ 25 s, loopback) ─► claude -p --model haiku|sonnet
   --output-format json --json-schema <schema> --tools "" --strict-mcp-config --setting-sources "" --disable-slash-commands
   --no-session-persistence --system-prompt <fixed> --max-budget-usd <n>   (prompt on stdin)
runner ─ POST .../complete {result, usage} ─► backend re-validates schema → done → continuation (proposal/answer via outbox)
```
- The webhook never waits: continuations run in the runner's `complete` request. `provider.run()` (submit + poll) exists
  for ticks/workers that may wait (e.g. a digest); never call it from a handler.
- Gates (`BrainUnavailable`): `brain.enabled` off; runner not seen for 3 min; runner paused (usage limit / daily cap /
  auth); today's calls ≥ `brain.daily_call_cap` or recorded list-price cost ≥ `brain.daily_cost_cap_usd`. When gated,
  the bot stays silent (parser answers still work).
- Runner: concurrency 1 (max 2); daily cap (IST day, persisted); usage/rate limit → circuit open 30 min (no claims);
  auth failure → 15 min pause; **one CLI call per job, no retries**; a lost completion POST is not retried (the backend
  reaps the lease after 240 s as `failed`, never replays). Heartbeat every 30 s → `ops_config[brain_runner]`.
- Grounding: intent results keep only refs/amounts the writer typed; answers with any number absent from the facts are
  dropped (`tools.ungrounded_numbers`); the model never sees full phones.

## Interfaces
**Exposed:** `provider.get_provider()` (`submit`, `run`, `get`), `provider.register_continuation`, `provider.status`;
`memory.add_note/add_fact/notes_for/search/propose_rule/retire_rule/active_rules/context_for`;
`tools.*` read models + renderers; `files.ops_brain_fetch_file` (arq task); executors `chain`, `playbook_rule`;
callbacks `a1` (all proposals), `n1:fat` (file pick), `n1:rret` (retire rule); commands `/where`, `/find`, `/mytasks`,
`/note`, `/rule` (founder), `/rules`, `/brain` (founder DM); message handlers `brain.media` (40), `brain.parse` (50);
scheduler jobs `brain.fetch_files`, `brain.sweep_jobs` (every minute, no-ops unless `hub.enabled`).

**Used (core, unchanged):** `engine.apply/record/enqueue_outbox`, `actions.create/decide/pending_for/register_executor`,
`queries.*`, `staff.can`, `stages.*`, `config.*`, `registry.*`, `scheduler.every_minute`, `callbacks.*`.

**What the gateway must honour (please check in the merge):**
1. `ctx.reply(..., ephemeral=True)` for every brain reply; `ctx.defer("ops_brain_fetch_file", file_row_id=...)` — please
   add `app.services.ops.brain.files.ops_brain_fetch_file` to `WorkerSettings.functions` (without it the minute sweep
   fetches the bytes instead; nothing breaks).
2. Outbox rows from the brain: `sendMessage` payloads carry `text`, `parse_mode`, optional `reply_markup`,
   `reply_parameters`, `link_preview_options`, and for ephemeral replies `ephemeral_message_parameters.receiver_user_id`
   (+ `meta.ephemeral_fallback_dm` = user id). `chat_id`/thread are **columns only**, not in the payload.
   `meta.kind="action"` + `meta.action_id`: please register the sent message in `ops_tg_messages` with `action_id`, so a
   decision edits it into a one-line outcome (`editMessageText`, `meta.kind="action_outcome"`).
3. `a1` is registered by the brain (generic: `actions.decide` + toast). Flows/bridges add behaviour per proposal kind
   with `actions.register_executor`, not by re-registering `a1`.

## Flags and defaults (all dark until `hub.enabled`)
| Setting | Default | Effect |
|---|---|---|
| `hub.enabled` (core) | false | master switch; every handler/tick is a no-op without it |
| `brain.parser_enabled` (core) | **true** | parser, files, notes, answers, commands (once the hub is on) |
| `brain.enabled` (core) | false | model fallback (intent/answer/rule jobs); the worker only claims when on |
| `brain.intent_model` / `answer_model` (core) | `claude-haiku-5-5` / `claude-sonnet-5-5` | mapped to CLI aliases `haiku` / `sonnet` (set `"haiku"`/`"sonnet"` explicitly if preferred) |
| `brain.daily_cost_cap_usd` (core) | 5.0 | list-price equivalent from CLI usage (not billed on the subscription) |
| `brain.daily_call_cap` | 300 | jobs per IST day (the runner has its own `OPS_BRAIN_DAILY_CAP`) |
| `brain.rule_extract` | false | founder/Kaka policy-like messages → rule proposal in the founder's DM |
| `brain.answer_llm` | true | asset/stock questions may use an answer job (still needs `brain.enabled`) |
| `brain.worker_token_sha256` | unset | bridge auth hash (alternative to env `OPS_BRAIN_WORKER_TOKEN_SHA256`); unset = bridge is 401 |

Env: backend `OPS_BRAIN_WORKER_TOKEN_SHA256` (optional; or the config key above — no compose change needed).
Runner (unit file): `OPS_BRAIN_BASE_URL=http://127.0.0.1:8001`, `OPS_BRAIN_ENV_FILE=/etc/carboncraft/claude-ops.env`,
`OPS_BRAIN_USER`, `OPS_BRAIN_STATE_DIR`, `OPS_BRAIN_CLAUDE_BIN` (reuses the autopsy's root-owned 0755 install
`/opt/carboncraft-autopsy/claude-code`, read-only to this user), `OPS_BRAIN_CONCURRENCY=1`, `OPS_BRAIN_DAILY_CAP=300`,
`OPS_BRAIN_USAGE_COOLDOWN_S=1800`. `/etc/carboncraft/claude-ops.env` (root 0600) holds `CLAUDE_CODE_OAUTH_TOKEN` and
`OPS_BRAIN_BRIDGE_TOKEN`; `ANTHROPIC_API_KEY` there makes the runner refuse to start.

## Tests
| File | Count | What |
|---|---|---|
| `tests/test_ops_brain_parse.py` + `test_ops_brain_corpus.tsv` | 252 | 111-line synthetic corpus in the team's phrasing (every line: kind, refs, amount, confidence; chit-chat silent; no-ref actions never proposed), phones/codes/amounts/AWB, plans per stage, roles, grounding, schemas, renderers, file classification |
| `tests/test_ops_brain_postgres.py` | 29 | text → proposal → tap (made, start+made chain, COD routed to Payments, Which-one + sibling close, duplicates, Different order), silence cases, questions, notes, commands, files (label → book, AWB match, Which order → pick, photo → made, payment screenshot, fetch to disk once), playbook lifecycle, queue gates/caps, claim/complete/continuation into the outbox, ungrounded answers dropped, sweep, bridge auth + endpoints, migration up/down = model |
| `tests/test_ops_brain_runner.py` | 31 | CLI flags (tools off, schema, no API key, token never in argv), bad output / timeout / budget, usage-limit + auth circuits (persisted), daily cap to IST midnight, job bounds, no retry, worker loop, smoke, loopback-only bridge, env-file checks, runner/backend schema parity, log redaction |

Targeted: **312 passed, 0 failed**. `scripts/test.sh --root /opt/carboncraft-worktrees/ops-brain --changed` (base dfeb668, 141 files incl. core): **4035 passed, 0 failed, 0 skipped**, "no new failures"; no baseline failures in the selection.

## Deploy steps (orchestrator)
1. Merge; release the backend image as usual. **Migration:** `alembic upgrade ops_brain_001` (after `ops_hub_001`).
   Rollback: `alembic downgrade ops_hub_001` (drops only `ops_brain_jobs`).
2. Worker install (host, as root; nothing restarts):
   ```bash
   useradd --system --no-create-home --home-dir /var/lib/carboncraft-ops-brain --shell /usr/sbin/nologin carboncraft-ops-brain
   install -d -o carboncraft-ops-brain -g carboncraft-ops-brain -m 0700 /var/lib/carboncraft-ops-brain /var/lib/carboncraft-ops-brain/home
   install -d -m 0755 /usr/local/lib/carboncraft-ops-brain
   install -m 0644 ops/brain-runner/runner.py /usr/local/lib/carboncraft-ops-brain/
   install -m 0644 ops/brain-runner/carboncraft-ops-brain.service /etc/systemd/system/
   # secrets (never printed): the subscription token, same as the autopsy's, plus a fresh bridge token
   install -m 0600 -o root -g root /dev/null /etc/carboncraft/claude-ops.env
   grep '^CLAUDE_CODE_OAUTH_TOKEN=' /etc/carboncraft/claude-autopsy.env >> /etc/carboncraft/claude-ops.env
   python3 -c 'import secrets; print("OPS_BRAIN_BRIDGE_TOKEN=" + secrets.token_urlsafe(32))' >> /etc/carboncraft/claude-ops.env
   HASH=$(python3 -c 'import hashlib,re; t=re.search(r"^OPS_BRAIN_BRIDGE_TOKEN=(.+)$", open("/etc/carboncraft/claude-ops.env").read(), re.M).group(1).strip(); print(hashlib.sha256(t.encode()).hexdigest())')
   docker exec -i -e HASH="$HASH" carboncraft_backend python - <<'EOF'
   import asyncio, os
   from app.core.database import async_session_maker
   from app.services.ops import config
   async def main():
       async with async_session_maker() as db:
           await config.patch(db, "brain", {"worker_token_sha256": os.environ["HASH"], "intent_model": "haiku", "answer_model": "sonnet"})
   asyncio.run(main())
   EOF
   systemctl daemon-reload
   python3 -B /usr/local/lib/carboncraft-ops-brain/runner.py --check     # no HTTP, no model call
   ```
3. **Smoke test (one tiny model call through the runner, no backend):**
   `python3 -B /usr/local/lib/carboncraft-ops-brain/runner.py --smoke` → `{"ok": true, "result": {"ok": true, "echo":
   "pong"}, "usage": {...}}` (haiku, tools off, `--max-budget-usd 0.10`). Exit 2 = usage limit/auth.
4. Start the worker when the founder wants the model fallback: `systemctl enable --now carboncraft-ops-brain`, then
   `config.patch(db, "brain", {"enabled": true})`. End-to-end check (one haiku call via the queue):
   ```bash
   docker exec -i carboncraft_backend python - <<'EOF'
   import asyncio
   from app.core.database import async_session_maker
   from app.services.ops.brain.provider import get_provider, status
   async def main():
       async with async_session_maker() as db:
           r = await get_provider().run(db, "digest", {"counts_by_stage": {"in_production": 2}, "today": {"made": 1}}, model="haiku", timeout_s=120)
           print(r.status, r.result, r.usage); print(await status(db))
   asyncio.run(main())
   EOF
   ```
5. The parser/handlers go live only with `hub.enabled` (gateway deploy). `brain.enabled` can stay false: the parser
   alone handles the corpus phrases.

## Verification
- `GET /internal/ops/brain/status` (bearer) or `/brain` in the founder's DM: worker online, calls today, queue depth.
- Founder test group: `+91 9xxxx xxxxx remaining payment and shippment` on a MAKING order → ephemeral confirm; tap →
  card moves. `yache 2400 cod lav` replying to a card → Payments topic proposal. A `Shipping_Label_<AWB>.pdf` replying
  to a READY TO SHIP card → "Mark shipment booked?". "Happy birthday" → nothing.
- `journalctl -u carboncraft-ops-brain` shows only event codes and numbers.

## Rollback
`systemctl disable --now carboncraft-ops-brain` (instant); `config.patch(db, "brain", {"enabled": false,
"parser_enabled": false})` silences the brain without a deploy; revert the merge; `alembic downgrade ops_hub_001`.

## Open questions / requests
1. **Service type change** (DIY ↔ full service): no stage-machine path writes `orders.service_type` or the
   `full_service` flag; the brain records a note and says "change it on the dashboard". Core could add a `svc`
   transition (param → `flags.full_service`).
2. **Payment screenshots:** attached and flagged only. Hooking them into the payment-proof capture needs a
   Telegram-capable entry point in `order_payment_proofs` (today it is bound to WhatsApp messages).
3. **Label PDFs without an AWB in the name:** no PDF library in `requirements.txt`, so only file name / caption are read.
4. Hub files are stored under the order-attachment tree but **no `order_attachments` row** is created, so the dashboard
   does not list them yet (card photos can include real card numbers; the founder should decide what the dashboard shows).
5. Subscription terms: same consideration as the autopsy (automated use of the founder's Max plan). Daily caps are low
   (300 calls; intent calls are haiku).
6. Rule extraction cue words are listened to only for founder and Payments (Kaka); confirm that is the right set.

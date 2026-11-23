# Ops Hub core: frozen interfaces for Stage-2 (gateway, flows, brain, board)

Branch `ops/core-20261123`. Code under `backend/app/services/ops/`, models in `backend/app/models/ops.py`, migration
`ops_hub_001` (revises `owed_items_001`). ARCHITECTURE.md (copied next to this file) is the contract; this file is the
code-level contract. **Do not change these signatures.** If you need more, add a new function in your own module, or
write the request into your handoff. Every new behaviour stays behind `ops_config` (hub.enabled is false by default).

## 0. Rules of the road
- **One writer.** Stage changes go only through `engine.apply` / `engine.undo` / `engine.adopt`. Notes, photos, files
  and other non-stage events go through `engine.record`. Never write `ops_order_state`, `ops_order_events` or
  `orders.status` yourself.
- **No Telegram calls inside a DB transaction.** Effects enqueue `ops_outbox` rows (`engine.enqueue_outbox`). The
  gateway's outbox drains them. A webhook callback handler may call `answerCallbackQuery` directly (needs < 1 s).
- **Role checks.** `engine.apply` checks roles itself. For non-transition permissions, call
  `staff.can(staff, "<perm>", overrides)` before acting. Get overrides with `await config.role_overrides(db)`.
- **Money.** Payment confirmation goes through `PaymentService.verify_payment`, owned by bridges/flows. The
  `paid`/`bal_paid` transitions only work once the DB already shows the money (guards).
- **Sessions after an exception.** `apply` rolls the session back when it raises (with `commit=True`). That expires every
  ORM object in the session. Reload anything you still need, e.g. `await db.get(OpsStaff, staff_id)`. A business
  refusal never raises; it commits (to release locks) and returns `ApplyResult.ok=False`.

## 1. Models (`app.models.ops`)
`OpsConfig`, `OpsStaff`, `OpsOrderState`, `OpsOrderEvent`, `OpsAction`, `OpsTgMessage`, `OpsTgUpdate`, `OpsOutbox`,
`OpsMemory`, `OpsFile`; `OPS_TABLES` (names). All of them are registered in `app.models`.
- No PostgreSQL enums are used. Status and kind columns are strings. Allowed values are listed in the column comments
  in `models/ops.py`.
- Columns beyond ARCHITECTURE §3:
  - `ops_order_state.held_from_stage` (where `resume` goes);
  - `ops_order_events.transition` and `ops_order_events.version` (the state version after the event);
  - `ops_outbox.meta` (free-form; e.g. what to register in `ops_tg_messages` after a send), `ops_outbox.order_id`,
    `ops_outbox.last_error`.
- Event kinds written by core:
  - `transition` (incl. `transition="adopt"`);
  - `undo` (`payload.undoes = <event id>`);
  - `denied` (a refused tap);
  - `status_change` (dashboard PATCH);
  - plus whatever `record()` is given: `note`, `photo`, `file`, `payment`, `shipment`, `message_link`, `assignment`.
- `ops_order_state.flags` keys:
  - `full_service`, `intl`, `needs_design_approval`, `design_approved`, `card_received`;
  - `cod_approved`, `cod_amount`, `awb`, `awb_courier`, `made_photo`.

  Explicit flags override the order-derived defaults (`stages.effective_flags`).

## 2. Config (`app.services.ops.config`)
```python
DEFAULTS: dict                     # keys: hub, roles, brain (see file)
async def get(db, key, *, fresh=False) -> dict          # defaults deep-merged with the stored row; 30 s cache
async def set(db, key, value, *, updated_by=None, commit=True) -> dict   # replace stored overrides
async def patch(db, key, partial, *, updated_by=None, commit=True) -> dict  # deep-merge into stored overrides
def invalidate(key=None) -> None
async def hub(db) -> HubConfig     # .enabled .chat_id .topics{today,payments,design,production,dispatch,pickups,refunds,escalations,team}
                                   # .quiet_hours{start,end} .digest_times{morning,evening} .timezone .cutover_date
                                   # .undo_window_s .bot_username .flags  ; .topic(key) .flag(name)
async def brain(db) -> BrainConfig # .enabled .parser_enabled .intent_model .answer_model .daily_cost_cap_usd
async def role_overrides(db) -> dict[str, frozenset[str]]
async def is_enabled(db) -> bool   # hub.enabled; every tick/handler checks this first
async def flag(db, name) -> bool   # hub.enabled AND hub.flags[name]
```
`hub.flags` defaults:

| Flag | Default |
|---|---|
| `intake` | False |
| `dashboard_sync` | **True** (only acts on hub-live orders) |
| `customer_tracking_message` | False |
| `balance_receipt` | False |
| `balance_chase` | False |
| `auto_book_shipment` | False |
| `sales_mira_context` | False |
| `reactions` | False |
| `ephemeral` | True |

Add new flags by reading `h.flag("x")`. An unknown flag is False. Env (not in config): `TELEGRAM_OPS_BOT_TOKEN` and
`TELEGRAM_OPS_WEBHOOK_SECRET`.

## 3. Staff and permissions (`app.services.ops.staff`)
```python
PERMISSIONS: dict[str, frozenset[str]]   # non-transition permissions (below); transitions use stages.TRANSITIONS
def can(staff, permission, overrides=None) -> bool      # staff needs .roles and .active; founder = all
def roles_for(permission, overrides=None) -> frozenset | None
def denied_message(permission, overrides=None) -> str   # "Only Payments can confirm this"
async def get_by_telegram_id(db, telegram_user_id, *, active_only=True) -> OpsStaff | None
async def get_by_key(db, key) -> OpsStaff | None        # key = owed-task owner string (sayali, hitesh, piyush, father, founder)
async def get_by_agent_id(db, agent_id) -> OpsStaff | None
async def resolve(db, *, telegram_user_id=None, key=None, agent_id=None) -> OpsStaff | None
async def list_active(db) / unlinked(db) -> list[OpsStaff]   # unlinked = active without telegram id (onboarding list)
async def link_telegram(db, staff, telegram_user_id, username=None, *, commit=True) -> OpsStaff  # ValueError if taken
async def seed_staff(db, *, commit=True) -> list[OpsStaff]  # idempotent; NOT auto-run
def describe(staff) -> dict                             # API-safe (no phone)
```
- Roles: `founder`, `payments`, `production`, `dispatch`, `sales`, `viewer`. `"*"` means any active non-viewer.
- Non-transition permissions:

  | Permission | Who |
  |---|---|
  | `note`, `photo`, `file` | `*` |
  | `view` | `*` + viewer |
  | `payment_confirm`, `payment_reject`, `cod_approve` | payments |
  | `book_shipment`, `cod_amount`, `courier` | dispatch |
  | `details_chase` | sales |
  | `card_details` | production |
  | `refund`, `discount`, `playbook_approve`, `staff_approve`, `assign`, `setup`, `invite`, `config`, `undo_any` | founder only |

- The seed:

  | Key | Display name | Roles | Language |
  |---|---|---|---|
  | founder | Founder | founder | en |
  | sayali | Sayali | sales + dispatch | mr |
  | hitesh | Hitesh | sales | hi |
  | piyush | Piyush | production | mr |
  | father | **Kaka** | payments | mr |

  Agents are linked by exact name where one exists (Sayali, Hitesh, Father). The shared `Admin` login is deliberately
  not linked to the founder.

## 4. Stage machine (`app.services.ops.stages`, pure)
```python
STAGES, SIDE_STAGES, ALL_STAGES, TERMINAL, ACTIVE, PRE_SHIP
STAGE_LABELS[stage] -> (emoji, "CAPS WORD")     STAGE_TOPIC[stage] -> hub topic key     STAGE_OWNER_ROLES[stage] -> roles
STAGE_ORDER_STATUS[stage] -> orders.status | None      STATUS_RANK      def status_after(current, target) -> str
@dataclass OrderFacts(...)   # .total_paid .balance .is_cod .is_paid .full_service .intl
@dataclass StageState(stage, version=1, flags={}, held_from_stage=None, hold_reason=None);  StageState.of(row)
@dataclass Transition(name, label, from_stages, to_stage, allowed_roles, auto, undo_window_s, guard, requires,
                      set_flags, param_flags, style, primary, toast, effects)
TRANSITIONS, BY_NAME, get(name)
def check(state, facts, name, params=None) -> Verdict(ok, code, message, to_stage)
def resolve_target(t, state, facts, params=None) -> str
def available_transitions(state, facts, roles=None, *, include_auto_only=False, allowed=None) -> list[Transition]
def role_allowed(roles, t, *, active=True) -> bool       def is_system_only(t) -> bool
def denied_message(t) -> str          def apply_flags(t, flags, params) -> dict
def infer_stage(facts, flags=None) -> str                 # intake / cutover triage
def stage_for_dashboard_status(status, current_stage) -> str | None
def effective_flags(flags, facts) -> dict
```
Transitions:

| name | from | to | roles (+founder) | auto | needs |
|---|---|---|---|---|---|
| paid | awaiting_payment | details? → card/design/rfp : awaiting_details | payments | ✓ | guard is_paid |
| details | awaiting_details | awaiting_card / design / ready_for_production | sales | ✓ | guard details_present |
| card_in | awaiting_card | design / ready_for_production | production, dispatch | ✓ | sets card_received |
| design_ok | design | ready_for_production | sales, production | | sets design_approved |
| start | ready_for_production | in_production | production | | |
| made | in_production | awaiting_balance / ready_to_ship | everyone | | optional `photo_file_id` |
| settle | made | awaiting_balance / ready_to_ship | system only | ✓ | |
| bal_paid | awaiting_balance | ready_to_ship | payments | ✓ | guard balance ≤ 0 |
| cod_ok | awaiting_balance | ready_to_ship | payments | | optional `cod_amount`; sets cod_approved |
| book | ready_to_ship | label_ready | dispatch | ✓ | `awb` (+`courier`) → flags |
| packed | ready_to_ship, label_ready | packed | everyone | | optional awb/courier |
| shipped | label_ready, packed | shipped | everyone | | guard: balance clear or COD/cod_approved, and an AWB (param, flag or order) |
| delivered | shipped | delivered | dispatch | ✓ | |
| hold | any active except on_hold/refund_requested | on_hold | sales | | `reason` |
| problem | awaiting_card, design, ready_for_production, in_production | on_hold | production | | `reason` |
| resume | on_hold, refund_requested | held_from_stage | sales, production | | guard can_resume |
| return | shipped, delivered | returned | dispatch | | |
| refund_req | active + delivered (not refund_requested) | refund_requested | sales, payments | | |
| cancel | pre-ship, on_hold, refund_requested, returned | cancelled | founder only | | |

- `orders.status` is moved forward only, via `STAGE_ORDER_STATUS` and `status_after`. The `quality_check`,
  `ready_to_ship`, `design_*` and `refunded` values are never written (see core.md).
- `shipped` also writes `orders.tracking_number` and `courier` from the AWB. Before handover the AWB lives only in
  `flags.awb`, because Mira's customer context exposes `orders.tracking_number`.

## 5. Engine (`app.services.ops.engine`)
```python
@dataclass(frozen=True) Actor(kind="system", staff=None, agent_id=None)
    Actor.of(staff) | Actor.system() | Actor.webhook() | Actor(kind="mira")   # mira is always refused (proposals only)
@dataclass(frozen=True) ApplyResult(ok, code, message, order_id, order_number, transition, from_stage, to_stage,
                                    version, event_id, undo_until)
    # code: ok stale not_found not_live unknown_transition wrong_stage missing_param guard_failed forbidden
    #       undo_expired undo_invalid ;  message = the toast to show
async def apply(db, order_id, transition, actor, *, params=None, source="telegram", expected_version=None,
                note=None, overrides=None, commit=True, now=None) -> ApplyResult
async def undo(db, event_id, actor, *, source="telegram", overrides=None, commit=True, now=None) -> ApplyResult
    # within undo_window_s (staff taps only; system/webhook moves have no undo), only if state.version unchanged,
    # by the same staff or 'undo_any' (founder); restores ops state + orders.status/timestamps/tracking exactly
async def adopt(db, order_id, actor, *, stage=None, flags=None, source="system", commit=True, now=None) -> ApplyResult
    # make an order hub-live (stage defaults to infer_stage); idempotent; never touches orders.*
async def record(db, order_id, kind, actor, *, source="telegram", note=None, payload=None, commit=True, now=None) -> int
async def enqueue_outbox(db, method, chat_id, payload, *, thread_id=None, order_id=None, dedupe_key=None,
                         priority=5, meta=None, not_before=None, channel="telegram") -> int | None  # None = dedupe hit
def set_order_status(order, new_status, now=None) -> bool   # update_status timestamp semantics
async def record_dashboard_status_change(db, order, old_status, new_status, *, agent_id, note=None, now=None)
```
- `source` is one of telegram, board, dashboard, whatsapp, system. `actor.kind` is one of staff, mira, system,
  customer, webhook, agent.
- Locks: `apply`, `undo` and `adopt` lock `orders` then `ops_order_state` (`FOR UPDATE`). Lock in the same order if
  you lock both.

### Effect-hook registry
```python
EffectContext(db, order, state, event, transition, actor, params, source, from_stage, to_stage, facts, extra)
def register_effect(transition, fn) -> fn     # transition name | "*" (every transition) | "undo" | "adopt"
def effect(transition)                        # decorator
def clear_effects(transition=None)            # tests
PLUGIN_MODULES = ("app.services.ops.flows", "app.services.ops.intake", "app.services.ops.bridges",
                  "app.services.ops.reminders", "app.services.ops.memory", "app.services.ops.telegram.outbox",
                  "app.services.ops.brain.agent")
def load_plugins(force=False) -> list[str]
```
- Effects run inside the apply transaction, after the event row is flushed (`ctx.event.id` is set). If an effect
  raises, the whole tap rolls back.
- Keep effects to DB writes: outbox rows, `ops_tg_messages` bookkeeping, tasks.
- **Registration without editing shared files:** put a `def register() -> None` (idempotent) in one of the
  `PLUGIN_MODULES`. The engine imports them once per process before the first effect runs; absent modules are skipped.
  Call `engine.register_effect` and/or `actions.register_executor` from it.

Typical card re-render effect (flows):
```python
def register():
    engine.register_effect("*", _rerender)
async def _rerender(ctx):
    hub = await config.hub(ctx.db)
    await engine.enqueue_outbox(ctx.db, "editMessageText", hub.chat_id, {...}, order_id=ctx.order.id,
                                dedupe_key=f"card:{ctx.order.id}:v{ctx.state.version}", meta={"kind": "order_card"})
```

## 6. Proposals (`app.services.ops.actions`)
```python
def new_action_id() -> str      # 8 chars lower-case base32 [a-z2-7]
async def create(db, kind, *, order_id=None, params=None, proposed_by="mira", allowed_roles=("founder",),
                 ttl=timedelta(hours=24), commit=True, now=None) -> OpsAction
async def decide(db, action_id, staff, choice, *, execute=True, commit=True, now=None) -> Decision
    # Decision(ok, code, message, action, result); code: executed confirmed rejected alt expired forbidden
    #   not_pending not_found failed. 'yes' runs the executor in a SAVEPOINT; a refused/failed executor → 'failed'
async def expire_due(db, *, now=None, commit=True) -> list[str]
async def pending_for(db, *, order_id=None, kind=None) -> list[OpsAction]
def register_executor(kind, fn)  # fn(db, action, decider) -> dict ; raise ActionRefused(msg, code) to refuse
def may_decide(staff, action) -> bool
```
Built-in kind `"transition"`: `params = {"transition": name, "params": {...}, "expected_version": n, "note": ..}`. It runs
`engine.apply` as the decider, so roles are checked again.

## 7. Read models (`app.services.ops.queries`, read-only)
```python
def order_facts(order, customer=None) -> OrderFacts       # never lazy-loads
async def facts_for(db, order_id) -> (Order, OrderFacts, OpsOrderState | None) | None
def phone_digits(text) -> str | None      # last 10 digits
def canonical_phone(text) -> str | None   # '+91…' via app.utils.phone
def classify_query(text) -> ("code"|"phone"|"name"|"empty", value)
async def find_orders(db, query, *, live_only=False, limit=10) -> list[OrderHit]   # live first, newest first
    # code: CC-2611-0042 | cc 2611 42 | 2611-0042 | 0042 ; phone: any format (last 10 digits of customers.phone or
    # orders.shipping_phone) ; name: customers.name / shipping_name ILIKE
async def order_by_number(db, order_number) -> Order | None
async def get_state(db, order_id, *, for_update=False) -> OpsOrderState | None
async def is_hub_live(db, order_id) -> bool
async def queue(db, stage, *, limit=100) -> list[QueueItem]          # live, oldest stage_since first
async def counts_by_stage(db) -> dict[str, int]
async def my_tasks(db, staff, *, limit=50) -> list[QueueItem]        # assigned to them, or unassigned in a stage they own
async def timeline(db, order_id, *, limit=100) -> list[TimelineEntry]   # oldest first
```
Balance is `amount − advance_paid − balance_paid`, which equals `Order.balance_due`. A FULL payment sets
`advance_paid = amount`.

## 8. Cards (`app.services.ops.cards`, pure)
`Line(text, icon="", kind="text"|"what"|"money"|"customer"|"blocker"|"meta", bold=False, link=None)`.
`Button(label, kind="transition"|"action"|"nav"|"url"|"web_app", arg, style=None, order_number=None, version=None)`
with `.callback_data()`. `Card(title, stage, badge, lines, buttons(rows), order_id, version, mention_staff_keys)` with
`.stage_word` and `.flat_buttons()`. Helpers: `rows(buttons, per_row=2)`, `money(amount, currency)`,
`transition_button(t, facts, state)`, `example_order_card(facts, state)` (illustration only; flows owns the real
builders and the HTML render).

## 9. Telegram (`app.services.ops.telegram`)
**`callbacks.py`**
```python
encode_transition(order_number, transition, version) -> "t1:<order>:<transition>:<version>"
encode_action(action_id, choice) -> "a1:<id>:<yes|no|alt>"
encode_nav(kind, arg="") -> "n1:<kind>:<arg>"        # arg may contain ':'
encode(cb) ; decode(data) -> TransitionCb | ActionCb | NavCb | None    # never raises; ≤ 64 bytes enforced (ValueError)
```
Suggested nav kinds:

| Kind | Purpose |
|---|---|
| `det` | details |
| `card` | card details (on demand) |
| `tl` | timeline |
| `asg` | assign |
| `snz` | snooze |
| `undo` | arg = event id |
| `pick` | choose among orders |

**`client.py`.** `TelegramClient(token, *, base_url, timeout=15, transport=None, http=None)` and
`TelegramClient.from_env()` (env `TELEGRAM_OPS_BOT_TOKEN`).
- Methods:
  - `call(method, **params)`;
  - `send_message`, `edit_message_text`, `edit_message_reply_markup`, `answer_callback_query` (text trimmed to 200);
  - `delete_message`, `pin_chat_message`, `set_message_reaction`;
  - `send_document`, `send_photo` (str file_id/URL, bytes, or `(filename, bytes[, mime])` tuple → multipart);
  - `get_file`, `download_file(file_path)`;
  - `create_forum_topic`, `edit_forum_topic`;
  - `set_my_commands`, `set_webhook`, `get_webhook_info`, `get_me`.
- Extra Bot API params pass through `**extra`, e.g. `ephemeral_message_parameters`, `reply_parameters`,
  `link_preview_options`, `disable_notification`.
- Errors (all `TelegramError(method, description, error_code, parameters)`):
  - `RetryAfter.retry_after` and `ChatMigrated.migrate_to_chat_id`;
  - `MessageNotModified` (a subclass of `BadRequest`; treat it as success);
  - `BadRequest`, `Unauthorized`, `Forbidden`, `NotFound`, `Conflict`, `ServerError`, `NetworkError`.
- The token is redacted everywhere: `redact()`, plus an httpx/httpcore log filter installed on construction.

**`fake.py`.** `FakeBot()` is a `TelegramClient` with no network.
- Inspection and setup: `.calls` is a list of `(method, params)`; `.sent(method)`; `.messages[(chat_id, message_id)]`;
  `.fail_next(method, exc)`; `.add_file(file_id, bytes)`; `.webhook`; `.commands`; `.reset()`.
- Message ids increment per chat. An identical edit raises `MessageNotModified`. A missing message raises `BadRequest`.
- **Use it in every test. No test may construct a real client against api.telegram.org.**

## 10. Tests: getting a DB session
```python
from app.core.database import Base, async_session_maker, engine
_ISOLATED = bool(engine.url.database and engine.url.database.endswith("_customer_pilot_test"))
pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason="Disposable PostgreSQL required")]

@pytest_asyncio.fixture
async def db():
    assert _ISOLATED
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    config.invalidate(); engine_mod.clear_effects()
    async with async_session_maker() as s:
        yield s
```
- Run with `scripts/test.sh --root /opt/carboncraft-worktrees/ops-<ws> tests/test_ops_<ws>_*.py` and `--changed`.
- Tables are truncated per test **file**, not per test, so use unique order numbers and staff keys (see
  `tests/test_ops_core_postgres.py`: `mk_order`, `mk_staff`, `mk_agent`).
- Pure tests need no DB.
- Use fake data only: phones `+9190xxxxxxxx`, emails `@invalid.test`.

## 11. Worker ticks (gateway adds these; core did not)
Append to `WorkerSettings.cron_jobs` in `backend/app/queue/worker.py` (append-only, minimal hunk):
```python
from app.services.ops.telegram.outbox import ops_outbox_tick_task      # async def ops_outbox_tick_task(ctx) -> None
from app.services.ops.reminders import ops_minute_tick_task
cron(ops_outbox_tick_task, second=set(range(60)), unique=True, timeout=55),   # every second, time-budgeted
cron(ops_minute_tick_task, second=5, unique=True, timeout=55),               # every minute
```
- Each task opens its own session (`async with async_session_maker() as db:`). Its first line must be
  `if not await config.is_enabled(db): return`.
- `unique=True` stops overlapping runs. Keep each run under its timeout; the outbox drains within a time budget.
- Expire proposals from the minute tick: `await actions.expire_due(db)`.

## 12. Dashboard path (done in core)
- `OrderService.update_status(order_id, status, notes=None, agent_id=None)` and
  `add_tracking(order_id, tracking_number, courier="Delhivery", agent_id=None)` call
  `engine.record_dashboard_status_change` before their commit.
- `PATCH /admin/orders/{id}/status` and `PATCH /admin/orders/{id}/tracking` pass `current_agent.id`.
- It writes the `order_audit_logs` `status_changed` row (always) and an `ops_order_events` `status_change` row with
  `source=dashboard`, inside a SAVEPOINT that never breaks the PATCH.
- If the order is hub-live (and `dashboard_sync` is on), it also moves the stage by `stages.stage_for_dashboard_status`.
- No other behaviour changed.

## 11. Added by the orchestrator before Stage-2 (frozen)
- `app.services.ops.telegram.registry`: the handler registry. It provides `UpdateContext`, `on_callback(prefix)`,
  `on_command(name, scopes, ephemeral, description, permission, in_menu)`, `on_message(priority, name, chats)` and
  `on_event(kind)`. The gateway builds contexts and dispatches. Flows, brain and board only register, from their plugin
  `register()`.
- `app.services.ops.scheduler`: the periodic-job registry. It provides `every_minute(name)`, `daily(name, at="HH:MM")`
  in IST, and `run_minute(db, now)`. The arq `ops_minute_tick` job, owned by the gateway, calls `run_minute`. Everyone
  else registers jobs.
- `PLUGIN_MODULES` gained `app.services.ops.board`, `app.services.ops.digest` and `app.services.ops.telegram.dispatcher`.
  The gateway must call `engine.load_plugins()` before dispatching updates, so handlers are registered in the web
  process too, not only before effects.

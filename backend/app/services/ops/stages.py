"""Ops stage machine (ARCHITECTURE.md §4). Pure: no IO, no ORM imports, exhaustively unit-tested.

Vocabulary
- stage: fine-grained ops position of one order (ops_order_state.stage).
- transition: a named move between stages (the `name` is what callback_data `t1:<order>:<name>:<version>` carries).
- facts: OrderFacts, a read-only snapshot of the order (money, details, service) built by queries.order_facts().
- state: StageState, a snapshot of ops_order_state (stage, version, flags, held_from_stage).

orders.status mapping (conservative, see docs/ops-hub/core.md "OrderStatus reader audit"): only the values existing
readers already handle are written. quality_check / ready_to_ship / design_* / refunded are never written by the hub.
The engine only ever moves orders.status *forward* (rank) or to cancelled; undo restores the exact previous value.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import Decimal
from typing import Any, Callable, Iterable, Mapping, Optional, Sequence
from uuid import UUID

# ---------------------------------------------------------------- roles
FOUNDER, PAYMENTS, PRODUCTION, DISPATCH, SALES, VIEWER = "founder", "payments", "production", "dispatch", "sales", "viewer"
ROLES = (FOUNDER, PAYMENTS, PRODUCTION, DISPATCH, SALES, VIEWER)
EVERYONE = "*"  # any active staff member holding at least one role other than viewer
ROLE_LABELS = {FOUNDER: "Founder", PAYMENTS: "Payments", PRODUCTION: "Production", DISPATCH: "Dispatch",
               SALES: "Sales", VIEWER: "Viewer", EVERYONE: "the team"}

# ---------------------------------------------------------------- stages
STAGES = ("awaiting_payment", "awaiting_details", "awaiting_card", "design", "ready_for_production", "in_production",
          "made", "awaiting_balance", "ready_to_ship", "label_ready", "packed", "shipped", "delivered")
SIDE_STAGES = ("on_hold", "returned", "refund_requested", "cancelled")
ALL_STAGES = STAGES + SIDE_STAGES
TERMINAL = frozenset({"delivered", "cancelled"})
PRE_SHIP = frozenset(STAGES[:STAGES.index("shipped")])
ACTIVE = frozenset(ALL_STAGES) - TERMINAL

# emoji + one CAPS word for card line 1
STAGE_LABELS = {
    "awaiting_payment": ("💳", "PAYMENT"), "awaiting_details": ("📝", "DETAILS"), "awaiting_card": ("📮", "CARD PICKUP"),
    "design": ("🎨", "DESIGN"), "ready_for_production": ("🧾", "QUEUED"), "in_production": ("🏭", "MAKING"),
    "made": ("✨", "MADE"), "awaiting_balance": ("💰", "BALANCE DUE"), "ready_to_ship": ("📦", "READY TO SHIP"),
    "label_ready": ("🏷️", "LABEL READY"), "packed": ("🎁", "PACKED"), "shipped": ("🚚", "SHIPPED"),
    "delivered": ("✅", "DELIVERED"), "on_hold": ("⏸️", "ON HOLD"), "returned": ("↩️", "RETURNED"),
    "refund_requested": ("💸", "REFUND ASKED"), "cancelled": ("✖️", "CANCELLED"),
}

# Default topic per stage (keys of ops_config.hub.topics). Flows may override; this is the contract default.
STAGE_TOPIC = {
    "awaiting_payment": "payments", "awaiting_details": "design", "awaiting_card": "pickups", "design": "design",
    "ready_for_production": "production", "in_production": "production", "made": "production",
    "awaiting_balance": "payments", "ready_to_ship": "dispatch", "label_ready": "dispatch", "packed": "dispatch",
    "shipped": "dispatch", "delivered": "dispatch", "on_hold": "escalations", "returned": "pickups",
    "refund_requested": "refunds", "cancelled": "refunds",
}

# Roles who "own" the next move in a stage (my_tasks, @mentions). Founder sees everything separately.
STAGE_OWNER_ROLES = {
    "awaiting_payment": (PAYMENTS,), "awaiting_details": (SALES,), "awaiting_card": (PRODUCTION, DISPATCH),
    "design": (SALES, PRODUCTION), "ready_for_production": (PRODUCTION,), "in_production": (PRODUCTION,),
    "made": (PRODUCTION,), "awaiting_balance": (PAYMENTS,), "ready_to_ship": (DISPATCH,), "label_ready": (DISPATCH,),
    "packed": (DISPATCH,), "shipped": (DISPATCH,), "delivered": (), "on_hold": (FOUNDER, SALES),
    "returned": (DISPATCH,), "refund_requested": (FOUNDER,), "cancelled": (),
}

# ---------------------------------------------------------------- orders.status mapping
# Coarse status for each stage; None = this stage never changes orders.status.
STAGE_ORDER_STATUS: dict[str, Optional[str]] = {
    "awaiting_payment": "pending", "awaiting_details": "advance_received",
    "awaiting_card": "confirmed", "design": "confirmed", "ready_for_production": "confirmed",
    "in_production": "in_production", "made": "in_production", "awaiting_balance": "in_production",
    "ready_to_ship": "in_production", "label_ready": "in_production", "packed": "in_production",
    "shipped": "shipped", "delivered": "delivered", "cancelled": "cancelled",
    "on_hold": None, "returned": None, "refund_requested": None,
}
STATUS_RANK = {"pending": 0, "advance_received": 1, "confirmed": 2, "design_pending": 2, "design_approved": 2,
               "in_production": 3, "quality_check": 3, "ready_to_ship": 3, "shipped": 4, "delivered": 5}
CLOSED_STATUSES = frozenset({"cancelled", "refunded"})


def status_after(current: str, target: Optional[str]) -> str:
    """orders.status after moving towards `target`: forward only; cancelled always wins; closed stays closed."""
    if target is None or current in CLOSED_STATUSES:
        return current
    if target in CLOSED_STATUSES:
        return target
    return target if STATUS_RANK.get(target, -1) > STATUS_RANK.get(current, -1) else current


# ---------------------------------------------------------------- facts and state snapshots
@dataclass(frozen=True)
class OrderFacts:
    """Read-only snapshot of an order. Money in the order's currency. Built by queries.order_facts()."""
    order_id: Optional[UUID] = None
    order_number: Optional[str] = None
    status: str = "pending"
    payment_status: str = "pending"
    currency: str = "INR"
    amount: Decimal = Decimal("0")
    advance_paid: Decimal = Decimal("0")
    balance_paid: Decimal = Decimal("0")
    service_type: str = "diy"
    card_details_submitted: bool = False
    tracking_number: Optional[str] = None
    courier: Optional[str] = None
    pickup_requested: bool = False
    shipping_country: str = "IN"
    customer_name: Optional[str] = None
    phone: Optional[str] = None
    card_type: Optional[str] = None
    card_design: Optional[str] = None
    card_quantity: Optional[int] = None
    created_at: Optional[datetime] = None
    confirmed_at: Optional[datetime] = None

    @property
    def total_paid(self) -> Decimal:
        return (self.advance_paid or Decimal("0")) + (self.balance_paid or Decimal("0"))

    @property
    def balance(self) -> Decimal:
        """amount − advance_paid − balance_paid (Order.balance_due). A FULL payment sets advance_paid = amount."""
        return (self.amount or Decimal("0")) - self.total_paid

    @property
    def is_cod(self) -> bool:
        return self.payment_status == "cod"

    @property
    def is_paid(self) -> bool:
        """Some money is verified (advance, full or a COD order's advance)."""
        return self.total_paid > 0 or self.payment_status in ("advance_paid", "fully_paid")

    @property
    def full_service(self) -> bool:
        return self.service_type == "full_service"

    @property
    def intl(self) -> bool:
        return (self.shipping_country or "IN") != "IN"


@dataclass(frozen=True)
class StageState:
    """Snapshot of ops_order_state used by the pure functions."""
    stage: str
    version: int = 1
    flags: Mapping[str, Any] = field(default_factory=dict)
    held_from_stage: Optional[str] = None
    hold_reason: Optional[str] = None

    @classmethod
    def of(cls, row: Any) -> "StageState":
        return cls(stage=row.stage, version=row.version or 1, flags=dict(row.flags or {}),
                   held_from_stage=row.held_from_stage, hold_reason=row.hold_reason)


def effective_flags(flags: Mapping[str, Any], facts: OrderFacts) -> dict[str, Any]:
    """Order-derived defaults overlaid with explicit ops flags (explicit always wins)."""
    out: dict[str, Any] = {"full_service": facts.full_service, "intl": facts.intl, "needs_design_approval": False,
                           "card_received": False, "cod_approved": False}
    out.update({k: v for k, v in (flags or {}).items() if v is not None})
    return out


# ---------------------------------------------------------------- transitions
AFTER_PAYMENT, AFTER_DETAILS, AFTER_CARD, AFTER_MADE, RESUME = "@after_payment", "@after_details", "@after_card", "@after_made", "@resume"


@dataclass(frozen=True)
class Transition:
    name: str                                  # ≤ 10 chars, [a-z_]; used in callback_data
    label: str                                 # short English + emoji button label
    from_stages: frozenset[str]
    to_stage: str                              # a stage, or one of the @resolvers above
    allowed_roles: frozenset[str]              # FOUNDER is always allowed in addition; empty + auto = system-only
    auto: bool = False                         # the system (webhook/worker, Actor.system) may perform it alone
    undo_window_s: int = 60
    guard: Optional[str] = None                # key into GUARDS
    requires: tuple[str, ...] = ()             # params that must be present (non-empty)
    set_flags: Mapping[str, Any] = field(default_factory=dict)
    param_flags: Mapping[str, str] = field(default_factory=dict)  # params[k] -> flags[v]
    style: Optional[str] = None                # success | danger | primary (Bot API 9.4 button style)
    primary: bool = False                      # the card's primary button
    toast: str = ""                            # past tense, e.g. "Marked made"
    effects: tuple[str, ...] = ()              # declared side effects (documentation; hooks via engine.register_effect)


def _t(name: str, label: str, frm: Iterable[str], to: str, roles: Iterable[str] = (), **kw: Any) -> Transition:
    return Transition(name=name, label=label, from_stages=frozenset(frm), to_stage=to, allowed_roles=frozenset(roles), **kw)


_HOLDABLE = ACTIVE - {"on_hold", "refund_requested"}
TRANSITIONS: tuple[Transition, ...] = (
    _t("paid", "✅ Payment OK", {"awaiting_payment"}, AFTER_PAYMENT, {PAYMENTS}, auto=True, guard="is_paid",
       style="success", primary=True, toast="Payment confirmed", effects=("render",)),
    _t("details", "📝 Details in", {"awaiting_details"}, AFTER_DETAILS, {SALES}, auto=True, guard="details_present",
       style="success", primary=True, toast="Details marked in"),
    _t("card_in", "📮 Card received", {"awaiting_card"}, AFTER_CARD, {PRODUCTION, DISPATCH}, auto=True,
       set_flags={"card_received": True}, style="success", primary=True, toast="Card marked received"),
    _t("design_ok", "🎨 Design approved", {"design"}, "ready_for_production", {SALES, PRODUCTION},
       set_flags={"design_approved": True}, style="success", primary=True, toast="Design approved"),
    _t("start", "🏭 Start", {"ready_for_production"}, "in_production", {PRODUCTION}, style="primary", primary=True,
       toast="Started"),
    _t("made", "✨ Made", {"in_production"}, AFTER_MADE, {EVERYONE}, param_flags={"photo_file_id": "made_photo"},
       style="success", primary=True, toast="Marked made", effects=("render", "balance_chase[flag]")),
    _t("settle", "➡️ Next", {"made"}, AFTER_MADE, (), auto=True, toast="Moved on"),
    _t("bal_paid", "💰 Balance paid", {"awaiting_balance"}, "ready_to_ship", {PAYMENTS}, auto=True, guard="balance_clear",
       style="success", primary=True, toast="Balance marked paid", effects=("balance_receipt[flag]",)),
    _t("cod_ok", "🤝 Approve COD", {"awaiting_balance"}, "ready_to_ship", {PAYMENTS}, set_flags={"cod_approved": True},
       param_flags={"cod_amount": "cod_amount"}, style="primary", toast="COD approved"),
    _t("book", "🏷️ Book shipment", {"ready_to_ship"}, "label_ready", {DISPATCH}, auto=True, requires=("awb",),
       param_flags={"awb": "awb", "courier": "awb_courier"}, style="primary", primary=True, toast="Shipment booked",
       effects=("auto_book[flag]",)),
    _t("packed", "🎁 Packed", {"ready_to_ship", "label_ready"}, "packed", {EVERYONE},
       param_flags={"awb": "awb", "courier": "awb_courier"}, style="success", primary=True, toast="Marked packed"),
    _t("shipped", "🚚 Shipped", {"label_ready", "packed"}, "shipped", {EVERYONE}, guard="can_ship",
       param_flags={"awb": "awb", "courier": "awb_courier"}, style="success", primary=True, toast="Marked shipped",
       effects=("customer_tracking[flag]",)),
    _t("delivered", "✅ Delivered", {"shipped"}, "delivered", {DISPATCH}, auto=True, style="success", primary=True,
       toast="Marked delivered"),
    _t("hold", "⏸️ Hold", _HOLDABLE, "on_hold", {SALES}, requires=("reason",), style="danger", toast="Put on hold"),
    _t("problem", "⚠️ Problem", {"awaiting_card", "design", "ready_for_production", "in_production"}, "on_hold",
       {PRODUCTION}, requires=("reason",), style="danger", toast="Problem raised", effects=("escalate",)),
    _t("resume", "▶️ Resume", {"on_hold", "refund_requested"}, RESUME, {SALES, PRODUCTION}, guard="can_resume",
       style="primary", primary=True, toast="Resumed"),
    _t("return", "↩️ Returned", {"shipped", "delivered"}, "returned", {DISPATCH}, style="danger", toast="Marked returned"),
    _t("refund_req", "💸 Refund asked", (ACTIVE | {"delivered"}) - {"refund_requested"}, "refund_requested",
       {SALES, PAYMENTS}, style="danger", toast="Refund request logged", effects=("escalate",)),
    _t("cancel", "✖️ Cancel", PRE_SHIP | {"on_hold", "refund_requested", "returned"}, "cancelled", (), style="danger",
       toast="Order cancelled"),
)
BY_NAME: dict[str, Transition] = {t.name: t for t in TRANSITIONS}
# transitions that remember where they came from (resume target)
REMEMBERS_ORIGIN = frozenset({"hold", "problem", "refund_req"})


def get(name: str) -> Optional[Transition]:
    return BY_NAME.get(name)


# ---------------------------------------------------------------- guards
Guard = Callable[[StageState, OrderFacts, Optional[Mapping[str, Any]]], Optional[str]]


def _g_is_paid(state: StageState, facts: OrderFacts, params: Optional[Mapping[str, Any]]) -> Optional[str]:
    return None if facts.is_paid else "No verified payment on this order yet"


def _g_details(state: StageState, facts: OrderFacts, params: Optional[Mapping[str, Any]]) -> Optional[str]:
    return None if facts.card_details_submitted else "Customer has not submitted card details yet"


def _g_balance_clear(state: StageState, facts: OrderFacts, params: Optional[Mapping[str, Any]]) -> Optional[str]:
    return None if facts.balance <= 0 else f"Balance still due: {facts.currency} {facts.balance:,.0f}"


def _awb(state: StageState, facts: OrderFacts, params: Optional[Mapping[str, Any]]) -> Optional[str]:
    return (params or {}).get("awb") or state.flags.get("awb") or facts.tracking_number


def _g_can_ship(state: StageState, facts: OrderFacts, params: Optional[Mapping[str, Any]]) -> Optional[str]:
    flags = effective_flags(state.flags, facts)
    if facts.balance > 0 and not facts.is_cod and not flags.get("cod_approved"):
        return f"Balance due {facts.currency} {facts.balance:,.0f}: collect it or approve COD first"
    if params is not None and not _awb(state, facts, params):  # preview (params None) shows the button; tap needs an AWB
        return "Tracking number (AWB) needed to mark shipped"
    return None


def _g_can_resume(state: StageState, facts: OrderFacts, params: Optional[Mapping[str, Any]]) -> Optional[str]:
    return None if state.held_from_stage in ALL_STAGES else "Nothing to resume to; pick the stage on the board"


GUARDS: dict[str, Guard] = {"is_paid": _g_is_paid, "details_present": _g_details, "balance_clear": _g_balance_clear,
                            "can_ship": _g_can_ship, "can_resume": _g_can_resume}


# ---------------------------------------------------------------- resolution and checks
def _after_card(flags: Mapping[str, Any]) -> str:
    return "design" if flags.get("needs_design_approval") and not flags.get("design_approved") else "ready_for_production"


def _after_details(flags: Mapping[str, Any]) -> str:
    if flags.get("full_service") and not flags.get("card_received"):
        return "awaiting_card"
    return _after_card(flags)


def resolve_target(t: Transition, state: StageState, facts: OrderFacts, params: Optional[Mapping[str, Any]] = None) -> str:
    """Concrete destination stage of `t` from `state` (flags after this transition's own set_flags)."""
    flags = effective_flags({**dict(state.flags), **dict(t.set_flags)}, facts)
    if t.to_stage == AFTER_PAYMENT:
        return _after_details(flags) if facts.card_details_submitted else "awaiting_details"
    if t.to_stage == AFTER_DETAILS:
        return _after_details(flags)
    if t.to_stage == AFTER_CARD:
        return _after_card(flags)
    if t.to_stage == AFTER_MADE:
        cleared = facts.balance <= 0 or facts.is_cod or flags.get("cod_approved")
        return "ready_to_ship" if cleared else "awaiting_balance"
    if t.to_stage == RESUME:
        return state.held_from_stage or state.stage
    return t.to_stage


@dataclass(frozen=True)
class Verdict:
    ok: bool
    code: str = "ok"          # ok, unknown_transition, wrong_stage, missing_param, guard_failed
    message: str = ""
    to_stage: Optional[str] = None


def check(state: StageState, facts: OrderFacts, name: str, params: Optional[Mapping[str, Any]] = None) -> Verdict:
    """Stage + params + guard validation (roles are checked by staff.can / the engine)."""
    t = BY_NAME.get(name)
    if t is None:
        return Verdict(False, "unknown_transition", f"Unknown action {name!r}")
    if state.stage not in t.from_stages:
        word = STAGE_LABELS.get(state.stage, ("", state.stage))[1].lower()
        return Verdict(False, "wrong_stage", f"Not possible now: order is at {word}")
    p = dict(params or {})
    missing = [k for k in t.requires if not p.get(k)]
    if missing:
        return Verdict(False, "missing_param", "Needed: " + ", ".join(missing))
    if t.guard:
        reason = GUARDS[t.guard](state, facts, p)
        if reason:
            return Verdict(False, "guard_failed", reason)
    return Verdict(True, to_stage=resolve_target(t, state, facts, p))


def is_system_only(t: Transition) -> bool:
    """Done by the system alone (no human role; founder may still force it)."""
    return t.auto and not t.allowed_roles


def role_allowed(roles: Iterable[str], t: Transition, *, active: bool = True) -> bool:
    """Default-matrix role test (staff.can adds ops_config overrides on top of this)."""
    held = set(roles or ())
    if not active or not held:
        return False
    if FOUNDER in held:
        return True
    if EVERYONE in t.allowed_roles and held - {VIEWER}:
        return True
    return bool(held & t.allowed_roles)


def available_transitions(state: StageState, facts: OrderFacts, roles: Optional[Iterable[str]] = None, *,
                          include_auto_only: bool = False,
                          allowed: Optional[Callable[[Transition], bool]] = None) -> list[Transition]:
    """Buttons for a card: transitions valid from this stage whose guard passes in preview mode (params=None).

    roles=None → do not filter by role (a group card everyone sees); otherwise filter with role_allowed, or with the
    `allowed` predicate when given (use staff.can-based predicates to honour config overrides).
    System-only transitions (no roles, auto) are excluded unless include_auto_only.
    """
    out = []
    for t in TRANSITIONS:
        if state.stage not in t.from_stages:
            continue
        if is_system_only(t) and not include_auto_only:
            continue
        if t.guard and GUARDS[t.guard](state, facts, None):
            continue
        if allowed is not None and not allowed(t):
            continue
        if allowed is None and roles is not None and not role_allowed(roles, t):
            continue
        out.append(t)
    return sorted(out, key=lambda t: (not t.primary, t.style == "danger"))


def denied_message(t: Transition) -> str:
    names = [ROLE_LABELS[r] for r in sorted(t.allowed_roles) if r != EVERYONE] or ["Founder"]
    verb = "confirm this" if t.name in ("paid", "bal_paid", "cod_ok") else "do this"
    return "Only " + " or ".join(names) + " can " + verb


# ---------------------------------------------------------------- intake and dashboard sync
def infer_stage(facts: OrderFacts, flags: Optional[Mapping[str, Any]] = None) -> str:
    """Best initial stage for an order adopted into the hub (intake / cutover triage proposes, a human confirms)."""
    f = effective_flags(flags or {}, facts)
    if facts.status in CLOSED_STATUSES:
        return "cancelled"
    if facts.status == "delivered":
        return "delivered"
    if facts.status == "shipped":
        return "shipped"
    if not facts.is_paid and not facts.is_cod:
        return "awaiting_payment"
    if facts.status == "in_production":
        return "in_production"
    if not facts.card_details_submitted:
        return "awaiting_details"
    return _after_details(f)


def stage_for_dashboard_status(status: str, current_stage: str) -> Optional[str]:
    """Stage a hub-live order should move to when someone changes orders.status on the dashboard. None = keep."""
    if current_stage in TERMINAL:
        return None
    if status in CLOSED_STATUSES:
        return "cancelled"
    if status == "delivered":
        return "delivered"
    if status == "shipped":
        return "shipped" if current_stage != "shipped" else None
    if status == "in_production" and current_stage in ("awaiting_payment", "awaiting_details", "awaiting_card", "design",
                                                       "ready_for_production"):
        return "in_production"
    return None


def apply_flags(t: Transition, flags: Mapping[str, Any], params: Optional[Mapping[str, Any]]) -> dict[str, Any]:
    """New ops flags after `t` (set_flags, then params mapped through param_flags)."""
    out = dict(flags or {})
    out.update(t.set_flags)
    for src, dst in t.param_flags.items():
        value = (params or {}).get(src)
        if value not in (None, ""):
            out[dst] = str(value) if isinstance(value, Decimal) else value
    return out


def with_stage(state: StageState, stage: str) -> StageState:
    return replace(state, stage=stage)


__all__: Sequence[str] = (
    "FOUNDER", "PAYMENTS", "PRODUCTION", "DISPATCH", "SALES", "VIEWER", "EVERYONE", "ROLES", "STAGES", "SIDE_STAGES",
    "ALL_STAGES", "TERMINAL", "ACTIVE", "STAGE_LABELS", "STAGE_TOPIC", "STAGE_OWNER_ROLES", "STAGE_ORDER_STATUS",
    "STATUS_RANK", "status_after", "OrderFacts", "StageState", "effective_flags", "Transition", "TRANSITIONS",
    "BY_NAME", "get", "GUARDS", "resolve_target", "Verdict", "check", "role_allowed", "available_transitions",
    "denied_message", "is_system_only", "infer_stage", "stage_for_dashboard_status", "apply_flags", "with_stage",
)

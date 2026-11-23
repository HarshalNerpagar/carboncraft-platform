"""Ops Hub core, pure parts: stage machine (every transition × stage × role × guard), permissions, callbacks, cards,
phone/code query classification. No database, no network."""
from decimal import Decimal
from types import SimpleNamespace as NS

import pytest

from app.services.ops import cards, stages
from app.services.ops import staff as staff_mod
from app.services.ops.queries import classify_query, phone_digits
from app.services.ops.stages import (ALL_STAGES, BY_NAME, DISPATCH, EVERYONE, FOUNDER, PAYMENTS, PRODUCTION, ROLES, SALES,
                                     TRANSITIONS, VIEWER, OrderFacts, StageState)
from app.services.ops.telegram import callbacks

D = Decimal


def facts(**kw):
    base = dict(order_number="CC-2611-0042", status="confirmed", payment_status="advance_paid", amount=D(4999),
                advance_paid=D(1000), balance_paid=D(0), card_details_submitted=True)
    base.update(kw)
    return OrderFacts(**base)


PAID_FULL = facts(advance_paid=D(4999), payment_status="fully_paid")


def person(*roles, active=True):
    return NS(roles=list(roles), active=active)


# A facts/state pair under which each transition's guard passes (so the stage test isolates the stage rule).
def passing(t):
    f = PAID_FULL
    flags = {}
    held = None
    if t.name == "resume":
        held = "in_production"
    return f, flags, held


PARAMS = {"hold": {"reason": "customer travelling"}, "problem": {"reason": "UV laser down"}, "book": {"awb": "AWB123"},
          "shipped": {"awb": "AWB123"}}


# ---------------------------------------------------------------- structure
def test_catalogue_is_consistent():
    assert len(BY_NAME) == len(TRANSITIONS)
    for t in TRANSITIONS:
        assert t.from_stages and t.from_stages <= set(ALL_STAGES), t.name
        assert t.to_stage in ALL_STAGES or t.to_stage.startswith("@"), t.name
        assert len(t.name) <= 10 and t.name.replace("_", "").isalpha() and t.name.islower(), t.name
        assert t.allowed_roles <= set(ROLES) | {EVERYONE}, t.name
        assert (t.guard is None) or t.guard in stages.GUARDS
        assert t.undo_window_s == 60
        assert t.toast and t.label
        # every transition fits callback_data with a long order number and a big version
        assert len(callbacks.encode_transition("CC-2611-00042", t.name, 999999).encode()) <= 64
    for s in ALL_STAGES:
        assert s in stages.STAGE_LABELS and s in stages.STAGE_TOPIC and s in stages.STAGE_ORDER_STATUS
        assert s in stages.STAGE_OWNER_ROLES
    assert set(stages.STAGE_TOPIC.values()) <= {"today", "payments", "design", "production", "dispatch", "pickups",
                                                  "refunds", "escalations", "team"}


def test_conservative_status_mapping_only_uses_handled_values():
    handled = {"pending", "advance_received", "confirmed", "in_production", "shipped", "delivered", "cancelled"}
    assert {v for v in stages.STAGE_ORDER_STATUS.values() if v} <= handled
    for s in ("made", "awaiting_balance", "ready_to_ship", "label_ready", "packed"):
        assert stages.STAGE_ORDER_STATUS[s] == "in_production"


# ---------------------------------------------------------------- stage rule, exhaustive
@pytest.mark.parametrize("t", TRANSITIONS, ids=lambda t: t.name)
@pytest.mark.parametrize("stage", ALL_STAGES)
def test_every_transition_from_every_stage(t, stage):
    f, flags, held = passing(t)
    v = stages.check(StageState(stage, flags=flags, held_from_stage=held), f, t.name, PARAMS.get(t.name, {}))
    if stage in t.from_stages:
        assert v.ok, (t.name, stage, v)
        assert v.to_stage in ALL_STAGES
    else:
        assert not v.ok and v.code == "wrong_stage"


def test_unknown_transition():
    v = stages.check(StageState("in_production"), PAID_FULL, "teleport")
    assert not v.ok and v.code == "unknown_transition"


# ---------------------------------------------------------------- roles, exhaustive
EXPECTED_ROLES = {
    "paid": {PAYMENTS}, "details": {SALES}, "card_in": {PRODUCTION, DISPATCH}, "design_ok": {SALES, PRODUCTION},
    "start": {PRODUCTION}, "made": {PAYMENTS, PRODUCTION, DISPATCH, SALES}, "settle": set(),
    "bal_paid": {PAYMENTS}, "cod_ok": {PAYMENTS}, "book": {DISPATCH}, "packed": {PAYMENTS, PRODUCTION, DISPATCH, SALES},
    "shipped": {PAYMENTS, PRODUCTION, DISPATCH, SALES}, "delivered": {DISPATCH}, "hold": {SALES},
    "problem": {PRODUCTION}, "resume": {SALES, PRODUCTION}, "return": {DISPATCH}, "refund_req": {SALES, PAYMENTS},
    "cancel": set(),
}


@pytest.mark.parametrize("t", TRANSITIONS, ids=lambda t: t.name)
@pytest.mark.parametrize("role", ROLES)
def test_role_matrix(t, role):
    expected = role == FOUNDER or role in EXPECTED_ROLES[t.name]
    assert staff_mod.can(person(role), t.name) is expected
    assert stages.role_allowed([role], t) is expected


def test_matrix_covers_all_transitions():
    assert set(EXPECTED_ROLES) == set(BY_NAME)


def test_inactive_unknown_and_empty_never_allowed():
    assert not staff_mod.can(person(FOUNDER, active=False), "made")
    assert not staff_mod.can(person(), "made")
    assert not staff_mod.can(None, "made")
    assert not staff_mod.can(person(FOUNDER), "no_such_permission")
    assert not staff_mod.can(person(VIEWER), "note")
    assert staff_mod.can(person(VIEWER), "view")


@pytest.mark.parametrize("perm,roles", [
    ("note", {PAYMENTS, PRODUCTION, DISPATCH, SALES}), ("photo", {PAYMENTS, PRODUCTION, DISPATCH, SALES}),
    ("payment_confirm", {PAYMENTS}), ("payment_reject", {PAYMENTS}), ("cod_approve", {PAYMENTS}),
    ("book_shipment", {DISPATCH}), ("cod_amount", {DISPATCH}), ("courier", {DISPATCH}),
    ("details_chase", {SALES}), ("card_details", {PRODUCTION}),
    ("refund", set()), ("discount", set()), ("playbook_approve", set()), ("undo_any", set()), ("setup", set()),
])
def test_non_transition_permissions(perm, roles):
    for role in ROLES:
        assert staff_mod.can(person(role), perm) is (role == FOUNDER or role in roles), (perm, role)


def test_overrides_replace_roles_but_founder_stays():
    ov = {"made": [PRODUCTION]}
    assert staff_mod.can(person(PRODUCTION), "made", ov)
    assert not staff_mod.can(person(SALES), "made", ov)
    assert staff_mod.can(person(FOUNDER), "made", ov)
    assert staff_mod.denied_message("made", ov) == "Only Production can do this"


def test_denied_messages():
    assert staff_mod.denied_message("paid") == "Only Payments can confirm this"
    assert staff_mod.denied_message("cancel") == "Only Founder can do this"
    assert staff_mod.denied_message("refund") == "Only Founder can approve refunds"
    assert staff_mod.denied_message("design_ok") == "Only Production or Sales can do this"


def test_multi_role_person():
    sayali = person(SALES, DISPATCH)
    assert staff_mod.can(sayali, "book") and staff_mod.can(sayali, "hold") and not staff_mod.can(sayali, "start")


# ---------------------------------------------------------------- guards and resolvers
def test_paid_guard_and_destination():
    unpaid = facts(advance_paid=D(0), payment_status="pending", status="pending", card_details_submitted=False)
    v = stages.check(StageState("awaiting_payment"), unpaid, "paid")
    assert v.code == "guard_failed" and "payment" in v.message.lower()
    paid_no_details = facts(card_details_submitted=False)
    assert stages.check(StageState("awaiting_payment"), paid_no_details, "paid").to_stage == "awaiting_details"
    assert stages.check(StageState("awaiting_payment"), facts(), "paid").to_stage == "ready_for_production"


def test_details_guard_and_routing():
    assert stages.check(StageState("awaiting_details"), facts(card_details_submitted=False), "details").code == "guard_failed"
    fs = facts(service_type="full_service")
    assert stages.check(StageState("awaiting_details"), fs, "details").to_stage == "awaiting_card"
    assert stages.check(StageState("awaiting_details", flags={"card_received": True}), fs, "details").to_stage == "ready_for_production"
    design = StageState("awaiting_details", flags={"needs_design_approval": True})
    assert stages.check(design, facts(), "details").to_stage == "design"
    # explicit flag beats order-derived default
    assert stages.check(StageState("awaiting_details", flags={"full_service": False}), fs, "details").to_stage == "ready_for_production"


def test_card_in_routing():
    assert stages.check(StageState("awaiting_card"), facts(), "card_in").to_stage == "ready_for_production"
    st = StageState("awaiting_card", flags={"needs_design_approval": True})
    assert stages.check(st, facts(), "card_in").to_stage == "design"
    st2 = StageState("awaiting_card", flags={"needs_design_approval": True, "design_approved": True})
    assert stages.check(st2, facts(), "card_in").to_stage == "ready_for_production"


@pytest.mark.parametrize("f,flags,dest", [
    (facts(), {}, "awaiting_balance"),
    (PAID_FULL, {}, "ready_to_ship"),
    (facts(payment_status="cod"), {}, "ready_to_ship"),
    (facts(), {"cod_approved": True}, "ready_to_ship"),
    (facts(advance_paid=D(1000), balance_paid=D(3999)), {}, "ready_to_ship"),
])
def test_made_routing(f, flags, dest):
    assert stages.check(StageState("in_production", flags=flags), f, "made").to_stage == dest
    assert stages.check(StageState("made", flags=flags), f, "settle").to_stage == dest


def test_balance_guard():
    v = stages.check(StageState("awaiting_balance"), facts(), "bal_paid")
    assert v.code == "guard_failed" and "3,999" in v.message
    assert stages.check(StageState("awaiting_balance"), PAID_FULL, "bal_paid").ok
    assert stages.check(StageState("awaiting_balance"), facts(), "cod_ok").to_stage == "ready_to_ship"


def test_book_requires_awb():
    v = stages.check(StageState("ready_to_ship"), PAID_FULL, "book")
    assert v.code == "missing_param" and "awb" in v.message
    assert stages.check(StageState("ready_to_ship"), PAID_FULL, "book", {"awb": "X1"}).to_stage == "label_ready"


def test_ship_guard_balance_and_awb():
    st = StageState("packed")
    assert stages.check(st, facts(), "shipped", {"awb": "A"}).code == "guard_failed"          # balance due
    assert stages.check(st, facts(payment_status="cod"), "shipped", {"awb": "A"}).ok         # COD ships with balance
    assert stages.check(StageState("packed", flags={"cod_approved": True}), facts(), "shipped", {"awb": "A"}).ok
    v = stages.check(st, PAID_FULL, "shipped", {})
    assert v.code == "guard_failed" and "AWB" in v.message
    assert stages.check(StageState("packed", flags={"awb": "Z9"}), PAID_FULL, "shipped", {}).ok
    assert stages.check(st, facts(advance_paid=D(4999), tracking_number="T1"), "shipped", {}).ok
    # preview (params None) shows the button even without AWB, but never with a balance due
    names = [t.name for t in stages.available_transitions(st, PAID_FULL)]
    assert "shipped" in names
    assert "shipped" not in [t.name for t in stages.available_transitions(st, facts())]


def test_hold_problem_resume_refund():
    for name, frm in (("hold", "design"), ("problem", "in_production")):
        assert stages.check(StageState(frm), PAID_FULL, name).code == "missing_param"
        assert stages.check(StageState(frm), PAID_FULL, name, {"reason": "x"}).to_stage == "on_hold"
    assert stages.check(StageState("on_hold"), PAID_FULL, "resume").code == "guard_failed"
    assert stages.check(StageState("on_hold", held_from_stage="design"), PAID_FULL, "resume").to_stage == "design"
    assert stages.check(StageState("refund_requested", held_from_stage="packed"), PAID_FULL, "resume").to_stage == "packed"
    assert stages.check(StageState("delivered"), PAID_FULL, "refund_req").to_stage == "refund_requested"
    assert not stages.check(StageState("on_hold"), PAID_FULL, "hold", {"reason": "x"}).ok
    assert not stages.check(StageState("shipped"), PAID_FULL, "cancel").ok
    assert stages.check(StageState("returned"), PAID_FULL, "cancel").ok
    assert "hold" in stages.REMEMBERS_ORIGIN and "refund_req" in stages.REMEMBERS_ORIGIN


def test_terminal_stages_have_almost_nothing():
    assert [t.name for t in TRANSITIONS if "cancelled" in t.from_stages] == []
    assert sorted(t.name for t in TRANSITIONS if "delivered" in t.from_stages) == ["refund_req", "return"]


def test_apply_flags():
    t = BY_NAME["cod_ok"]
    assert stages.apply_flags(t, {"x": 1}, {"cod_amount": D("3999.00")}) == {"x": 1, "cod_approved": True, "cod_amount": "3999.00"}
    assert stages.apply_flags(BY_NAME["book"], {}, {"awb": "A1", "courier": "DTDC"}) == {"awb": "A1", "awb_courier": "DTDC"}
    assert stages.apply_flags(BY_NAME["made"], {}, {}) == {}


# ---------------------------------------------------------------- available transitions
def test_available_for_group_and_roles():
    st = StageState("in_production")
    group = [t.name for t in stages.available_transitions(st, facts())]
    assert group[0] == "made" and "settle" not in group and "cancel" in group
    assert group.index("made") < group.index("cancel")
    prod = [t.name for t in stages.available_transitions(st, facts(), [PRODUCTION])]
    assert prod == ["made", "problem"]
    viewer = stages.available_transitions(st, facts(), [VIEWER])
    assert viewer == []
    auto = [t.name for t in stages.available_transitions(StageState("made"), facts(), include_auto_only=True)]
    assert "settle" in auto
    custom = stages.available_transitions(st, facts(), allowed=lambda t: t.name == "hold")
    assert [t.name for t in custom] == ["hold"]


def test_every_stage_has_a_way_forward_or_is_terminal():
    for s in ALL_STAGES:
        if s in stages.TERMINAL:
            continue
        assert any(s in t.from_stages for t in TRANSITIONS), s


# ---------------------------------------------------------------- orders.status
@pytest.mark.parametrize("cur,target,out", [
    ("pending", "advance_received", "advance_received"), ("confirmed", "advance_received", "confirmed"),
    ("advance_received", "confirmed", "confirmed"), ("confirmed", "in_production", "in_production"),
    ("in_production", "in_production", "in_production"), ("in_production", "shipped", "shipped"),
    ("shipped", "in_production", "shipped"), ("delivered", "shipped", "delivered"),
    ("in_production", "cancelled", "cancelled"), ("cancelled", "in_production", "cancelled"),
    ("refunded", "delivered", "refunded"), ("confirmed", None, "confirmed"), ("ready_to_ship", "shipped", "shipped"),
])
def test_status_after(cur, target, out):
    assert stages.status_after(cur, target) == out


# ---------------------------------------------------------------- intake + dashboard sync
@pytest.mark.parametrize("f,flags,stage", [
    (facts(status="cancelled"), {}, "cancelled"), (facts(status="refunded"), {}, "cancelled"),
    (facts(status="delivered"), {}, "delivered"), (facts(status="shipped"), {}, "shipped"),
    (facts(status="pending", advance_paid=D(0), payment_status="pending"), {}, "awaiting_payment"),
    (facts(status="in_production"), {}, "in_production"),
    (facts(card_details_submitted=False, status="advance_received"), {}, "awaiting_details"),
    (facts(service_type="full_service"), {}, "awaiting_card"),
    (facts(), {"needs_design_approval": True}, "design"),
    (facts(), {}, "ready_for_production"),
])
def test_infer_stage(f, flags, stage):
    assert stages.infer_stage(f, flags) == stage


@pytest.mark.parametrize("status,cur,out", [
    ("shipped", "packed", "shipped"), ("shipped", "shipped", None), ("delivered", "shipped", "delivered"),
    ("cancelled", "design", "cancelled"), ("refunded", "packed", "cancelled"), ("in_production", "design", "in_production"),
    ("in_production", "packed", None), ("confirmed", "in_production", None), ("shipped", "delivered", None),
    ("in_production", "cancelled", None),
])
def test_stage_for_dashboard_status(status, cur, out):
    assert stages.stage_for_dashboard_status(status, cur) == out


# ---------------------------------------------------------------- callbacks
def test_callbacks_roundtrip_and_limits():
    t = callbacks.encode_transition("CC-2611-0042", "made", 7)
    assert t == "t1:CC-2611-0042:made:7"
    assert callbacks.decode(t) == callbacks.TransitionCb("CC-2611-0042", "made", 7)
    a = callbacks.encode_action("abcd2345", "yes")
    assert callbacks.decode(a) == callbacks.ActionCb("abcd2345", "yes")
    n = callbacks.encode_nav("tl", "CC-2611-0042")
    assert callbacks.decode(n) == callbacks.NavCb("tl", "CC-2611-0042")
    assert callbacks.decode("n1:undo:123:extra") == callbacks.NavCb("undo", "123:extra")
    for cb in (callbacks.TransitionCb("CC-1", "made", 1), callbacks.ActionCb("a", "no"), callbacks.NavCb("x", "y")):
        assert callbacks.decode(callbacks.encode(cb)) == cb
    with pytest.raises(ValueError):
        callbacks.encode_nav("x", "y" * 70)
    with pytest.raises(ValueError):
        callbacks.encode_transition("CC:1", "made", 1)
    with pytest.raises(ValueError):
        callbacks.encode_action("abc", "maybe")
    for junk in (None, "", "t1:x", "t1:CC:made:v", "a1:x:maybe", "zz:1", "n1:", "owed_done:123", "x" * 65):
        assert callbacks.decode(junk) is None


# ---------------------------------------------------------------- cards
def test_example_card_shape():
    st = StageState("in_production", version=3)
    card = cards.example_order_card(facts(customer_name="Test Person", phone="+910000000000", card_design="Zodiac Leo"), st)
    assert card.title == "CC-2611-0042" and card.stage_word == "MAKING" and card.version == 3
    assert any(line.kind == "money" and "balance ₹3,999" in line.text for line in card.lines)
    assert all(len(row) <= 2 for row in card.buttons)
    first = card.flat_buttons()[0]
    assert first.arg == "made" and first.callback_data() == "t1:CC-2611-0042:made:3"
    assert all(b.style != "danger" for b in card.flat_buttons())
    assert cards.Button("x", "action", "abcd2345:yes").callback_data() == "a1:abcd2345:yes"
    assert cards.Button("x", "nav", "tl:CC-1").callback_data() == "n1:tl:CC-1"
    assert cards.Button("x", "url", "https://example.invalid").callback_data() is None


# ---------------------------------------------------------------- search query parsing
@pytest.mark.parametrize("text,kind,value", [
    ("CC-2611-0042", "code", "CC-2611-0042"), ("cc 2611 42", "code", "CC-2611-0042"), ("2611-0042", "code", "2611-0042"),
    ("0042", "code", "0042"), ("#042", "code", "042"),
    ("+91 98765 43210", "phone", "9876543210"), ("098765-43210", "phone", "9876543210"), ("919876543210", "phone", "9876543210"),
    ("9876543210", "phone", "9876543210"), ("Ravi", "name", "Ravi"), ("सायली", "name", "सायली"), ("", "empty", ""),
    ("42", "empty", "42"),
])
def test_classify_query(text, kind, value):
    assert classify_query(text) == (kind, value)


def test_phone_digits():
    assert phone_digits("+91-98765 43210") == "9876543210"
    assert phone_digits("12345") is None


# ---------------------------------------------------------------- plugin loading (no DB)
def test_load_plugins_registers_and_skips_missing(monkeypatch):
    import sys
    import types
    from app.services.ops import engine
    mod = types.ModuleType("ops_fake_plugin")

    async def hook(ctx):
        return None

    mod.register = lambda: engine.register_effect("made", hook)
    monkeypatch.setitem(sys.modules, "ops_fake_plugin", mod)
    monkeypatch.setattr(engine, "PLUGIN_MODULES", ("ops_fake_plugin", "app.services.ops.does_not_exist"))
    engine.clear_effects()
    try:
        assert engine.load_plugins() == ["ops_fake_plugin"]
        assert engine.load_plugins() == []          # once per process
        assert engine._EFFECTS["made"] == [hook]
        assert engine.load_plugins(force=True) == ["ops_fake_plugin"] and engine._EFFECTS["made"] == [hook]
    finally:
        engine.clear_effects()

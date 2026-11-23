"""Ops Hub flows, pure: card builders, Telegram render (golden), digest / reminder text, small parsers. No DB.
Fake data only (phones +9190…, names invented)."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

import pytest

from app.services.ops import digest, flows, intake, reminders, stages
from app.services.ops.cards import Button, Card, Line
from app.services.ops.stages import OrderFacts, StageState
from app.services.ops.telegram import callbacks, render
from app.services.ops import bridges

NOW = datetime(2026, 11, 24, 8, 32, tzinfo=timezone.utc)  # 14:02 IST
D = Decimal


def facts(**kw):
    base = dict(order_id=UUID(int=42), order_number="CC-2611-0042", status="confirmed", payment_status="advance_paid",
                amount=D("3599"), advance_paid=D("2000"), balance_paid=D("0"), service_type="diy",
                card_details_submitted=True, customer_name="Rahul Sharma", phone="+919000012345",
                card_type="matte_black", card_design="Lion King", card_quantity=1)
    base.update(kw)
    return OrderFacts(**base)


def ctx(**kw):
    base = dict(now=NOW, stage_since=NOW - timedelta(hours=5), extras={"city": "Nashik", "pincode": "422001"})
    base.update(kw)
    return flows.CardContext(**base)


def rendered(stage, f=None, flags=None, **ckw):
    f = f or facts()
    st = StageState(stage=stage, version=3, flags=flags or {})
    c = ctx(sla_h=flows.DEFAULT_SLA_H.get(stage), **ckw)
    return flows.render_card(flows.build_card(f, st, c), c)


# ---------------------------------------------------------------- golden cards
def test_golden_in_production_card():
    r = rendered("in_production", facts(service_type="full_service"), {"card_received": True}, mentions=("@piyush_cc",))
    assert r.text == (
        "<b>CC-2611-0042</b> · 🏭 MAKING · 5h\n"
        "🏭 <b>FULL SERVICE · Matte black · Lion King</b>\n"
        "💰 ₹2,000 / ₹3,599 paid · balance ₹1,599\n"
        "📞 Rahul S. · +91 90000 12345\n"
        "📮 Customer card received ✅\n"
        "👉 @piyush_cc")
    assert r.reply_markup == {"inline_keyboard": [
        [{"text": "✨ Made", "callback_data": "t1:CC-2611-0042:made:3", "style": "success"},
         {"text": "📷 Photo", "callback_data": "n1:photo:CC-2611-0042"}],
        [{"text": "⚠️ Problem", "callback_data": "t1:CC-2611-0042:problem:3", "style": "danger"},
         {"text": "ℹ️ More", "callback_data": "n1:det:CC-2611-0042"}]]}


def test_golden_balance_card_with_undo():
    r = rendered("awaiting_balance", undo_event_id=991)
    assert r.text == (
        "<b>CC-2611-0042</b> · 💰 BALANCE DUE · 5h\n"
        "🎨 DIY · Matte black · Lion King\n"
        "💰 ₹2,000 / ₹3,599 paid · balance ₹1,599\n"
        "📞 Rahul S. · +91 90000 12345\n"
        "💰 <b>Collect ₹1,599 before shipping</b>")
    rows = r.reply_markup["inline_keyboard"]
    assert rows[0] == [{"text": "🤝 Approve COD", "callback_data": "t1:CC-2611-0042:cod_ok:3", "style": "primary"}]
    assert rows[1][0] == {"text": "↩ Undo", "callback_data": "n1:undo:991"}


def test_golden_ready_to_ship_and_queued_overdue():
    r = rendered("ready_to_ship", facts(balance_paid=D("1599")))
    assert r.text.splitlines()[2] == "💰 ₹3,599 paid in full ✓"
    assert r.text.splitlines()[4] == "📦 Book shipment · to Nashik 422001"
    assert [b["text"] for b in r.reply_markup["inline_keyboard"][0]] == ["🏷️ Book shipment", "🎁 Packed"]
    q = rendered("ready_for_production", facts(card_quantity=2), stage_since=NOW - timedelta(hours=30))
    assert q.text.splitlines()[0] == "<b>CC-2611-0042</b> · 🧾 QUEUED · ⚠️ 30h"
    assert "×2" in q.text.splitlines()[1]


def test_golden_unpaid_and_tapnpay():
    r = rendered("awaiting_payment", facts(advance_paid=D("0"), payment_status="pending", status="pending"))
    assert "💰 <b>Not paid yet · total ₹3,599</b>" in r.text
    t = rendered("awaiting_card", facts(service_type="full_service", card_type="nfc"))
    assert "FULL SERVICE · TAPNPAY · Lion King" in t.text


@pytest.mark.parametrize("stage", [s for s in stages.ALL_STAGES])
def test_every_stage_card_fits_the_contract(stage):
    f = facts(tracking_number="AWB998877", courier="Delhivery") if stage in ("shipped", "delivered") else facts()
    st = StageState(stage=stage, version=12, flags={"awb": "AWB998877"}, hold_reason="Colour machine down",
                    held_from_stage="in_production")
    c = ctx(sla_h=flows.DEFAULT_SLA_H.get(stage), mentions=("@someone",), undo_event_id=123456789)
    card = flows.build_card(f, st, c)
    r = flows.render_card(card, c)
    lines = r.text.split("\n")
    assert len(lines) <= 8 and len(r.text) <= render.TEXT_LIMIT
    word = stages.STAGE_LABELS[stage][1]
    assert lines[0].startswith("<b>CC-2611-0042</b> · ") and word in lines[0]
    for row in (r.reply_markup or {}).get("inline_keyboard", []):
        assert 1 <= len(row) <= 2
        for b in row:
            assert len(b["callback_data"].encode()) <= 64
            assert callbacks.decode(b["callback_data"]) is not None
            assert b.get("style") in (None, "success", "danger", "primary")
    if stage in stages.TERMINAL:
        assert r.reply_markup is None


def test_customer_text_escaped_and_phone_tappable():
    f = facts(customer_name="A&B <i>x</i>", phone="9000012345", card_design="Rock & <Roll>")
    r = rendered("in_production", f)
    assert "<i>" not in r.text and "📞 A&amp;B &lt;." in r.text
    assert "Rock &amp; &lt;Roll&gt;" in r.text
    assert "+91 90000 12345" in r.text and "tel:" not in r.text


def test_render_helpers():
    assert render.fmt_phone("+91 90000-12345") == "+91 90000 12345"
    assert render.fmt_phone("09000012345") == "+91 90000 12345"
    assert render.fmt_phone("+971501234567") == "+971501234567"
    assert render.mention("piyush_cc", 5, "Piyush") == "@piyush_cc"
    assert render.mention(None, 5, "Pi<y>") == '<a href="tg://user?id=5">Pi&lt;y&gt;</a>'
    long = "<b>" + "x" * 5000 + "</b>"
    out = render.clip(long)
    assert len(out) <= render.TEXT_LIMIT + 5 and out.endswith("</b>…")
    assert render.clip("a &amp; b", 6) == "a …"
    kb = render.keyboard([[Button("A", "nav", "det:x"), Button("B", "nav", "tl:x"), Button("C", "url", "https://x.test")]])
    assert [len(r) for r in kb["inline_keyboard"]] == [2, 1] and kb["inline_keyboard"][1][0]["url"] == "https://x.test"
    assert render.keyboard([]) is None


def test_collapsed_one_liner():
    r = render.collapsed("CC-2611-0042", "ready_to_ship", actor="Piyush", at="14:02")
    assert r.text == "<b>CC-2611-0042</b> → moved to 📦 Ready To Ship · <i>by Piyush 14:02</i>"
    assert r.reply_markup is None
    d = render.collapsed("CC-2611-0042", None, verb="✅ DELIVERED", actor="Sayali", at="18:10")
    assert d.text == "<b>CC-2611-0042</b> · ✅ DELIVERED · <i>by Sayali 18:10</i>"


def test_badges():
    assert flows.badge(NOW, NOW - timedelta(minutes=20)) == "new"
    assert flows.badge(NOW, NOW - timedelta(hours=5), sla_h=24) == "5h"
    assert flows.badge(NOW, NOW - timedelta(days=3), sla_h=24) == "⚠️ 3d"
    assert flows.badge(NOW, None, due_at=NOW - timedelta(hours=2)) == "⏰ overdue 2h"
    assert flows.badge(NOW, None, due_at=NOW + timedelta(hours=1)) == "⏰ due today"
    assert flows.badge(NOW, None, due_at=NOW + timedelta(days=1)) == "due tmrw"
    assert flows.badge(NOW, None, due_at=NOW + timedelta(days=5)) == "due 29 Nov"


def test_money_text_variants():
    assert flows.money_text(facts(payment_status="cod"), {}) == "₹2,000 / ₹3,599 paid · COD ₹1,599"
    assert flows.money_text(facts(), {"cod_approved": True, "cod_amount": "1500"}) == "₹2,000 / ₹3,599 paid · COD ₹1,500"
    assert flows.money_text(facts(currency="USD", amount=D("100"), advance_paid=D("40")), {}) == "USD 40 / USD 100 paid · balance USD 60"


def test_parse_param_and_short_name():
    assert flows.parse_param("awb", "AWB 1234 5678-90") == "1234567890"
    assert flows.parse_param("awb", "tracking no: SR998877X") == "SR998877X"
    assert flows.parse_param("awb", "abc") is None
    assert flows.parse_param("reason", "ok") is None
    assert flows.parse_param("reason", "machine kharab aahe") == "machine kharab aahe"
    assert flows.short_name("rahul kumar sharma") == "rahul S."
    assert flows.short_name(None) == "Customer"


class S:
    def __init__(self, key, roles, uid=None, user=None, sid=None):
        self.key, self.roles, self.telegram_user_id, self.telegram_username = key, roles, uid, user
        self.display_name, self.active, self.id = key.title(), True, sid or UUID(int=hash(key) % 10**9)


def test_next_actor_pings_only_the_one_person():
    team = [S("founder", ["founder"], 1), S("sayali", ["sales", "dispatch"], 2), S("hitesh", ["sales"], 3),
            S("piyush", ["production"], 4), S("father", ["payments"], 5)]
    assert flows.next_actor("in_production", team).key == "piyush"
    assert flows.next_actor("ready_to_ship", team).key == "sayali"
    assert flows.next_actor("awaiting_details", team).key == "hitesh"  # the specialist, not Sayali (2 roles)
    assert flows.next_actor("awaiting_balance", team).key == "father"
    assert flows.next_actor("design", team) is None                     # Hitesh vs Piyush: ambiguous → nobody
    assert flows.next_actor("delivered", team) is None
    assert flows.next_actor("design", team, team[3].id).key == "piyush"  # assignee wins


def test_details_timeline_and_card_details_text():
    st = StageState(stage="on_hold", version=2, flags={"awb": "X1"}, hold_reason="Wrong colour")
    t = flows.details_text(facts(), st, ctx(), notes=["Customer prefers evening calls"])
    assert "⚠️ Wrong colour" in t and "📝 Customer prefers evening calls" in t and "Nashik, 422001" in t
    cd = flows.card_details_text("CC-1", {"name_on_card": "R S", "card_number": "4111111111111111", "cvv": None})
    assert "only you see this" in cd and "<code>4111111111111111</code>" in cd and "CVV" not in cd
    assert "No card details" in flows.card_details_text("CC-1", {})


# ---------------------------------------------------------------- digests and reminders (golden)
def test_golden_morning_digest():
    groups = {"make": [digest.Item("CC-2611-0042", "Rahul S.", 30, "Piyush", True),
                       digest.Item("CC-2611-0043", "Asha K.", 3, "Piyush")],
              "ship": [digest.Item("CC-2611-0040", "Om P.", 50, "Sayali")],
              "balance": [], "payment": [digest.Item("CC-2611-0050", "Neha T.", 1, "Kaka")]}
    assert digest.morning_text(groups, date(2026, 11, 24)) == (
        "☀️ <b>Today, Tue 24 Nov</b>\n"
        "Today: 2 to make · 1 to ship · 1 payments to check\n"
        "\n🏭 <b>2 to make</b>\n"
        "• <b>CC-2611-0042</b> · Rahul S. · ⚠️ 30h · Piyush\n"
        "• <b>CC-2611-0043</b> · Asha K. · 3h · Piyush\n"
        "\n📦 <b>1 to ship</b>\n"
        "• <b>CC-2611-0040</b> · Om P. · 2d · Sayali\n"
        "\n💳 <b>1 payments to check</b>\n"
        "• <b>CC-2611-0050</b> · Neha T. · 1h · Kaka")
    assert digest.morning_text({}, date(2026, 11, 24)).endswith("Nothing waiting. Great start 🎉")
    many = {"make": [digest.Item(f"CC-1-{i:04d}") for i in range(9)]}
    assert "+3 more on the board" in digest.morning_text(many, date(2026, 11, 24))


def test_golden_evening_and_weekly():
    ev = digest.Evening(day=date(2026, 11, 24), made=["CC-1-0001", "CC-1-0002"], shipped=["CC-1-0003"],
                        stuck=[digest.Item("CC-1-0009", "Om P.", 60, "Piyush", True)],
                        collected={"INR": D("5598")}, overdue_by_person={"Piyush": 2, "Sayali": 1})
    assert digest.evening_text(ev) == (
        "🌙 <b>Day summary, Tue 24 Nov</b>\n"
        "✨ Made today: <b>2</b> (CC-1-0001, CC-1-0002)\n"
        "🚚 Shipped today: <b>1</b> (CC-1-0003)\n"
        "💰 Money in today: <b>₹5,598</b>\n"
        "\n⚠️ <b>Stuck over 48h: 1</b>\n"
        "• <b>CC-1-0009</b> · Om P. · ⚠️ 2d · Piyush\n"
        "\n⏰ <b>Overdue by person</b>\n• Piyush: 2\n• Sayali: 1")
    w = digest.Weekly(week_start=date(2026, 11, 17), shipped=4, made=5, paid_to_shipped_h=[30, 50, 70, 100],
                      tracking_sent=3, overdue_now=2)
    assert digest.weekly_text(w) == (
        "📊 <b>Week from 17 Nov</b>\n"
        "✨ Made: <b>5</b> · 🚚 Shipped: <b>4</b>\n"
        "⏱ Paid → shipped (median): <b>60h</b> over 4 orders\n"
        "🏷️ Tracking sent: <b>75%</b> (3/4)\n"
        "⏰ Overdue right now: <b>2</b>")
    assert "n/a" in digest.weekly_text(digest.Weekly(week_start=date(2026, 11, 17)))


def test_digest_due_window():
    ten_ist = datetime(2026, 11, 24, 4, 30, tzinfo=timezone.utc)
    assert digest.due(ten_ist, "10:00") and digest.due(ten_ist + timedelta(hours=2), "10:00")
    assert not digest.due(ten_ist - timedelta(minutes=1), "10:00")
    assert not digest.due(ten_ist + timedelta(hours=3), "10:00")
    assert not digest.due(ten_ist, "bad")


def test_reminder_rules_and_text():
    assert reminders.due_kind(10, 24, 2, False, False) is None
    assert reminders.due_kind(25, 24, 2, False, False) == "nudge"
    assert reminders.due_kind(30, 24, 2, True, False) is None
    assert reminders.due_kind(49, 24, 2, True, False) == "esc"
    assert reminders.due_kind(100, 24, 2, True, True) is None
    assert reminders.due_kind(100, None, 2, False, False) is None
    q = {"start": "21:30", "end": "09:30"}
    assert reminders.in_quiet_hours(datetime(2026, 11, 24, 17, 0, tzinfo=timezone.utc), q)       # 22:30 IST
    assert reminders.in_quiet_hours(datetime(2026, 11, 24, 3, 0, tzinfo=timezone.utc), q)        # 08:30 IST
    assert not reminders.in_quiet_hours(NOW, q)                                                   # 14:02 IST
    assert not reminders.in_quiet_hours(NOW, {"start": "13:00", "end": "13:00"})
    assert reminders.nudge_text("CC-1", "ready_for_production", 26, "@piyush_cc") == \
        "⏰ <b>CC-1</b> waiting 26h in 🧾 QUEUED · @piyush_cc"
    assert reminders.escalation_text("CC-1", "ready_to_ship", 50, "Sayali") == \
        "🚨 <b>CC-1</b> stuck 2d in 📦 READY TO SHIP · owner Sayali · already reminded once"


def test_intake_next_auto():
    st = lambda s: StageState(stage=s, version=1)
    assert intake.next_auto("awaiting_payment", facts(), st("awaiting_payment")) == "paid"
    assert intake.next_auto("awaiting_payment", facts(advance_paid=D(0), payment_status="pending"), st("awaiting_payment")) is None
    assert intake.next_auto("awaiting_details", facts(card_details_submitted=False), st("awaiting_details")) is None
    assert intake.next_auto("awaiting_balance", facts(balance_paid=D("1599")), st("awaiting_balance")) == "bal_paid"
    assert intake.next_auto("made", facts(), st("made")) == "settle"
    assert intake.next_auto("in_production", facts(), st("in_production")) is None


def test_bridge_texts():
    t = bridges.owed_text(["Call the customer back", "+919000012345", "CC-2611-0042", "24 Nov, 3:00 PM IST"], "@hitesh_cc")
    assert t == ("📌 <b>Call the customer back</b>\n📞 +91 90000 12345 · CC-2611-0042\n"
                 "⏰ due 24 Nov, 3:00 PM IST\n👉 @hitesh_cc")
    cap = bridges.pay_caption("CC-2611-0042", "₹2,000", "Rahul Sharma", "+919000012345", "24 Nov, 2:05 PM", cards=2)
    assert cap.splitlines()[0] == "💳 <b>Payment check</b> · <b>CC-2611-0042</b> (2 cards)"
    assert "⚠️ Check the bank, not only the screenshot" in cap and len(cap) <= render.CAPTION_LIMIT
    kb = bridges.pay_buttons(UUID(int=7))["inline_keyboard"]
    assert [b["text"] for b in kb[0]] == ["✅ Received", "❌ Not received"]
    assert all(len(b["callback_data"].encode()) <= 64 for row in kb for b in row)

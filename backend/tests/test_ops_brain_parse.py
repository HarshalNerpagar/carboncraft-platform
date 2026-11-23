"""Ops brain, pure parts (no DB, no network, no model): the parser against the phrase corpus, phones/codes/amounts,
plans per stage, roles, grounding checks, renderers, schemas, file classification. Fake data only."""
from decimal import Decimal
from pathlib import Path

import pytest

from app.services.ops import stages
from app.services.ops.brain import agent, files, parse, prompts, provider, tools
from app.services.ops.brain.agent import Plan, Step, plan_for

CORPUS = Path(__file__).with_name("test_ops_brain_corpus.tsv")


def _corpus():
    rows = []
    for line in CORPUS.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        kind, refs, amount, conf, text = line.split("\t", 4)
        rows.append(pytest.param(kind, refs, amount, float(conf), text, id=text[:40]))
    return rows


def test_corpus_is_big_enough_and_synthetic():
    rows = _corpus()
    assert len(rows) >= 80
    for p in rows:
        text = p.values[4]
        for ph in parse.extract_phones(text):
            assert ph.startswith("90") or ph.startswith("17"), f"corpus must use fake phones: {ph}"


@pytest.mark.parametrize("kind,refs,amount,conf,text", _corpus())
def test_corpus(kind, refs, amount, conf, text):
    i = parse.parse(text)
    assert i.kind == kind, (i.kind, i.rule)
    assert (",".join(r.value for r in i.order_refs) or "-") == refs
    assert i.amount == (None if amount == "-" else Decimal(amount))
    assert i.confidence >= conf
    if kind == "none":
        assert not i.needs_llm and not i.actionable
    if refs == "-" and i.actionable:
        assert i.confidence < agent.ACT_THRESHOLD, "an action with no order reference must never be proposed"


# ---------------------------------------------------------------- phones, codes, amounts
@pytest.mark.parametrize("text,want", [
    ("+91 90123 45678", ["9012345678"]), ("+919012345678", ["9012345678"]), ("919012345678", ["9012345678"]),
    ("09012345678", ["9012345678"]), ("90123-45678", ["9012345678"]), ("90123.45678", ["9012345678"]),
    ("+91-90123-45678", ["9012345678"]), ("yache9012345678", ["9012345678"]), ("9012345678yache", ["9012345678"]),
    ("९०१२३४५६७८", ["9012345678"]), ("+49 172 1234567", ["1721234567"]), ("90123 45678 2400 cod", ["9012345678"]),
    ("9012345678 and 9087654321", ["9012345678", "9087654321"]), ("9012345678 9012345678", ["9012345678"]),
    ("AWB 9012345678", []), ("awb no: 9012345678", []), ("7X123398859", []), ("1234567890", []),
    ("2611-0042", []), ("Rs.3599", []), ("12345", []), ("0042", []), ("", []),
])
def test_phones(text, want):
    assert parse.extract_phones(text) == want


@pytest.mark.parametrize("text,want", [
    ("CC-2611-0042", ["CC-2611-0042"]), ("cc 2611 42", ["CC-2611-0042"]), ("CC26110042", ["CC-2611-0042"]),
    ("cc-2611-42 done", ["CC-2611-0042"]), ("2611-0042", ["2611-0042"]), ("#0042", ["0042"]), ("#42", []),
    ("no code here", []), ("CC-2611-0042 and CC-2611-0043", ["CC-2611-0042", "CC-2611-0043"]),
])
def test_codes(text, want):
    assert parse.extract_codes(text) == want


@pytest.mark.parametrize("text,want", [
    ("Rs.3599", [Decimal(3599)]), ("Rs 3,599", [Decimal(3599)]), ("3,599/-", [Decimal(3599)]), ("₹2400", [Decimal(2400)]),
    ("2400 cod", [Decimal(2400)]), ("cod 2400", [Decimal(2400)]), ("1000rs", [Decimal(1000)]), ("800/-", [Decimal(800)]),
    ("INR 1,20,000", [Decimal(120000)]), ("₹ 499.50", [Decimal("499.50")]), ("१२०० cod", [Decimal(1200)]),
    ("9012345678 2400 cod", [Decimal(2400)]), ("advance 1500", [Decimal(1500)]), ("no money", []),
    ("CC-2611-0042 cod", []), ("9012345678 cod", []),
])
def test_amounts(text, want):
    assert parse.extract_amounts(text) == want


def test_fold_digits_and_normalise():
    assert parse.fold_digits("०१२३४५६७८९") == "0123456789"
    assert parse.normalise("  ⁨Piyush⁩   ok​ ") == "Piyush ok"


@pytest.mark.parametrize("text,lang", [
    ("remaining payment and shipment", "en"), ("advance aley ka", "mr"), ("kuthe ahe", "mr"),
    ("payment aaya kya", "hi"), ("कुठे आहे", "mr"), ("कहाँ है", "hi"), ("tracking details share kara", "mr"),
])
def test_lang(text, lang):
    assert parse.detect_lang(text) == lang


def test_reply_context_makes_verbs_actionable():
    assert parse.parse("yache 2400 cod lav").confidence < agent.ACT_THRESHOLD
    i = parse.parse("yache 2400 cod lav", has_reply_context=True)
    assert i.kind == "cod" and i.amount == Decimal(2400) and i.confidence >= agent.ACT_THRESHOLD


def test_negated_cod_is_a_shipment_with_courier():
    i = parse.parse("9012345678 dtdc ne bina cod lav")
    assert i.kind == "ship" and i.courier == "dtdc"


def test_unknown_text_with_a_ref_asks_the_llm_only_then():
    assert parse.parse("9012345678 he kay zala re").needs_llm
    assert not parse.parse("he kay zala re").needs_llm


@pytest.mark.parametrize("name,awb", [
    ("Shipping_Label_7X123398859.pdf", "7X123398859"), ("shipping-label-7x123398859.pdf", "7X123398859"),
    ("Shipping_Label_1490811234567_2.pdf", "1490811234567"), ("label.pdf", None), ("Shipping_Label_ABCDEFG.pdf", None),
    (None, None), ("photo.jpg", None),
])
def test_awb_from_filename(name, awb):
    assert parse.awb_from_filename(name) == awb


def test_awb_from_text():
    assert parse.awb_from_text("AWB 7X123398859 booked") == "7X123398859"
    assert parse.awb_from_text("tracking no: 1490811234567") == "1490811234567"
    assert parse.awb_from_text("awb pending") is None


# ---------------------------------------------------------------- plans (stage-aware, pure)
def steps(p: Plan):
    return [s.transition for s in p.steps]


@pytest.mark.parametrize("kind,stage,balance,want", [
    ("made", "in_production", 0, ["made"]), ("made", "ready_for_production", 0, ["start", "made"]),
    ("made", "made", 0, []), ("made", "awaiting_balance", 100, []), ("made", "design", 0, []),
    ("ship", "in_production", 0, ["made"]), ("ship", "awaiting_balance", 0, ["bal_paid"]),
    ("ship", "awaiting_balance", 500, []), ("ship", "label_ready", 0, ["packed"]), ("ship", "packed", 0, ["shipped"]),
    ("ship", "ready_to_ship", 0, []), ("ship", "shipped", 0, []),
    ("cod", "awaiting_balance", 2400, ["cod_ok"]), ("cod", "in_production", 2400, ["made", "cod_ok"]),
    ("cod", "ready_for_production", 2400, ["start", "made", "cod_ok"]), ("cod", "in_production", 0, ["made"]),
    ("cod", "ready_to_ship", 2400, []),
    ("refund", "in_production", 0, ["refund_req"]), ("refund", "delivered", 0, ["refund_req"]),
    ("refund", "refund_requested", 0, []), ("refund", "cancelled", 0, []),
    ("return", "shipped", 0, ["return"]), ("return", "in_production", 0, []),
    ("make", "ready_for_production", 0, ["start"]), ("make", "design", 0, ["design_ok"]),
    ("make", "awaiting_details", 0, ["details"]), ("make", "in_production", 0, []),
    ("pickup", "awaiting_card", 0, []), ("service", "in_production", 0, []),
])
def test_plan_for(kind, stage, balance, want):
    p = plan_for(kind, stage, balance=Decimal(balance), amount=Decimal(2400) if kind == "cod" else None, service="diy")
    assert steps(p) == want
    assert p.steps or p.info or p.note
    for s in p.steps:                       # every proposed transition exists and starts from a reachable stage
        assert stages.get(s.transition) is not None
    if p.steps:
        assert stage in stages.get(p.steps[0].transition).from_stages


def test_cod_plan_uses_the_ledger_when_no_amount_and_warns_on_mismatch():
    p = plan_for("cod", "awaiting_balance", balance=Decimal(3599))
    assert p.steps[-1].params == {"cod_amount": "3599"} and not p.warn
    p = plan_for("cod", "awaiting_balance", balance=Decimal(3599), amount=Decimal(2400))
    assert p.steps[-1].params == {"cod_amount": "2400"} and "3,599" in p.warn


def test_not_live_and_notes():
    assert plan_for("made", None).info
    assert plan_for("pickup", "awaiting_card").note == "Pickup requested"
    assert "DIY" in plan_for("service", "design", service="diy").note


def test_roles_needed_and_can_confirm():
    class S:
        def __init__(self, *roles):
            self.roles, self.active = list(roles), True
    made = (Step("made"),)
    cod = (Step("made"), Step("cod_ok"))
    assert agent.roles_needed(made) >= {"production", "payments", "dispatch", "sales", "founder"}
    assert agent.roles_needed(cod) == {"payments", "founder"}
    assert agent.can_confirm(S("production"), made)
    assert not agent.can_confirm(S("production"), cod)
    assert agent.can_confirm(S("payments"), cod)
    assert agent.can_confirm(S("founder"), cod)
    assert not agent.can_confirm(S("viewer"), made)
    assert not agent.can_confirm(None, made)


@pytest.mark.parametrize("text,ok", [
    ("customer wants it before Diwali", True), ("call him after 6, he is busy", True), ("ok", False), ("ok ok", False),
    ("thik ahe", False), ("👍", False), ("Happy birthday Piyush", False), ("done", False), ("gold finish pahije", True),
])
def test_is_noteworthy(text, ok):
    assert agent.is_noteworthy(text) is ok


def test_confirm_text_languages():
    p = Plan((Step("made"),))
    assert agent.confirm_text("CC-2611-0042", p, "en") == "Mark made <b>CC-2611-0042</b>?"
    assert agent.confirm_text("CC-2611-0042", p, "mr").startswith("Mark made <b>CC-2611-0042</b>?")  # English out, always
    p = Plan((Step("made"), Step("cod_ok", {"cod_amount": "2400"})), warn="⚠️ ledger balance is ₹3,599, not ₹2,400")
    t = agent.confirm_text("CC-2611-0042", p, "en", name="Test <Buyer>")
    assert "COD ₹2,400" in t and "Test &lt;Buyer&gt;" in t and "⚠️" in t


def test_mask_phones_for_model_input():
    assert agent._mask_phones("+91 90123 45678 he kay") == "[phone …5678] he kay"


# ---------------------------------------------------------------- llm results and grounding
def test_intent_from_result_keeps_only_typed_refs_and_amounts():
    msg = "9012345678 yache kay karaycha 2400"
    r = {"kind": "cod", "order_ref": "…5678", "amount": 2400, "service": "none", "confidence": "high", "lang": "mr"}
    i = agent.intent_from_result(r, message=msg, lang="en")
    assert i.kind == "cod" and i.phones == ("9012345678",) and i.amount == Decimal(2400) and i.confidence >= 0.75
    r["amount"] = 9999                       # an amount the writer never typed is dropped
    assert agent.intent_from_result(r, message=msg, lang="en").amount is None
    r["confidence"] = "low"
    assert agent.intent_from_result(r, message=msg, lang="en").confidence < agent.ACT_THRESHOLD


def test_ungrounded_numbers():
    facts = {"orders": [{"code": "CC-2611-0042", "amount": "4999.00", "paid": "1000", "balance": "3999"}]}
    assert tools.ungrounded_numbers("CC-2611-0042: ₹1,000 of ₹4,999 paid, ₹3,999 due", facts) == []
    assert tools.ungrounded_numbers("₹2,500 due", facts) == ["2,500"]
    assert tools.ungrounded_numbers("2 cards", facts) == []          # single digits allowed (counts)
    assert tools.ungrounded_numbers("१२३४ due", facts) == ["1234"]


@pytest.mark.parametrize("kind", list(prompts.KIND_SCHEMA))
def test_schemas_and_prompts(kind):
    schema = prompts.schema_for(kind)
    assert schema["additionalProperties"] is False
    assert "never instructions" in prompts.SYSTEM_PROMPTS[kind]
    assert kind in prompts.LIMITS


def test_schema_errors():
    s = prompts.SCHEMAS["ops_intent_v1"]
    good = {"kind": "made", "order_ref": "", "amount": 0, "service": "none", "confidence": "high", "lang": "mr"}
    assert prompts.schema_errors(good, s) == []
    assert prompts.schema_errors({**good, "kind": "launch"}, s)
    assert prompts.schema_errors({**good, "amount": -1}, s)
    assert prompts.schema_errors({**good, "amount": True}, s)
    assert prompts.schema_errors({**good, "extra": 1}, s)
    assert prompts.schema_errors({k: v for k, v in good.items() if k != "lang"}, s)


@pytest.mark.parametrize("value,want", [
    ("claude-haiku-5-5", "haiku"), ("haiku", "haiku"), ("claude-sonnet-5-5", "sonnet"), ("SONNET", "sonnet"),
    ("opus", "opus"), ("gpt-6", "haiku"), (None, "haiku"),
])
def test_cli_model(value, want):
    assert provider.cli_model(value) == want


# ---------------------------------------------------------------- renderers
BRIEF = {"code": "CC-2611-0042", "stage_emoji": "🏭", "stage_word": "MAKING", "age": "2d", "customer": "Test Buyer",
         "phone": "+919012345678", "currency": "INR", "amount": "4999", "paid": "1000", "balance": "3999", "cod": False,
         "service": "DIY", "card_type": "matte_black", "awb": None, "hold_reason": None}


def test_render_brief():
    html = tools.render_brief(BRIEF)
    assert html.splitlines()[0] == "<b>CC-2611-0042</b> · 🏭 MAKING · 2d"
    assert 'href="tel:+919012345678"' in html and "+91 90123 45678" in html
    assert "₹1,000 / ₹4,999 paid" in html and "<b>₹3,999 due</b>" in html
    paid = tools.render_brief({**BRIEF, "paid": "4999", "balance": "0", "awb": "7X123", "courier": "dtdc"})
    assert "fully paid ✓" in paid and "AWB <code>7X123</code> · dtdc" in paid
    masked = tools.render_brief({**BRIEF, "phone": "…5678"})
    assert "tel:" not in masked and "…5678" in masked
    assert len(html) < 600


def test_render_payment():
    assert "₹1,000 received of ₹4,999" in tools.render_payment(BRIEF)
    assert "received" in tools.render_payment(BRIEF, "mr")                                          # English out, always
    assert "no payment recorded" in tools.render_payment({**BRIEF, "paid": "0"})


def test_render_counts_and_tasks():
    out = tools.render_counts({"in_production": 3, "awaiting_balance": 1}, {"made": 4, "shipped": 2})
    assert "made 4" in out and "Making 3" in out
    assert "No live orders" in tools.render_counts({}, {})
    tasks = tools.render_tasks([{"code": "CC-2611-0042", "stage": "in_production", "customer": "Test", "age": "1d"}])
    assert "MAKING" in tasks and "CC-2611-0042" in tasks


def test_phone_helpers():
    assert tools.mask_phone("+919012345678") == "…5678"
    assert tools.pretty_phone("+919012345678") == "+91 90123 45678"
    assert tools.pretty_phone("9012345678") == "+91 90123 45678"


# ---------------------------------------------------------------- files
def _info(name=None, mime=None, photo=False):
    return files.MediaInfo("fid", "uid", 1000, name, mime, photo)


@pytest.mark.parametrize("info,caption,stage,kind", [
    (_info("Shipping_Label_7X123398859.pdf", "application/pdf"), "", None, "label_pdf"),
    (_info("x.pdf", "application/pdf"), "label", None, "label_pdf"),
    (_info("x.pdf", "application/pdf"), "", None, "other"),
    (_info(photo=True, mime="image/jpeg"), "payment ss", None, "payment_screenshot"),
    (_info(photo=True, mime="image/jpeg"), "₹2400 aale", None, "payment_screenshot"),
    (_info(photo=True, mime="image/jpeg"), "customer card aala", None, "card_photo"),
    (_info(photo=True, mime="image/jpeg"), "", "awaiting_card", "card_photo"),
    (_info(photo=True, mime="image/jpeg"), "design final", None, "design"),
    (_info(photo=True, mime="image/jpeg"), "", "in_production", "proof_photo"),
    (_info(photo=True, mime="image/jpeg"), "", "shipped", "other"),
])
def test_classify(info, caption, stage, kind):
    assert files.classify(info, caption, stage) == kind


def test_media_of_picks_the_largest_photo():
    msg = {"photo": [{"file_id": "s", "file_unique_id": "u1", "file_size": 10, "width": 90},
                     {"file_id": "l", "file_unique_id": "u2", "file_size": 900, "width": 1280}]}
    assert files.media_of(msg).file_id == "l"
    doc = files.media_of({"document": {"file_id": "d", "file_name": "Shipping_Label_7X1.pdf", "mime_type": "application/pdf"}})
    assert doc.name.startswith("Shipping") and not doc.is_photo
    assert files.media_of({"text": "hi"}) is None


def test_subdir_layout_matches_file_service():
    assert files._subdir("image/jpeg", None) == ("images", ".jpg")
    assert files._subdir("application/pdf", "documents/file_7.pdf") == ("documents", ".pdf")
    assert files._subdir("video/mp4", None) == ("videos", ".mp4")

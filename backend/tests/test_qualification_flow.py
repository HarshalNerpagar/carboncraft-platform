"""Behavioural tests of the private-preview engine; no API or database calls."""
import copy
from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path

import pytest

# Import the pure module independently of production settings/database imports.
spec = importlib.util.spec_from_file_location(
    "qualification_flow", Path(__file__).parents[1] / "app/services/qualification_flow.py")
flow = importlib.util.module_from_spec(spec)
spec.loader.exec_module(flow)


def event(s, text="", reply=None, kind="text", id=None):
    return flow.transition(s, {"id": id or f"message-{len(s['handled'])}", "text": text,
                               "reply_id": reply, "message_type": kind})


def choose(s, messages, action):
    button = next(b for m in messages for b in m["buttons"] if b["id"].endswith(":" + action))
    return event(s, reply=button["id"], kind="interactive")


def started(lang="lang_en", question=""):
    s, m = event(flow.initial_state("test_run"), question)
    return choose(s, m, lang)


def test_bootstrap_language_then_resources_both_languages():
    for lang, marker in [("lang_en", "automated assistant"), ("lang_hi", "ऑटोमेटेड")]:
        s, first = event(flow.initial_state("run"))
        assert len(first) == 1 and len(first[0]["buttons"]) == 2
        assert "Private founder test" in first[0]["body"]
        s, messages = choose(s, first, lang)
        assert len(messages) == 2 and marker in messages[0]["body"]
        assert messages[1]["body"].index(flow.VIDEO) < messages[1]["body"].index(flow.CATALOGUE)
        assert "AGENT" in messages[1]["body"]
        assert len(messages[1]["buttons"]) == 3
        assert s["owner"] == "bot"


@pytest.mark.parametrize("text,stage", [
    ("AGENT", "human_requested"), ("call me", "human_requested"),
    ("I paid", "payment_support"), ("payment kar diya", "payment_support"),
    ("मेरा ऑर्डर कहाँ है", "order_support"), ("refund please", "order_support"),
    ("ready to order", "ready_order"), ("order kaise kare", "ready_order")])
def test_urgent_or_explicit_order_request_bypasses_onboarding(text, stage):
    s, messages = event(flow.initial_state("run"), text)
    assert s["stage"] == stage and s["owner"] == "human" and s["suppression"]
    assert not s["payment_verified"] and len(messages) == 1
    s, again = event(s, text)
    assert not again


def test_original_price_question_survives_language_selection():
    s, messages = started("lang_hi", "price kitna hai")
    assert s["first_question"] == "price kitna hai"
    assert s["stage"] == "service_choice"
    assert len(messages) <= 2
    assert "₹2,999" in messages[-1]["body"] and "₹3,499" in messages[-1]["body"]
    assert "₹1,999" in messages[-1]["body"] and "₹2,499" in messages[-1]["body"]


def test_ready_before_design_handoffs_without_forcing_form():
    s, m = started()
    s, m = choose(s, m, "order")
    assert s["stage"] == "ready_order" and s["design"] is None
    assert s["owner"] == "human" and "no real payment" in m[0]["body"]


def test_design_name_and_service_retained_in_assisted_quote():
    s, m = started()
    s, m = choose(s, m, "price")
    s, m = choose(s, m, "full")
    s, m = event(s, "choose design")
    s, m = event(s, "XAU/USD Trader")
    assert s["design"] == "XAU/USD Trader"
    s, m = choose(s, m, "order")
    assert s["shown_total"] == 3499 and s["service"] == "full"
    assert "₹3,499" in m[0]["body"] and "XAU/USD Trader" in m[0]["body"]
    assert not s["price_accepted"] and not s["payment_verified"]


def test_tap_custom_and_uninterpreted_media_get_advice_not_invented_answers():
    for text, kind in [("need tap", "text"), ("my own artwork", "text"), ("", "audio"), ("", "image")]:
        s, m = started()
        s, m = event(s, text, kind=kind)
        assert s["owner"] == "human" and s["stage"] == "needs_advice"
        if text == "need tap":
            assert "₹6,999" in m[0]["body"] and "₹2,000" in m[0]["body"]


def test_duplicate_and_stale_or_other_run_buttons_do_not_reply_or_change_stage():
    s, m = started()
    old = m[1]["buttons"][0]["id"]
    before = copy.deepcopy(s)
    s, reply = event(s, reply=old, id="once")
    assert before != s
    same, duplicate = event(s, reply=old, id="once")
    assert same == s and duplicate == []
    for button in (old, "qf:other:2:order", f"qf:{s['run_id']}:{s['rev']}:invented"):
        previous = s["stage"], s["owner"], s["rev"]
        s, reply = event(s, reply=button)
        assert not reply and previous == (s["stage"], s["owner"], s["rev"])


def test_stop_is_sticky_but_payment_support_can_still_be_classified():
    s, m = started()
    s, m = event(s, "मत भेजो")
    assert s["suppression"] and s["stage"] == "stopped" and len(m) == 1
    s, m = event(s, "hello")
    assert not m and s["suppression"]
    s, m = event(s, "I paid")
    assert not m and s["stage"] == "payment_support" and s["owner"] == "human"
    assert not s["payment_verified"]


def test_hi_greeting_does_not_infer_hindi_or_wealth_and_typed_hinglish_works():
    s, m = event(flow.initial_state("run"), "hi")
    assert s["lang"] is None
    s, m = event(s, "hinglish")
    assert s["lang"] == "hi" and s["owner"] == "bot"
    s, m = event(s, "price kya hai")
    assert s["stage"] == "service_choice" and "कुल" in m[0]["body"]
    assert not any(k in s for k in ("income", "education", "score"))


def test_ignoring_language_menu_answers_price_instead_of_looping():
    s, m = event(flow.initial_state("run"), "hello")
    s, m = event(s, "price")
    assert s["stage"] == "service_choice" and "₹2,999" in m[0]["body"]


def test_unknown_question_handoffs_and_input_state_is_not_mutated():
    s, m = started()
    before = copy.deepcopy(s)
    result, m = event(s, "does this work with my unusual setup?")
    assert s == before and result["stage"] == "needs_advice"


def test_later_request_preserves_choices_and_does_not_claim_scheduled_reminder():
    s, m = started()
    s["design"] = "Trader"
    s, m = event(s, "baad mein")
    assert s["design"] == "Trader" and "no reminder is scheduled" in m[0]["body"]
    s, m = event(s, "next Tuesday at 3pm")
    assert s["reminder_request"] == "next Tuesday at 3pm" and s["owner"] == "human"


def test_all_reachable_draft_buttons_have_platform_envelope():
    for language in ("en", "hi"):
        for action in ("price", "self", "full", "tap", "design", "suggest", "minimal",
                       "detailed", "question", "later", "browse", "order", "unknown"):
            s = flow.initial_state("run")
            s.update(lang=language, rev=1)
            for message in flow._route(s, action):
                assert len(message["buttons"]) <= 3
                assert all(len(b["title"]) <= 20 and len(b["id"]) <= 256 for b in message["buttons"])
                if message["buttons"]:
                    assert len(message["body"]) <= 1024


def test_followup_clock_does_not_extend_service_window_or_ignore_human():
    now = datetime(2026, 9, 21, 9, tzinfo=timezone.utc)  # 14:30 IST
    inbound, answer = now - timedelta(hours=5, minutes=1), now - timedelta(hours=5)
    s, m = started()
    kwargs = dict(now=now, last_inbound=inbound, last_bot_reply=answer)
    assert flow.followup_eligible(s, **kwargs)
    assert not flow.followup_eligible(s, **kwargs, pending_human=True)
    assert not flow.followup_eligible(s, **dict(kwargs, last_inbound=now - timedelta(hours=25)))
    assert not flow.followup_eligible(s, **dict(kwargs, last_inbound=now - timedelta(hours=1)))
    assert not flow.followup_eligible(s, **dict(kwargs, now=now.replace(tzinfo=None)))
    s["nudge_count"] = 1
    assert not flow.followup_eligible(s, **kwargs)


def test_requires_dedup_identity_and_safe_namespace():
    with pytest.raises(ValueError):
        flow.transition(flow.initial_state("run"), {"text": "hello"})
    with pytest.raises(ValueError):
        flow.initial_state("run:other")


def test_credential_like_design_input_not_echoed_or_saved():
    for text in ("4242 4242 4242 4242", "CVV: 123", "PIN 1234"):
        s, m = started()
        s, m = choose(s, m, "design")
        s, m = event(s, text)
        assert s["owner"] == "human" and s["design"] is None
        assert text not in str(s) and text not in str(m)


def test_external_design_links_not_reflected_as_catalogue_choices():
    s, m = started()
    s, m = choose(s, m, "design")
    s, m = event(s, "https://example.org/my-design")
    assert s["design"] is None and s["owner"] == "human"
    assert "example.org" not in str(m)


def test_language_switch_returns_to_menu_retaining_selection():
    s, m = started()
    s["design"] = "Trader"
    s, m = choose(s, m, "design")
    s, m = event(s, "Hindi")
    assert s["lang"] == "hi" and s["stage"] == "menu" and s["design"] == "Trader"
    s, m = choose(s, m, "price")
    assert s["stage"] == "service_choice"


def test_current_revision_action_must_have_been_in_issued_menu():
    s, m = started()
    s, m = event(s, reply=f"qf:{s['run_id']}:{s['rev']}:full")
    assert not m and s["service"] is None

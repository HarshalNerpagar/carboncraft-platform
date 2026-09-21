"""Deterministic founder-preview conversation. No I/O or payment verification.

Only the external preview runner may enrol a recipient and dispatch these drafts.
Human ownership is deliberately sticky; a runner must explicitly start a new run
after an agent releases a test conversation. Button revisions fence old menus.
"""
from __future__ import annotations

import copy
import re
from datetime import datetime, timezone


VIDEO = "https://www.youtube.com/watch?v=742ZIBOSYqs"
CATALOGUE = "https://carboncraft.in/designs"


def initial_state(run_id: str) -> dict:
    if not isinstance(run_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", run_id):
        raise ValueError("run_id must be 1–64 URL-safe ASCII characters")
    return {
        "run_id": run_id, "rev": 0, "lang": None, "stage": "start",
        "design": None, "service": None, "owner": "bot", "handled": [],
        "suppression": False, "first_intent": None, "first_question": None,
        "reason": None, "shown_total": None, "price_accepted": False,
        "payment_verified": False, "nudge_count": 0,
        "available_actions": [],
    }


def _hi(s):
    return s["lang"] == "hi"


def _pick(s, en, hi):
    return hi if _hi(s) else en


def _message(s, body, buttons=()):
    result = {"body": body, "buttons": [
        {"id": f"qf:{s['run_id']}:{s['rev']}:{action}", "title": _pick(s, en, hi)}
        for action, en, hi in buttons
    ]}
    if len(result["buttons"]) > 3 or any(len(b["title"]) > 20 for b in result["buttons"]):
        raise ValueError("invalid reply buttons")
    if result["buttons"] and len(body) > 1024:
        raise ValueError("interactive body too long")
    if len(body) > 4096:
        raise ValueError("text body too long")
    for action, _, _ in buttons:
        if action not in s.setdefault("available_actions", []):
            s["available_actions"].append(action)
    return result


MENU = (("price", "Price & process", "कीमत और तरीका"),
        ("design", "Choose a design", "डिज़ाइन चुनें"),
        ("order", "Ready to order", "ऑर्डर करना है"))
NEXT = (("order", "Help me order", "ऑर्डर में मदद"),
        ("question", "I have a question", "एक सवाल है"),
        ("browse", "Just browsing", "अभी देख रहा हूँ"))
SERVICES = (("self", "Self-transfer", "खुद transfer"),
            ("full", "Full service", "टीम से transfer"),
            ("tap", "Need tap-to-pay", "Tap-to-pay चाहिए"))


def _normal(text):
    return re.sub(r"\s+", " ", text.casefold()).strip(" .!?।")


def _contains(text, phrases):
    # Word edges prevent 'hi' in 'this', 'paid' in 'unpaid', etc.
    return any(re.search(r"(?<!\w)" + re.escape(p) + r"(?!\w)", text) for p in phrases)


def _intent(text):
    t = _normal(text)
    if not t or t == "flow test":
        return "greet"
    if _contains(t, ("stop", "unsubscribe", "not interested", "don't message", "do not message",
                     "मत भेजो", "नहीं चाहिए", "band karo", "nahi chahiye")):
        return "stop"
    if _contains(t, ("payment failed", "payment done", "i paid", "already paid", "paid already",
                     "payment kiya", "payment kar diya", "paisa bhej", "पैसे भेज", "पेमेंट कर दिया",
                     "payment ho gaya", "भुगतान कर दिया", "money deducted", "पैसे कट")):
        return "payment"
    if t in ("paid", "payment failed", "payment done"):
        return "payment"
    if _contains(t, ("refund", "cancel", "complaint", "damaged", "order status", "track order",
                     "my order", "delivery status", "रिफंड", "रद्द", "मेरा ऑर्डर", "शिकायत")):
        return "support"
    if _contains(t, ("agent", "human", "call me", "call karo", "phone karo", "team se baat",
                     "कॉल", "फोन करो", "टीम से बात", "इंसान")):
        return "human"
    if t in ("english", "en", "अंग्रेजी", "अंग्रेज़ी"):
        return "lang_en"
    if t in ("hindi", "hi", "हिंदी", "हिन्दी", "hinglish", "hindi please", "hindi mein"):
        return "lang_hi" if t != "hi" else "greet"
    if t == "order" or _contains(t, ("buy", "ready to order", "place order", "how to order", "want to order", "order now", "order please", "order karna",
                     "order kaise", "book karna", "ऑर्डर करना", "ऑर्डर कैसे", "खरीदना", "payment link")):
        return "order"
    if _contains(t, ("tap", "tap-to-pay", "tapnpay", "nfc", "टैप")):
        return "tap"
    if _contains(t, ("custom", "own artwork", "own design", "my design", "अपना डिज़ाइन", "कस्टम")):
        return "custom"
    if _contains(t, ("cod", "delivery", "shipping", "safe", "trust", "scam", "compatibility",
                     "compatible", "swipe", "atm", "expired", "expiry", "डिलीवरी", "सुरक्षित")):
        return "advice"
    if _contains(t, ("self transfer", "self-transfer", "खुद transfer", "खुद ट्रांसफर")):
        return "self"
    if _contains(t, ("full service", "full-service", "फुल सर्विस")):
        return "full"
    if _contains(t, ("price", "cost", "rate", "kitna", "kitne", "paisa", "कीमत", "दाम",
                     "कितना", "कितने", "process", "transfer", "कैसे", "kaise", "advance", "balance")):
        return "price"
    if _contains(t, ("later", "baad mein", "baad me", "बाद में")):
        return "later"
    if _contains(t, ("browsing", "just looking", "browse", "अभी देख", "dekh raha")):
        return "browse"
    if _contains(t, ("design", "designs", "catalogue", "catalog", "डिज़ाइन", "डिजाइन")):
        return "design"
    if t in ("hi", "hello", "hey", "namaste", "नमस्ते", "नमस्कार", "interested", "details", "more details"):
        return "greet"
    return "unknown"


def _resources(s):
    return _message(s, _pick(s,
        f"Order video: {VIDEO}\nDesign catalogue: {CATALOGUE}\nWatch or browse whenever you like. What would help now? Type AGENT for our team, or send your question/voice note.",
        f"ऑर्डर का वीडियो: {VIDEO}\nडिज़ाइन कैटलॉग: {CATALOGUE}\nअपनी सुविधा से देखें। अभी किस बारे में मदद चाहिए? टीम के लिए AGENT लिखें, सवाल या voice note भेजें।"), MENU)


def _greeting(s):
    return _pick(s,
        "Hi! I'm CarbonCraft's automated assistant. We customise your existing bank card into a metal card; we don't issue a new account or credit limit. Classic starts at ₹2,999 total. The ₹1,000 advance is part of that total and is refundable until engraving starts.",
        "नमस्ते! मैं CarbonCraft का ऑटोमेटेड असिस्टेंट हूँ। हम आपके मौजूदा बैंक कार्ड को मेटल कार्ड में कस्टमाइज़ करते हैं। नया बैंक अकाउंट या क्रेडिट लिमिट नहीं देते। Classic की कुल कीमत ₹2,999 से शुरू है। ₹1,000 एडवांस इसी कीमत का हिस्सा है और engraving शुरू होने तक refundable है।")


def _price(s):
    s["stage"] = "service_choice"
    return _message(s, _pick(s,
        "Catalogue Classic prices:\nSelf-transfer: ₹2,999 total = ₹1,000 advance + ₹1,999 balance. Your original card stays with you; you transfer its chip with the kit and guide.\nFull service: ₹3,499 total = ₹1,000 advance + ₹2,499 balance. You send your card to our workshop for transfer.\nClassic has no tap-to-pay. These totals use online balance payment; COD and optional services can add charges. Which option would you like to understand? Type AGENT for help.",
        "कैटलॉग Classic की कीमत:\nSelf-transfer: कुल ₹2,999 = ₹1,000 एडवांस + ₹1,999 बाकी। पुराना कार्ड आपके पास रहता है; kit और वीडियो से chip आप transfer करते हैं।\nFull service: कुल ₹3,499 = ₹1,000 एडवांस + ₹2,499 बाकी। Transfer के लिए कार्ड हमारे workshop भेजते हैं।\nClassic में tap-to-pay नहीं है। ये ऑनलाइन balance payment के कुल दाम हैं; COD और extra services से रकम बदल सकती है। कौन-सा तरीका समझना चाहेंगे? मदद के लिए AGENT लिखें।"), SERVICES)


def _handoff(s, stage, reason):
    s.update(stage=stage, owner="human", reason=reason, suppression=True)
    if stage == "payment_support":
        body = _pick(s,
            "I'll flag your payment for the team to check. This is not payment confirmation. Please don't pay again while it is being checked. Send an order reference if you have one; never send a card number, CVV, PIN or OTP. Team hours: 10 AM–8 PM IST.",
            "Payment जाँचने के लिए टीम को बता रहा हूँ। यह payment confirmation नहीं है। जाँच होने तक दोबारा payment न करें। ऑर्डर नंबर हो तो भेजें; card number, CVV, PIN या OTP कभी न भेजें। टीम का समय सुबह 10 से रात 8 बजे IST है।")
    else:
        body = _pick(s,
            "I'll pass your question and choices to our team, so you won't need to repeat them. Team hours: 10 AM–8 PM IST. This private test collects no real payment.",
            "आपका सवाल और चुने हुए विकल्प टीम को दे रहा हूँ, ताकि दोबारा बताना न पड़े। टीम का समय सुबह 10 से रात 8 बजे IST है। इस निजी टेस्ट में कोई असली payment नहीं लेना है।")
        if stage == "ready_order" and s.get("design") and s.get("service") in ("self", "full"):
            total = 2999 if s["service"] == "self" else 3499
            s["shown_total"] = total
            body += _pick(s,
                f"\nSelection: {s['design']} · Classic {s['service']} · ₹{total:,} catalogue total with online balance payment. Optional extras need a final quote; ₹1,000 is the advance, not an extra charge.",
                f"\nचुना गया: {s['design']} · Classic {s['service']} · ऑनलाइन balance पर कैटलॉग कुल ₹{total:,}। Extra services का अंतिम quote चाहिए; ₹1,000 एडवांस कुल का हिस्सा है।")
    return _message(s, body)


def _route(s, intent, text=""):
    if intent in ("human", "order", "payment", "support", "custom", "advice", "unknown", "media"):
        stage = {"order": "ready_order", "payment": "payment_support", "support": "order_support",
                 "human": "human_requested"}.get(intent, "needs_advice")
        return [_handoff(s, stage, text or intent)]
    if intent == "price":
        return [_price(s)]
    if intent == "tap":
        s["service"] = "tap"
        msg = _handoff(s, "needs_advice", "TapNpay compatibility and quote")
        msg["body"] = _pick(s,
            "The website lists TapNpay at ₹6,999 with a ₹2,000 advance, full-service only. Chip compatibility needs checking before payment. I'll pass this to our team. Do not send a full card photo, card number, CVV, PIN or OTP. Team hours: 10 AM–8 PM IST.",
            "वेबसाइट पर TapNpay ₹6,999 और एडवांस ₹2,000 है; केवल full service मिलता है। Payment से पहले chip compatibility जाँचना ज़रूरी है। टीम को बता रहा हूँ। पूरी card photo, card number, CVV, PIN या OTP न भेजें। टीम का समय सुबह 10 से रात 8 बजे IST है।")
        return [msg]
    if intent in ("self", "full"):
        s.update(service=intent, shown_total=2999 if intent == "self" else 3499, stage="next_step")
        explanation = _pick(s,
            "Self-transfer keeps your original card with you. You move the chip with the kit and guide.",
            "Self-transfer में पुराना कार्ड आपके पास रहता है। Kit और वीडियो से chip आप transfer करते हैं।") if intent == "self" else _pick(s,
            "Full service means sending your card to our workshop for transfer.",
            "Full service में transfer के लिए कार्ड हमारे workshop भेजते हैं।")
        return [_message(s, explanation + _pick(s,
            f"\nClassic catalogue total: ₹{s['shown_total']:,} with online balance; ₹1,000 advance is included. No tap-to-pay. COD/extras can change the total. What next? Type AGENT for help.",
            f"\nClassic कैटलॉग कुल ₹{s['shown_total']:,}, ऑनलाइन balance पर; ₹1,000 एडवांस इसी में है। Tap-to-pay नहीं है। COD/extras से रकम बदल सकती है। आगे क्या करना चाहेंगे? मदद के लिए AGENT लिखें।"), NEXT)]
    if intent in ("design", "select_design"):
        s["stage"] = "collect_design"
        return [_message(s, _pick(s,
            f"Send the catalogue name or link of the design you like: {CATALOGUE}. A screenshot can be checked by our team. For suggestions, tell us your style. No bank-card details, please. Type AGENT for help.",
            f"पसंदीदा डिज़ाइन का कैटलॉग नाम या लिंक भेजें: {CATALOGUE}। Screenshot टीम देख सकती है। सुझाव के लिए अपनी पसंद बताएँ। बैंक कार्ड की details न भेजें। मदद के लिए AGENT लिखें।"),
            (("custom", "My own artwork", "अपना डिज़ाइन"), ("suggest", "Help me choose", "चुनने में मदद")))]
    if intent == "suggest":
        s["stage"] = "collect_style"
        return [_message(s, _pick(s, "What style do you prefer?", "कैसा डिज़ाइन पसंद है?"),
                         (("minimal", "Minimal", "सादा"), ("detailed", "Detailed", "बारीक डिज़ाइन"), ("human", "Talk to team", "टीम से बात")))]
    if intent in ("minimal", "detailed"):
        s["style"] = intent
        return [_handoff(s, "needs_advice", f"Requests {intent} design shortlist")]
    if intent == "question":
        s["stage"] = "question"
        return [_message(s, _pick(s, "Please type your question, or send a voice note for our team. You can also type AGENT.",
                                 "अपना सवाल लिखें, या टीम के लिए voice note भेजें। AGENT भी लिख सकते हैं।"))]
    if intent == "later":
        s["stage"] = "later"
        return [_message(s, _pick(s,
            "Take your time. If you would like one reminder, tell us your preferred date and time. We will pass your request to the team; no reminder is scheduled automatically in this test.",
            "आराम से देखें। एक reminder चाहिए तो तारीख और समय बताएँ। आपका अनुरोध टीम को देंगे; इस टेस्ट में अपने आप reminder schedule नहीं होगा।"),
            (("browse", "No reminder", "याद न दिलाएँ"), ("human", "Ask the team", "टीम से बात")))]
    if intent == "browse":
        s["stage"] = "browsing"
        return [_message(s, _pick(s,
            f"Take your time. The catalogue is here: {CATALOGUE}. Message whenever you want help.",
            f"आराम से देखें। कैटलॉग यहाँ है: {CATALOGUE}। मदद चाहिए तो यहीं message करें।"))]
    s["stage"] = "menu"
    return [_resources(s)]


def transition(state: dict, event: dict) -> tuple[dict, list[dict]]:
    """Consume one authentic inbound event; caller persists the result atomically.

    Event: id (required), text, reply_id, message_type (or kind), context_id.
    context_id is transport provenance; the caller validates it against sent IDs.
    """
    s = copy.deepcopy(state)
    event_id = event.get("id")
    if not isinstance(event_id, str) or not event_id:
        raise ValueError("an authentic inbound event id is required")
    if event_id in s["handled"]:
        return s, []
    s["handled"].append(event_id)
    text = str(event.get("text") or "").strip()
    reply_id = event.get("reply_id")
    intent = _intent(text)
    sensitive = bool(re.search(r"(?:\d[ -]?){12,19}", text) or re.search(
        r"(?i)\b(?:cvv|pin|otp)\s*[:=]?\s*\d{3,8}\b", text))
    if sensitive:
        text = "Potential sensitive card/payment data received; review privately"
        s["sensitive_input_received"] = True
    is_button = bool(reply_id)
    if is_button:
        prefix = f"qf:{s['run_id']}:{s['rev']}:"
        if not isinstance(reply_id, str) or not reply_id.startswith(prefix):
            return s, []
        intent = reply_id[len(prefix):]
        if intent not in s.get("available_actions", []):
            return s, []
        if intent not in {a[0] for a in MENU + NEXT + SERVICES} | {
            "lang_en", "lang_hi", "custom", "suggest", "minimal", "detailed", "human", "select_design"}:
            return s, []
    # A stop is honoured even after handoff; all other automatic replies yield.
    if intent == "stop":
        already = s["stage"] == "stopped"
        s.update(stage="stopped", suppression=True, reason="customer_opt_out")
        s["rev"] += 1
        return s, [] if already else [_message(s, _pick(s,
            "Understood. We won't send sales follow-ups. You can still message us for order support.",
            "ठीक है। Sales follow-ups नहीं भेजेंगे। ऑर्डर की मदद के लिए कभी भी message कर सकते हैं।"))]
    if s["owner"] == "human" or s["suppression"]:
        if intent in ("payment", "support", "order", "human"):
            s["stage"] = {"payment": "payment_support", "support": "order_support", "order": "ready_order", "human": "human_requested"}[intent]
            s["reason"] = text
            s["owner"] = "human"
        return s, []
    s["rev"] += 1
    s["available_actions"] = []
    if not s["lang"] and re.search(r"[\u0900-\u097f]", text):
        inferred_lang = "hi"
    else:
        inferred_lang = "en"
    # Never copy likely card credentials into state summaries or outgoing text.
    # A long numeric order reference can also hit this cautious human-review path.
    if sensitive:
        s["lang"] = s["lang"] or inferred_lang
        s["sensitive_input_received"] = True
        return s, _route(s, "advice", "Potential sensitive card/payment data received; review privately")
    # Order intent is itself sufficient for a human; never force qualification.
    kind = event.get("message_type", event.get("kind", "text"))
    if kind in ("audio", "voice", "image", "video", "document", "unknown"):
        s["lang"] = s["lang"] or inferred_lang
        return s, _route(s, "media", f"Uninterpreted {kind}; {text}".strip())
    if intent in ("human", "payment", "support", "order"):
        s["lang"] = s["lang"] or inferred_lang
        return s, _route(s, intent, text)
    if intent in ("lang_en", "lang_hi"):
        first_language = s["lang"] is None
        s["lang"] = intent[-2:]
        if first_language:
            first = s.get("first_intent")
            if first and first not in ("greet", "unknown"):
                msgs = _route(s, first, s.get("first_question") or "")
                return s, [_message(s, _greeting(s)), *msgs][:2]
            if first == "unknown":
                return s, [_message(s, _greeting(s)), *_route(s, "unknown", s.get("first_question") or "")]
            s["stage"] = "menu"
            return s, [_message(s, _greeting(s)), _resources(s)]
        return s, [_message(s, _pick(s, "Language changed to English. Your previous choices are saved.",
                                    "भाषा हिन्दी कर दी है। आपके पहले चुने हुए विकल्प सुरक्षित हैं।")), _language_menu(s)]
    if s["stage"] == "start":
        s.update(stage="language", first_intent=intent, first_question=text)
        return s, [_message(s,
            "Welcome to CarbonCraft. Choose your language.\nCarbonCraft में आपका स्वागत है। अपनी भाषा चुनें।\nFor our team type AGENT. टीम के लिए AGENT लिखें।\nPrivate founder test · No real payment.",
            (("lang_en", "English", "English"), ("lang_hi", "हिन्दी", "हिन्दी")))]
    if s["stage"] == "language":
        # A customer who ignores the menu gets help, not an endless language loop.
        s["lang"] = inferred_lang
    if s["stage"] == "collect_design" and not is_button and intent in ("unknown", "design"):
        if not text or len(text) > 160:
            return s, _route(s, "unknown", "Design input needs review")
        if re.search(r"https?://|www\.", text, re.I):
            from urllib.parse import urlsplit
            parsed = urlsplit(text)
            if parsed.scheme != "https" or parsed.netloc != "carboncraft.in" or not parsed.path.startswith("/design/"):
                return s, _route(s, "advice", "Non-catalogue design link needs human review")
        s.update(design=text, stage="next_step")
        return s, [_message(s, _pick(s,
            f"Saved your design choice: {text}. The team will confirm the exact catalogue match. What next? Type AGENT for help.",
            f"आपकी डिज़ाइन पसंद रख ली है: {text}। टीम कैटलॉग से सही मिलान करेगी। आगे क्या करना चाहेंगे? मदद के लिए AGENT लिखें।"), NEXT)]
    if s["stage"] in ("collect_style", "later") and intent == "unknown":
        s["style" if s["stage"] == "collect_style" else "reminder_request"] = text
        return s, _route(s, "advice", text)
    return s, _route(s, intent, text)


def _language_menu(s):
    s["stage"] = "menu"
    return _resources(s)


def followup_eligible(state: dict, *, now: datetime, last_inbound: datetime,
                      last_bot_reply: datetime, pending_human=False) -> bool:
    """Pure virtual-clock eligibility only; never schedules/sends or resets quotas.

    V1 permits one nudge 4–6 hours after a useful bot reply, inside the authentic
    service window and 10:00–20:00 IST. Missing/naive timestamps are ineligible.
    """
    if any(t.tzinfo is None for t in (now, last_inbound, last_bot_reply)):
        return False
    if state.get("owner") != "bot" or state.get("suppression") or pending_human or state.get("nudge_count", 0):
        return False
    if state.get("stage") not in ("menu", "service_choice", "next_step", "collect_design"):
        return False
    inbound_age = (now - last_inbound).total_seconds()
    reply_age = (now - last_bot_reply).total_seconds()
    # A later customer reply invalidates the old bot answer's pending nudge.
    if last_inbound > last_bot_reply or not (0 <= inbound_age < 24 * 3600 and 4 * 3600 <= reply_age <= 6 * 3600):
        return False
    from datetime import timedelta
    hour = now.astimezone(timezone(timedelta(hours=5, minutes=30))).hour
    return 10 <= hour < 20

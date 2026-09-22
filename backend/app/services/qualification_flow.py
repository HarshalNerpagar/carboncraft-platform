"""Deterministic bilingual founder preview; no sends, payment verification or AI.

The runner owns recipient admission, reply provenance and delivery. Journey stage,
FAQ view, buying readiness and human ownership are deliberately separate.
"""
from __future__ import annotations

import copy
import hashlib
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit

VIDEO = "https://www.youtube.com/watch?v=742ZIBOSYqs"
CATALOGUE = "https://carboncraft.in/designs"
VIDEO_IMAGE = "https://i.ytimg.com/vi/742ZIBOSYqs/maxresdefault.jpg"
CATALOGUE_IMAGE = "https://carboncraft.in/images/catalogue.jpg?v=cc3"
AMEX_CATALOGUE = "https://metalexpress.in"
AMEX_IMAGE = "https://metalexpress.in/images/catalogue.jpg?v=wa1"
FAQ_URL = "https://carboncraft.in/faq"
SELF_VIDEO = "https://drive.google.com/file/d/14HNEfLAgZu2K-xHaTpue_uG5suqdKLiN/view"
RESTART = ("restart", "Restart test", "टेस्ट फिर शुरू")


def initial_state(run_id: str, *, welcome_version: str = "classic-v1") -> dict:
    if not isinstance(run_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", run_id):
        raise ValueError("run_id must be 1–64 URL-safe ASCII characters")
    return dict(run_id=run_id, welcome_version=welcome_version, rev=0, lang=None, stage="start", view="main", design=None,
                service=None, owner="bot", handled=[], suppression=False, first_intent=None,
                first_question=None, reason=None, shown_total=None, price_accepted=False,
                payment_verified=False, nudge_count=0, available_actions=[],
                buying_readiness="unknown", blocker=None, handoff_reason=None,
                human_requested=False, clarification_count=0, design_confirmed=False)


def _pick(s, en, hi):
    return hi if s.get("lang") == "hi" else en


def _message(s, body, buttons=()):
    body = re.sub(r"^([^\n]+)\n(?!\n)", r"\1\n\n", body)
    result = {"body": body, "buttons": [
        {"id": f"qf:{s['run_id']}:{s['rev']}:{a}", "title": _pick(s, en, hi)}
        for a, en, hi in buttons]}
    if len(result["buttons"]) > 3 or any(len(b["title"]) > 20 for b in result["buttons"]):
        raise ValueError("invalid reply buttons")
    if len(body) > (1024 if buttons else 4096):
        raise ValueError("message body too long")
    for action, _, _ in buttons:
        if action not in s.setdefault("available_actions", []):
            s["available_actions"].append(action)
    if buttons:
        result["footer"] = _pick(s, "Test only · Type RESTART to start again",
                                "टेस्ट फिर शुरू करने के लिए RESTART लिखें")
    return result


def _language_card(s):
    s["stage"] = "language"
    return _message(s, "*Welcome to CarbonCraft* 👋\n\nChoose your language 👇",
                    (("lang_en", "English", "English"), ("lang_hi", "हिन्दी", "हिन्दी"), RESTART))


def _cta(s, body, url, en_label, hi_label, image):
    if len(body) > 1024 or max(len(en_label), len(hi_label)) > 20:
        raise ValueError("CTA envelope exceeded")
    return dict(kind="cta", body=body, buttons=[], url=url,
                button_text=_pick(s, en_label, hi_label), image_url=image)


HUMAN = ("human", "Talk to team", "टीम से बात")
COMPACT_MAIN = (("design", "See designs", "डिज़ाइन देखें"), ("guide", "How it works", "कैसे होता है"), HUMAN)
MAIN = (("options", "Explore options", "विकल्प देखें"), ("faq", "Questions / FAQ", "सवाल / FAQ"), HUMAN)
OPTIONS = (("price", "Prices & services", "कीमत और सर्विस"), ("design", "Choose a design", "डिज़ाइन चुनें"),
           ("order", "Ready to order", "ऑर्डर करना है"))
NEXT = (("order", "Help me order", "ऑर्डर में मदद"), ("faq", "I have a question", "एक सवाल है"), HUMAN)
SERVICES = (("self", "Self-transfer", "खुद transfer"), ("full", "Full service", "टीम से transfer"), HUMAN)
FAQ_RETURN = (("back", "Back to my options", "मेरे विकल्प"), ("faq", "More questions", "और सवाल"), HUMAN)

FAQ = {
 "process": (
  "*How ordering works*\nChoose a design and service → review the total → book with the advance.\n\n*Self-transfer:* your existing card stays with you; the kit and guide explain chip transfer.\n*Full service:* send your card to our workshop; our team handles the transfer.\n\nAsk before paying if compatibility is unclear.",
  "*ऑर्डर कैसे होता है*\nडिज़ाइन और सर्विस चुनें → कुल कीमत देखें → एडवांस से बुक करें।\n\n*Self-transfer:* पुराना कार्ड आपके पास रहता है; kit और वीडियो से chip transfer करते हैं।\n*Full service:* कार्ड workshop भेजते हैं; टीम transfer करती है।\n\nCompatibility का doubt हो तो payment से पहले पूछें।"),
 "tap": (
  "*Tap-to-pay*\nClassic does *not* retain tap-to-pay.\n\nThe website lists *TapNpay at ₹6,999*, with a *₹2,000 advance*, full service only. Your chip needs checking before we confirm this option.\n\nWant the team to check your card? Use *Talk to team*. Do not send card numbers, CVV, PIN or OTP.",
  "*Tap-to-pay*\nClassic में tap-to-pay *नहीं* रहता।\n\nवेबसाइट पर *TapNpay ₹6,999*, *₹2,000 एडवांस* और केवल full service है। यह विकल्प confirm करने से पहले chip की जाँच चाहिए।\n\nअपने कार्ड के लिए पूछना है? *टीम से बात* चुनें। Card number, CVV, PIN या OTP न भेजें।"),
 "refund": (
  "*Advance & refunds*\nFor Classic, the ₹1,000 advance is *part of the total*, not an extra fee. It is refundable *until engraving starts*.\n\nIf you already have an order or want a refund, the team needs to check its current production/payment status. Our team will confirm the refund after checking.",
  "*एडवांस और रिफंड*\nClassic का ₹1,000 एडवांस *कुल कीमत का हिस्सा* है, extra charge नहीं। *Engraving शुरू होने तक* refundable है।\n\nपहले से ऑर्डर है या refund चाहिए तो टीम production/payment status जाँचेगी। जाँच के बाद टीम refund confirm करेगी।"),
 "cod": (
  "*Balance payment / COD*\nAn advance is still needed to book. The balance can be paid before dispatch or by COD.\n\nThe published COD policy adds *20% on the balance*. Ask the team for the final payable total before choosing COD. No payment is collected in this private test.",
  "*बाकी payment / COD*\nबुकिंग के लिए एडवांस ज़रूरी है। बाकी रकम dispatch से पहले या COD से दे सकते हैं।\n\nप्रकाशित COD policy में *बाकी रकम पर 20%* extra है। COD चुनने से पहले टीम से final payable total पूछें। इस निजी टेस्ट में payment नहीं लेना है।"),
 "delivery": (
  "*Delivery & shipping* 🚚\nTiming depends on your service and pincode. Full service also needs time for your card to reach our workshop.\n\nThe website lists *free standard shipping* and optional *₹400 doorstep pickup* for full service. Ask the team for the current estimate and final quote.",
  "*डिलीवरी और shipping* 🚚\nसमय आपकी सर्विस और pincode पर निर्भर है। Full service में कार्ड workshop पहुँचने का समय भी लगता है।\n\nवेबसाइट पर *standard shipping free* और full service में optional *doorstep pickup ₹400* है। टीम से मौजूदा समय और final quote पूछें।"),
 "trust": (
  "*Worried about sending your card?* 💬\nWith self-transfer, your original card stays with you. Full service means sending it to our workshop. The video above shows the process.\n\nWe never need your PIN, OTP or banking password. Tell our team your concern before you decide.",
  "*कार्ड भेजने को लेकर doubt है?* 💬\nSelf-transfer में पुराना कार्ड आपके पास रहता है। Full service में workshop भेजना होता है। ऊपर वीडियो में तरीका देख सकते हैं।\n\nPIN, OTP या banking password की ज़रूरत नहीं है। फैसला करने से पहले टीम से अपना doubt पूछें।"),
 "compatibility": (
  "*Card compatibility*\nIt depends on your card/chip and the service you choose. We cannot confirm a particular bank or card just from its name. Classic has no tap-to-pay.\n\nFor ATM, swipe, expiry or a specific card, the team should confirm the relevant limitations *before payment*. Please don't send a full card photo or card details.",
  "*कार्ड compatibility*\nयह आपके कार्ड/chip और चुनी हुई सर्विस पर निर्भर है। सिर्फ बैंक या कार्ड के नाम से confirm नहीं कर सकते। Classic में tap-to-pay नहीं है।\n\nATM, swipe, expiry या अपने कार्ड के बारे में *payment से पहले* टीम से limitations पूछें। पूरी card photo या card details न भेजें।"),
 "custom": (
  "*Your own design*\nYou can discuss custom artwork with our team. Share an artwork idea or a non-sensitive reference; engraving feasibility and the final quote need checking.\n\nThe ₹2,999 / ₹3,499 Classic catalogue prices are not a confirmed custom-artwork quote.",
  "*अपना डिज़ाइन*\nCustom artwork के लिए टीम से बात कर सकते हैं। Idea या बिना निजी जानकारी का reference भेजें; engraving संभव है या नहीं और final quote जाँचना होगा।\n\n₹2,999 / ₹3,499 Classic कैटलॉग के दाम हैं, custom artwork का confirmed quote नहीं।"),
 "privacy": (
  "*What details do we need?* 🔒\nYou can browse and ask questions without sharing bank-card details. Contact and delivery details go through the official order process.\n\nNever send your full card number, CVV, PIN, OTP or bank login here. Ask the team about any engraving-detail request.",
  "*कौन-सी details चाहिए?* 🔒\nदेखने और सवाल पूछने के लिए बैंक कार्ड की details नहीं चाहिए। Contact और delivery की जानकारी official order process में ली जाती है।\n\nपूरा card number, CVV, PIN, OTP या bank login यहाँ न भेजें। Engraving की जानकारी टीम से पूछें।"),
 "damage": (
  "*If chip transfer goes wrong*\nStop and ask our team before trying again. The website describes transfer help and replacement options; the team needs to check your case and the terms.\n\nIf your card is already damaged, tell the team what happened - without sharing card details.",
  "*Chip transfer में परेशानी हो तो*\nआगे कोशिश करने से पहले रुकें और टीम से पूछें। वेबसाइट पर transfer help और replacement के विकल्प हैं; टीम आपके case और terms जाँचेगी।\n\nकार्ड damage हुआ है तो क्या हुआ बताएँ - card details न भेजें।"),
 "expiry": (
  "*When your card expires*\nThe website lists chip re-transfer into your existing metal card at *₹499*.\n\nBefore you go ahead, the team checks the new chip's fit, your metal card's condition and the full service/shipping quote.",
  "*कार्ड expire होने पर*\nवेबसाइट पर पुराने metal card में नई chip re-transfer का दाम *₹499* है।\n\nआगे बढ़ने से पहले टीम नई chip का fit, metal card की हालत और पूरा service/shipping quote जाँचेगी।"),
 "legal": (
  "*What about my bank?*\nWe customise your existing card; we don't issue a bank account or credit limit. Your bank's cardholder terms still apply.\n\nWe can't promise bank approval. Check your bank's rules before proceeding; our team can explain our process.",
  "*बैंक के नियमों का क्या?*\nहम मौजूदा कार्ड customise करते हैं; नया account या credit limit नहीं देते। आपके बैंक के cardholder terms लागू रहते हैं।\n\nBank approval का वादा नहीं कर सकते। आगे बढ़ने से पहले बैंक के नियम जाँच लें; टीम प्रक्रिया बता सकती है।"),
 "kit": (
  "*What's in self-transfer?* 🛠️\nThe metal card, transfer tools and a step-by-step guide. The tutorial shows the process.\n\nNot comfortable doing it yourself? Ask our team before ordering, or explore full service.",
  "*Self-transfer में क्या मिलता है?* 🛠️\nMetal card, transfer tools और step-by-step guide। Tutorial में तरीका देख सकते हैं।\n\nखुद करने में doubt है? ऑर्डर से पहले टीम से पूछें या full service देखें।"),
}


def _normal(text):
    return re.sub(r"\s+", " ", text.casefold()).strip(" .!?।")


def _contains(text, phrases):
    return any(re.search(r"(?<!\w)" + re.escape(p) + r"(?!\w)", text) for p in phrases)


def _design_preference(text):
    """Only bounded, explicit references; arbitrary text is never a design."""
    t = _normal(text)
    match = re.fullmatch(r"(gold|golden|silver|black|गोल्ड|सिल्वर|काला)(?: (?:colou?r|card|wala|वाला)){0,3}", t)
    if match:
        return {"colour": {"golden":"gold", "गोल्ड":"gold", "सिल्वर":"silver", "काला":"black"}.get(match[1], match[1])}
    if t in {"rolex", "rolex card", "ace", "ace feather", "ace of spades", "xau/usd trader", "trader", "crown 7", "cancer", "scorpio"}:
        return {"design": text.strip()}
    return None


def _intent(text):
    t = _normal(text)
    if not t or t in ("flow test", "flow test v2", "hi", "hello", "hey", "नमस्ते", "namaste"):
        return "greet"
    # Opt-out commands are deliberate; product questions containing 'stop' are not.
    if t in ("stop", "unsubscribe", "not interested", "नहीं चाहिए", "nahi chahiye", "band karo", "मत भेजो") or re.fullmatch(
            r"(?:please )?(?:stop|don't|do not) (?:messaging(?: me)?|messages|message me|sending messages|sales messages|follow ups|follow-ups)(?: please)?", t):
        return "stop"
    if _contains(t, ("payment failed", "payment done", "i paid", "already paid", "payment kar diya", "payment kiya", "payment ho gaya", "money deducted", "पैसे कट", "पेमेंट कर दिया")) or t == "paid":
        return "payment"
    if _contains(t, ("my order", "existing order", "order status", "track order", "cancel my order", "refund my", "i want a refund", "refund please", "complaint", "my chip broke", "my card is damaged", "card stuck", "मेरा कार्ड खराब", "मेरा ऑर्डर", "शिकायत", "refund chahiye")):
        return "support"
    # Contact requests are help intent, never purchase intent. Explicit negation
    # must not turn a preference against calls into a request for one.
    no_call = bool(re.search(r"\b(?:do not|don't|dont|no|not)(?: want to)?\s+call\b|\bcall\s+(?:mat|nahi|nahin)\b|कॉल मत", t))
    if not no_call and (re.search(r"\b(?:phone|contact|mobile|whatsapp)\s+(?:number|no)\b", t)
            or re.search(r"\b(?:call|coll|kol)\s+(?:me|karo|kro|karna|karke|krke|kar|kr)\b", t)
            or _contains(t, ("number debo", "number do", "number bhejo", "फोन नंबर", "कॉल करो"))):
        return "human"
    if no_call:
        return "unknown"
    if _contains(t, ("agent", "human", "call me", "call karo", "talk to someone", "talk to team", "talk to a person", "support please", "team se baat", "टीम से बात", "कॉल करो")):
        return "human"
    if t in ("english", "en", "अंग्रेजी", "अंग्रेज़ी"):
        return "lang_en"
    if t in ("hindi", "hi please", "हिंदी", "हिन्दी", "hinglish", "hindi please", "hindi mein"):
        return "lang_hi"
    if _contains(t, ("not ready", "don't want to buy", "do not want to buy", "don't want to order", "do not want to order", "not buying", "not ordering", "order nahi", "abhi nahi", "अभी नहीं")):
        return "later"
    if _contains(t, ("how to order", "how can i order", "how can i odar", "order kaise", "ऑर्डर कैसे", "how does it work", "how it works", "process", "kaise hota", "तरीका")):
        return "faq_process"
    if (_contains(t, ("too expensive", "expensive", "too costly", "budget", "mahangi", "mehenga", "mehngi", "mahanga", "महंगा", "महंगी"))
            or re.search(r"\b(?:price|rate|cost)\s+(?:bahut\s+)?(?:jyada|jayda|zyada)\b|\b\d{2,5}\s+tak\b", t)):
        return "budget"
    if re.search(r"\b(?:baad|bad)\s+(?:mein|me)\b|\b(?:kuch din baad|maybe \d+ weeks?|in \d+ weeks?)\b", t):
        return "later"
    if t == "order" or _contains(t, ("ready to order", "place my order", "want to order", "order now", "buy now", "want to buy", "order karna hai", "ऑर्डर करना है", "payment link")):
        return "order"
    if _contains(t, ("check my card", "check compatibility for", "check my compatibility")):
        return "compatibility_check"
    # Preserve product and question together instead of the first keyword winning.
    if _contains(t, ("amex", "american express", "american card", "अमेरिकन एक्सप्रेस")):
        return "amex_price" if _contains(t, ("price", "cost", "how much", "rate", "charges", "kitna", "kitne", "कीमत", "दाम")) else "amex"
    if _contains(t, ("privacy", "what details", "what information", "card details", "कौन सी जानकारी", "कौन सी details")):
        return "faq_privacy"
    if _contains(t, ("legal", "bank approval", "bank permission", "allowed", "कानूनी", "बैंक की अनुमति")):
        return "faq_legal"
    if _contains(t, ("damage", "damaged", "break", "guarantee", "warranty", "टूट", "खराब हो")):
        return "faq_damage"
    if _contains(t, ("expire", "expires", "expired", "expiry", "renew", "renewal", "एक्सपायर", "expire hone")):
        return "faq_expiry"
    if _contains(t, ("kit", "tools", "किट", "क्या मिलेगा")):
        return "faq_kit"
    if _contains(t, ("refund", "refundable", "cancel", "रिफंड", "वापस")):
        return "faq_refund"
    if _contains(t, ("cod", "cash on delivery")):
        return "faq_cod"
    if _contains(t, ("delivery", "shipping", "dispatch", "post office", "डिलीवरी", "कितने दिन", "kitne din")):
        return "faq_delivery"
    if _contains(t, ("safe", "safety", "trust", "scam", "bank approval", "सुरक्षित", "fraud", "security")):
        return "faq_trust"
    if _contains(t, ("compatibility", "compatible", "swipe", "atm", "my card", "मेरे कार्ड")):
        return "faq_compatibility"
    if _contains(t, ("tap", "tap-to-pay", "tapnpay", "nfc", "टैप")):
        return "faq_tap"
    if (_contains(t, ("apna photo", "apni photo", "meri photo", "my photo", "my picture", "own photo", "अपना फोटो", "अपनी फोटो"))
            or re.search(r"\b(?:name|naam)\s+(?:bhi\s+)?(?:print|engrave|likh)\b", t)):
        return "faq_custom"
    if _contains(t, ("website", "site link", "web link", "वेबसाइट")):
        return "website"
    if _contains(t, ("address", "location", "shop kaha", "shop kahan", "पता", "लोकेशन")):
        return "location"
    if _design_preference(t):
        return "design_preference"
    if _contains(t, ("custom", "my own artwork", "own artwork", "own design", "अपना डिज़ाइन", "कस्टम")):
        return "faq_custom"
    if _contains(t, ("self transfer", "self-transfer", "self transfer video", "खुद ट्रांसफर", "खुद transfer", "ट्रांसफर वीडियो")) and _contains(t, ("video", "tutorial", "guide", "how", "kaise", "वीडियो", "कैसे")):
        return "self_video"
    if _contains(t, ("self transfer", "self-transfer", "full service", "full-service")) and re.search(r"\b(?:how|what|kya|kaise)\b", t):
        return "faq_process"
    if _contains(t, ("self transfer", "self-transfer", "खुद transfer", "खुद ट्रांसफर")):
        return "self"
    if _contains(t, ("full service", "full-service", "फुल सर्विस")):
        return "full"
    if _contains(t, ("price", "pricing", "how much", "charges", "charge", "mrp", "payment list", "pement list", "cost", "rate", "kitna", "kitne", "कीमत", "दाम", "कितना", "advance", "balance", "transfer")):
        return "price"
    if _contains(t, ("later", "baad mein", "baad me", "बाद में")):
        return "later"
    if _contains(t, ("browsing", "just looking", "browse", "अभी देख")):
        return "browse"
    if _contains(t, ("self transfer video", "tutorial video", "transfer tutorial", "video bhejo")) or t in ("video", "tutorial", "वीडियो"):
        return "self_video"
    if t in ("faq", "questions", "question", "सवाल"):
        return "faq"
    if _contains(t, ("design", "designs", "catalogue", "catalog", "card ka photo", "designs ki photo", "डिज़ाइन", "डिजाइन")):
        return "design"
    return "unknown"


def _main(s, *, reset=False):
    if reset:
        s.update(stage="menu", view="main")
    if s.get("welcome_version") in {"video-faq-v3", "video-faq-preview-v3"}:
        return _route(s, "faq")[0]
    compact = s.get("welcome_version") == "compact-v2"
    body = _pick(s,
        "*What would you like to explore?* 💬\nTap an option below, or type your question.",
        "*आप क्या जानना चाहेंगे?* 💬\nनीचे चुनें या अपना सवाल लिखें।")
    if compact:
        body += _pick(s, "\n\nFor common questions, type *FAQ*.", "\n\nआम सवालों के लिए *FAQ* लिखें।")
    return _message(s, body, COMPACT_MAIN if compact else MAIN)


def _welcome(s):
    s.update(stage="menu", view="main", buying_readiness="exploring")
    if s.get("welcome_version") in {"video-faq-v3", "video-faq-preview-v3"}:
        return [_cta(s, _pick(s,
            "🎥 Watch this video to learn about *CarbonCraft* and *how to place your order*.",
            "🎥 *CarbonCraft* और *ऑर्डर करने का तरीका* जानने के लिए यह वीडियो देखें।"),
            VIDEO, "Watch video", "वीडियो देखें", VIDEO_IMAGE), *_route(s, "faq")]
    prices = _price_card(s, ())
    prices.update(kind="image", asset_key=prices.pop("header_asset_key"))
    if s.get("welcome_version") == "compact-v2":
        return [prices, _main(s)]
    return [
        prices,
        _cta(s, _pick(s,
            "🎥 Watch this video to learn about *CarbonCraft* and *how to place your order*.",
            "🎥 *CarbonCraft* और *ऑर्डर करने का तरीका* जानने के लिए यह वीडियो देखें।"), VIDEO, "Watch video", "वीडियो देखें", VIDEO_IMAGE),
        _cta(s, _pick(s, "*Find your favourite design* ✨\n\n👇 Tap *Browse designs* below to open the catalogue.",
                     "*अपना पसंदीदा डिज़ाइन चुनें* ✨\n\n👇 कैटलॉग खोलने के लिए नीचे *डिज़ाइन देखें* पर टैप करें।"), CATALOGUE, "Browse designs", "डिज़ाइन देखें", CATALOGUE_IMAGE),
        _amex_card(s),
        _main(s),
    ]


def _amex_card(s):
    return _cta(s, _pick(s,
        "*American Express designs* 💳\nExplore the collection on MetalExpress.",
        "*American Express डिज़ाइन* 💳\nMetalExpress पर यह कलेक्शन देखें।"),
        AMEX_CATALOGUE, "View AmEx designs", "AmEx डिज़ाइन देखें", AMEX_IMAGE)


def _process_image(s):
    if s.get("process_image_shown"):
        return []
    s["process_image_shown"] = True
    return [dict(kind="image", asset_key="transfer_options", buttons=[], body=_pick(s,
        "*Self-transfer or full service?* 🛠️\nHere’s how each option works.\n\nProcess illustration.",
        "*खुद ट्रांसफर करें या टीम से करवाएँ?* 🛠️\nइस चित्र में दोनों तरीके देखें।"))]


def _price_card(s, buttons=SERVICES):
    result = _message(s, _pick(s,
        "*Classic Metal prices* 💳\n\n🛠️ *Self-transfer - ₹2,999*\nYour card stays with you. Kit + video guide included.\n₹1,000 advance + ₹1,999 balance.\n\n📦 *Full service - ₹3,499*\nSend your card to our team. We handle the chip transfer.\n₹1,000 advance + ₹2,499 balance.\n\nThe advance is *part of the total* and refundable until engraving starts.\n\nClassic has no tap-to-pay. COD and optional extras cost more.\n\nWhat would you like to explore? 👇",
        "*Classic मेटल कार्ड की कीमत* 💳\n\n🛠️ *खुद ट्रांसफर करें - ₹2,999*\nकार्ड आपके पास रहेगा। किट और वीडियो गाइड साथ मिलेंगे।\n₹1,000 एडवांस + ₹1,999 बाकी।\n\n📦 *टीम से करवाएँ - ₹3,499*\nअपना कार्ड टीम को भेजें। चिप ट्रांसफर हम करेंगे।\n₹1,000 एडवांस + ₹2,499 बाकी।\n\nएडवांस *कुल कीमत में शामिल* है। Engraving शुरू होने तक refundable है।\n\nClassic में tap-to-pay नहीं है। COD और अतिरिक्त सेवाओं का खर्च अलग है।\n\nक्या जानना चाहेंगे? 👇"), buttons)
    result["header_asset_key"] = "price_hi" if s.get("lang") == "hi" else "price_en"
    return result


def _price(s):
    s.update(stage="service_choice", view="main", buying_readiness="considering", blocker="price_or_service")
    return _price_card(s)


def _self_video(s):
    return _cta(s, _pick(s,
        "*Self-transfer video* 🎥\n\nSee how to move the chip using the kit. Your original card stays with you.\n\nTap below to watch 👇",
        "*खुद चिप ट्रांसफर करने का वीडियो* 🎥\n\nकिट से चिप ट्रांसफर करने का तरीका देखें। आपका पुराना कार्ड आपके पास रहता है।\n\nवीडियो देखने के लिए नीचे टैप करें 👇"), SELF_VIDEO, "Watch self-transfer", "वीडियो देखें", None)


def _faq(s, topic):
    s.update(view="faq_answer", blocker=topic, last_faq=topic, clarification_count=0)
    # Do not move the purchase stage or erase chosen design/service.
    return _message(s, _pick(s, *FAQ[topic]), FAQ_RETURN)


def _faq_hub(s, page="faq"):
    s["view"] = "faq"
    topics = (
        ("faq_price", "Prices & services", "कीमत और सर्विस"),
        ("faq_process", "How ordering works", "ऑर्डर कैसे होता है"),
        ("self_video", "Self-transfer video", "ट्रांसफर वीडियो"),
        ("faq_trust", "Is my card safe?", "कार्ड सुरक्षित है?"),
        ("faq_compatibility", "Tap / ATM / swipe", "Tap / ATM / swipe"),
        ("faq_refund", "Advance & refunds", "एडवांस और रिफंड"),
        ("faq_cod", "Cash on delivery", "कैश ऑन डिलीवरी"),
        ("faq_delivery", "Delivery & shipping", "डिलीवरी और शिपिंग"),
        HUMAN,
    )
    result = _message(s, _pick(s,
        "*Have a question?* 💬\n\nChoose a common question below.\n\nYou can also type your own question ✍️",
        "*कोई सवाल है?* 💬\n\nनीचे आम सवालों में से चुनें।\n\nअपना सवाल भी लिख सकते हैं ✍️"))
    result.update(kind="list", button_text=_pick(s,"Common questions","आम सवाल"),
        rows=[{"id":f"qf:{s['run_id']}:{s['rev']}:{action}","title":_pick(s,en,hi)} for action,en,hi in topics])
    s["available_actions"].extend(action for action,_,_ in topics if action not in s["available_actions"])
    result["footer"] = _pick(s,"Test only · Type RESTART to start again","टेस्ट फिर शुरू करने के लिए RESTART लिखें")
    return result


def _handoff(s, stage, reason):
    s.update(stage=stage, owner="human", reason=reason, handoff_reason=reason, suppression=True, view="handoff")
    s["human_requested"] = stage == "human_requested"
    if stage == "ready_order":
        s["buying_readiness"] = "ready_to_order"
    if stage == "payment_support":
        s["blocker"] = "payment_verification"
        body = _pick(s,
            "*Payment help requested*\nOur team needs to check the payment; this is *not confirmation*. Please don't pay again while it is checked.\n\nSend an order reference if available - never a card number, CVV, PIN or OTP.\n*Team hours: 10 AM–8 PM IST.*",
            "*Payment जाँचने का अनुरोध*\nटीम payment जाँचेगी; यह *confirmation नहीं* है। जाँच होने तक दोबारा payment न करें।\n\nऑर्डर नंबर हो तो भेजें - card number, CVV, PIN या OTP नहीं।\n*टीम: सुबह 10 से रात 8 बजे IST।*")
    else:
        body = _pick(s,
            "*Your request is in the team queue* 🙋\n\nYour choices are saved. You can type your question here - adding more detail is optional.\n\n*Team hours: 10 AM to 8 PM IST.*\nPrivate test: no real payment.",
            "*आपका अनुरोध टीम की कतार में है* 🙋\n\nआपके चुने विकल्प सुरक्षित हैं। अपना सवाल यहीं लिख सकते हैं - और जानकारी देना optional है।\n\n*टीम: सुबह 10 से रात 8 बजे IST।*\nनिजी टेस्ट: असली payment नहीं।")
        if stage == "ready_order" and s.get("design") and s.get("service") in ("self", "full"):
            total = 2999 if s["service"] == "self" else 3499
            s["shown_total"] = total
            body += _pick(s, f"\n\n*Your selection:* {s['design']} · Classic {s['service']} · ₹{total:,} catalogue total with online balance. ₹1,000 advance is included; extras need a final quote.",
                          f"\n\n*आपकी पसंद:* {s['design']} · Classic {s['service']} · ऑनलाइन balance पर कैटलॉग कुल ₹{total:,}। ₹1,000 एडवांस शामिल है; extras का final quote चाहिए।")
    return _message(s, body, (RESTART,))


def _back(s):
    s["view"] = "main"
    if s["stage"] == "service_choice":
        return [_price(s)]
    if s["stage"] == "collect_design":
        return _route(s, "design")
    if s["stage"] == "next_step":
        return [_message(s, _pick(s, "*Your choices are saved.* What would you like to do next?",
                                 "*आपके चुने विकल्प सुरक्षित हैं।* अब क्या करना चाहेंगे?"), NEXT)]
    return [_main(s)]


def _route(s, intent, text=""):
    if intent == "guide":
        return [_cta(s, _pick(s,
            "🎥 Watch this video to learn about *CarbonCraft* and *how to place your order*.",
            "🎥 *CarbonCraft* और *ऑर्डर करने का तरीका* जानने के लिए यह वीडियो देखें।"),
            VIDEO, "Watch video", "वीडियो देखें", VIDEO_IMAGE), _faq(s, "process")]
    if intent == "website":
        return [_cta(s, _pick(s, "*Browse our website* ✨\n\nSee the designs and their details below.",
            "*हमारी वेबसाइट देखें* ✨\n\nनीचे डिज़ाइन और उनकी जानकारी देखें।"),
            CATALOGUE, "Browse designs", "डिज़ाइन देखें", CATALOGUE_IMAGE), _main(s)]
    if intent == "location":
        s["blocker"] = "location_request"
        return [_handoff(s, "needs_advice", "Customer asked for workshop/location details")]
    if intent == "budget":
        s.update(blocker="budget", view="budget", price_accepted=False)
        return [_message(s, _pick(s,
            "*Looking for a lower price?* 💬\n\nClassic self-transfer is ₹2,999; full service is ₹3,499. The ₹1,000 advance is part of the total.\n\nIf that is outside your budget, you can browse or return later. There is no need to decide now.",
            "*कम बजट में देख रहे हैं?* 💬\n\nClassic खुद ट्रांसफर ₹2,999 और टीम से ट्रांसफर ₹3,499 है। ₹1,000 एडवांस कुल कीमत में शामिल है।\n\nबजट से बाहर हो तो आराम से देखें या बाद में लौटें। अभी फैसला करना ज़रूरी नहीं।"),
            (("design", "See designs", "डिज़ाइन देखें"), ("later", "Maybe later", "बाद में"), HUMAN))]
    if intent == "amex_price":
        s.update(product_family="amex", blocker="product_price", view="amex_price")
        return [_amex_card(s), _message(s, _pick(s,
            "*Price for an American Express design* 💳\n\nChoose the design from the collection and send its link here. Our team can confirm the price for that design and service.\n\nNeed help with the quote? Tap below.",
            "*American Express डिज़ाइन की कीमत* 💳\n\nकलेक्शन से डिज़ाइन चुनकर उसका लिंक यहाँ भेजें। टीम उस डिज़ाइन और सर्विस की कीमत confirm कर सकती है।\n\nकीमत पूछने में मदद चाहिए? नीचे चुनें।"),
            (HUMAN, ("amex", "AmEx designs", "AmEx डिज़ाइन"), ("faq", "Questions / FAQ", "सवाल / FAQ")))]
    if intent == "design_preference":
        preference = _design_preference(text)
        if preference:
            s.update(**preference, design_confirmed=False, clarification_count=0)
        messages = _route(s, "design")
        messages[0]["body"] = _pick(s,
            "*Preference saved* ✨\n\nBrowse the designs below and send the one you like. We will confirm the exact match before ordering.\n\n👇 Tap *Browse designs* below.",
            "*आपकी पसंद रख ली है* ✨\n\nनीचे डिज़ाइन देखें और पसंद वाला भेजें। ऑर्डर से पहले सही डिज़ाइन confirm करेंगे।\n\n👇 नीचे *डिज़ाइन देखें* पर टैप करें।")
        return messages
    if intent in ("human", "order", "payment", "support", "media", "compatibility_check"):
        stage = {"human":"human_requested", "order":"ready_order", "payment":"payment_support", "support":"order_support", "media":"needs_advice", "compatibility_check":"needs_advice"}[intent]
        return [_handoff(s, stage, text or s.get("blocker") or intent)]
    if intent.startswith("faq_") and intent[4:] in FAQ:
        return [*_process_image(s)] + [_faq(s, intent[4:])] if intent == "faq_process" else [_faq(s, intent[4:])]
    if intent in ("faq", "question", "faq_more", "faq_payment", "faq_fulfilment"):
        menu = _faq_hub(s)
        menu["body"] += _pick(s, "\n\n📖 All FAQs: ", "\n\n📖 सभी जवाब: ") + FAQ_URL
        return [menu]
    if intent == "faq_price":
        stage = s["stage"]
        body = _price(s)["body"]
        s.update(stage=stage, view="faq_answer", last_faq="price", available_actions=[])
        result = _message(s, body, FAQ_RETURN)
        result["header_asset_key"] = "price_hi" if s.get("lang") == "hi" else "price_en"
        return [result]
    if intent == "price":
        return [_price(s)]
    if intent == "self_video":
        return [_self_video(s), _message(s, _pick(s, "*Need a hand?* 💬\n\nAsk a question or speak to our team.", "*मदद चाहिए?* 💬\n\nसवाल पूछें या टीम से बात करें।"), FAQ_RETURN)]
    if intent == "amex":
        s["product_family"] = "amex"
        return [_amex_card(s), _main(s)]
    if intent in ("tap", "custom", "advice"):
        return [_faq(s, {"tap":"tap", "custom":"custom", "advice":"compatibility"}[intent])]
    if intent == "back":
        return _back(s)
    if intent == "options":
        s["view"] = "options"
        return [_message(s, _pick(s, "*Explore CarbonCraft*\nChoose where to begin. You can type *AGENT* for a person at any time.",
                                 "*CarbonCraft के विकल्प*\nकहाँ से शुरू करना चाहेंगे? किसी भी समय *AGENT* लिखकर टीम से बात करें।"), OPTIONS)]
    if intent in ("self", "full"):
        s.update(service=intent, shown_total=2999 if intent == "self" else 3499, stage="next_step", view="main", buying_readiness="considering")
        balance = s["shown_total"] - 1000
        title = "Self-transfer" if intent == "self" else "Full service"
        return [*([_self_video(s)] if intent == "self" else _process_image(s)), _message(s, _pick(s,
            f"*{title}* {'🛠️' if intent == 'self' else '📦'}\n\n*Total: ₹{s['shown_total']:,}*\n₹1,000 advance + ₹{balance:,} balance.\n\n" + ("Your card stays with you. We send the kit and video guide." if intent == "self" else "Send your card to our team. We handle the chip transfer.") + "\n\nClassic has no tap-to-pay. COD and optional extras cost more.\n\nHow can we help next? 👇",
            f"*{'खुद ट्रांसफर करें' if intent == 'self' else 'टीम से ट्रांसफर करवाएँ'}* {'🛠️' if intent == 'self' else '📦'}\n\n*कुल: ₹{s['shown_total']:,}*\n₹1,000 एडवांस + ₹{balance:,} बाकी।\n\n" + ("कार्ड आपके पास रहेगा। हम किट और वीडियो गाइड भेजेंगे।" if intent == "self" else "अपना कार्ड टीम को भेजें। चिप ट्रांसफर हम करेंगे।") + "\n\nClassic में tap-to-pay नहीं है। COD और अतिरिक्त सेवाओं का खर्च अलग है।\n\nअब किस बात में मदद चाहिए? 👇"), NEXT)]

    if intent in ("design", "select_design"):
        s.update(stage="collect_design", view="main", buying_readiness="considering")
        return [_cta(s, _pick(s, "*Find your favourite design* ✨\n\n👇 Tap *Browse designs* below to open the catalogue.\n\nLike a design? Send its link here 💬",
                             "*अपना पसंदीदा डिज़ाइन चुनें* ✨\n\n👇 कैटलॉग खोलने के लिए नीचे *डिज़ाइन देखें* पर टैप करें।\n\nडिज़ाइन पसंद आया? उसका लिंक यहाँ भेजें 💬"), CATALOGUE, "Browse designs", "डिज़ाइन देखें", CATALOGUE_IMAGE),
                *([_amex_card(s)] if s.get("welcome_version") == "compact-v2" else []),
                _message(s, _pick(s, "Need help choosing, or have a question?", "चुनने में मदद या कोई सवाल है?"),
                         (("suggest","Help me choose","चुनने में मदद"),("faq","Ask a question","सवाल पूछें"),HUMAN))]
    if intent == "suggest":
        s.update(stage="collect_style", view="main")
        return [_message(s, _pick(s, "*What style do you like?*", "*कैसा style पसंद है?*"),
                         (("minimal","Minimal","सादा"),("detailed","Detailed","बारीक डिज़ाइन"),HUMAN))]
    if intent in ("minimal", "detailed"):
        s["style"] = intent
        return [_handoff(s, "needs_advice", f"Requests {intent} design shortlist")]
    if intent == "later":
        s.update(stage="later", view="main", blocker="timing")
        return [_message(s, _pick(s,
            "*Take your time.*\nYou can return whenever you want. If you'd like a reminder, tell us a date/time and the team can review the request. *No reminder is scheduled automatically in this test.*",
            "*आराम से देखें।*\nजब चाहें वापस message करें। Reminder चाहिए तो तारीख/समय बताएँ; टीम अनुरोध देख सकती है। *इस टेस्ट में अपने आप reminder schedule नहीं होगा।*"),
                         (("browse","No reminder","Reminder नहीं"),("faq","A question first","पहले एक सवाल"),HUMAN))]
    if intent == "browse":
        s.update(stage="browsing", view="main")
        return [_message(s, _pick(s, "*Browse at your pace.* Your choices are saved. Message whenever you need help.",
                                 "*आराम से देखें।* आपके विकल्प सुरक्षित हैं। मदद चाहिए तो message करें।"), MAIN)]
    if intent == "unknown":
        s["clarification_count"] = s.get("clarification_count", 0) + 1
        s.update(blocker="unclear_request", view="clarification")
        return [_message(s, _pick(s,
            "I haven't understood that yet. *Is it a product question or help choosing?* You can pick below or speak to our team." if s["clarification_count"] == 1 else "I still don't have a clear answer for that. *Our team can help.* Use the button below, or browse the common questions - your choices are saved.",
            "यह बात अभी समझ नहीं आई। *प्रोडक्ट का सवाल है या चुनने में मदद चाहिए?* नीचे चुनें या टीम से बात करें।" if s["clarification_count"] == 1 else "इसका स्पष्ट जवाब मेरे पास नहीं है। *टीम मदद कर सकती है।* नीचे चुनें या आम सवाल देखें - आपके विकल्प सुरक्षित हैं।"), MAIN)]
    return [_main(s, reset=True)]


def _design_candidate(text):
    if not text or len(text) > 160 or "?" in text or re.search(r"\b(?:how|what|why|can|does|is|will|kya|kaise|safe|price|refund|delivery)\b", text, re.I):
        return None
    if re.search(r"https?://|www\.", text, re.I):
        parsed = urlsplit(text)
        return text if parsed.scheme == "https" and parsed.netloc == "carboncraft.in" and parsed.path.startswith("/design/") and not parsed.query and not parsed.fragment else None
    match = re.fullmatch(r"(?:design|डिज़ाइन)\s*:\s*(.{1,80})", text, re.I)
    if match:
        return match[1].strip()
    known = {"ace", "ace feather", "ace of spades", "xau/usd trader", "trader", "crown 7", "cancer", "scorpio"}
    return text if _normal(text) in known else None


def transition(state: dict, event: dict) -> tuple[dict, list[dict]]:
    s = copy.deepcopy(state)
    event_id = event.get("id")
    if not isinstance(event_id, str) or not event_id:
        raise ValueError("an authentic inbound event id is required")
    if event_id in s["handled"]:
        return s, []
    s["handled"].append(event_id)
    text = str(event.get("text") or "").strip()
    intent = _intent(text)
    sensitive = bool(re.search(r"(?:\d[ -]?){12,19}", text) or re.search(r"(?i)\b(?:cvv|pin|otp)\s*[:=]?\s*\d{3,8}\b", text))
    if sensitive:
        text = "Potential sensitive card/payment data received; review privately"
        s["sensitive_input_received"] = True
    reply = event.get("reply_id")
    # This module is used only by explicitly enrolled private test sessions.
    # A restart button may come from an older card in this run, but never a prior run.
    restart_reply = (isinstance(reply, str) and
                     re.fullmatch(r"qf:" + re.escape(s["run_id"]) + r":\d+:restart", reply))
    restart_text = not reply and _normal(text) in {"restart", "restart test", "टेस्ट फिर शुरू"}
    if not sensitive and (restart_reply or restart_text):
        new_id = hashlib.sha256((s["run_id"] + ":" + event_id).encode()).hexdigest()[:12]
        fresh = initial_state(new_id, welcome_version=s.get("welcome_version", "classic-v1"))
        fresh["handled"] = s["handled"]
        fresh["rev"] = 1
        return fresh, [_language_card(fresh)]
    if reply:
        prefix = f"qf:{s['run_id']}:{s['rev']}:"
        current = (isinstance(reply, str) and reply.startswith(prefix)
                   and reply[len(prefix):] in s.get("available_actions", []))
        # A genuine older card is still a menu. Only the runner can establish
        # this proof by matching its sent message ID and exact button/list label.
        previous = (re.fullmatch(r"qf:" + re.escape(s["run_id"]) + r":(\d+):([a-z_]+)", reply)
                    if isinstance(reply, str) and event.get("verified_reply_id") == reply else None)
        if not current and not (previous and 0 < int(previous[1]) <= s["rev"]):
            return s, []
        intent = reply.rsplit(":", 1)[1]
    if intent == "stop":
        already = s["stage"] == "stopped"
        s.update(stage="stopped", suppression=True, reason="customer_opt_out", blocker="opt_out", available_actions=[])
        s["rev"] += 1
        return s, [] if already else [_message(s, _pick(s, "Understood. *Sales follow-ups are stopped.* You can still message us for order support.",
                                                     "ठीक है। *Sales follow-ups बंद हैं।* ऑर्डर की मदद के लिए message कर सकते हैं।"), (RESTART,))]
    if s["owner"] == "human" or s["suppression"]:
        if intent in ("payment", "support", "order", "human"):
            s["stage"] = {"payment":"payment_support","support":"order_support","order":"ready_order","human":"human_requested", "compatibility_check":"needs_advice"}[intent]
            s.update(reason=text, handoff_reason=text, owner="human")
            if intent == "order": s["buying_readiness"] = "ready_to_order"
        elif text and not sensitive:
            s["handoff_detail"] = text[:240]
        return s, []
    s["rev"] += 1
    s["available_actions"] = []
    inferred = "hi" if re.search(r"[\u0900-\u097f]", text) else "en"
    if sensitive:
        s["lang"] = s["lang"] or inferred
        s["blocker"] = "sensitive_input"
        return s, [_handoff(s, "needs_advice", text)]
    kind = event.get("message_type", event.get("kind", "text"))
    if kind in ("audio", "voice", "image", "video", "document", "unknown"):
        s["lang"] = s["lang"] or inferred
        s["blocker"] = "media_needs_review"
        return s, _route(s, "media", f"Uninterpreted {kind}; human review needed")
    if intent in ("human", "payment", "support", "order", "compatibility_check"):
        s["lang"] = s["lang"] or inferred
        return s, _route(s, intent, text)
    if intent in ("lang_en", "lang_hi"):
        first_language = s["lang"] is None
        s["lang"] = intent[-2:]
        if first_language:
            if s.get("welcome_version") in {"video-faq-v3", "video-faq-preview-v3"}:
                return s, _welcome(s)
            first = s.get("first_intent")
            if first and first not in ("greet", "unknown"):
                return s, _route(s, first, s.get("first_question") or "")
            return s, _welcome(s)
        return s, [_message(s, _pick(s, "*Language changed to English.* Your choices are saved.",
                                    "*भाषा हिन्दी कर दी है।* आपके विकल्प सुरक्षित हैं।")), *_back(s)]
    if s["stage"] == "start":
        s.update(stage="language", first_intent=intent, first_question=text)
        return s, [_language_card(s)]
    if s["stage"] == "language":
        if s.get("welcome_version") in {"video-faq-v3", "video-faq-preview-v3"}:
            return s, [_language_card(s)]
        s["lang"] = inferred
        s["stage"] = "menu"
    if s["stage"] == "collect_design" and not reply:
        candidate = _design_candidate(text)
        if candidate is not None and intent in ("unknown", "design", "design_preference"):
            s.update(design=candidate, design_confirmed=False, stage="next_step", view="main", clarification_count=0)
            return s, [_message(s, _pick(s, f"*Design preference saved:* {candidate}\nThe team will confirm the exact catalogue match. What next?",
                                         f"*डिज़ाइन पसंद रख ली:* {candidate}\nटीम कैटलॉग से सही match confirm करेगी। अब क्या करना चाहेंगे?"), NEXT)]
        if intent == "unknown":
            # Never turn an arbitrary question or unknown URL into an order selection.
            s["blocker"] = "design_reference_unclear"
    if s["stage"] == "later" and intent == "unknown" and re.search(r"\b(?:tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|sunday|am|pm|next|कल)\b|\d", text, re.I):
        s["reminder_request"] = text[:160]
        return s, [_handoff(s, "needs_advice", "Reminder requested; no automatic schedule")]
    if intent == "price" and not reply and s["stage"] in ("collect_design", "next_step", "collect_style"):
        intent = "faq_price"
    if intent != "unknown":
        s["clarification_count"] = 0
    return s, _route(s, intent, text)


def classification(state: dict) -> dict:
    """PII-free stage summary for a founder-only CRM note; never a paid verdict."""
    stage = state.get("stage", "start")
    queue = ("payment_support" if stage == "payment_support" else
             "order_support" if stage == "order_support" else
             "ready_to_order" if stage == "ready_order" else
             "human_help" if state.get("owner") == "human" else
             "suppressed" if state.get("suppression") else "self_service")
    raw_blocker = state.get("blocker")
    blocker = {"price_or_service":"price", "payment_verification":"payment", "process":"process",
               "trust":"trust", "legal":"trust", "privacy":"trust", "compatibility":"compatibility",
               "tap":"compatibility", "expiry":"compatibility", "damage":"compatibility",
               "custom":"custom", "delivery":"delivery", "refund":"refund", "cod":"payment",
               "kit":"process", "unclear_request":"unknown", "design_reference_unclear":"design",
               "media_needs_review":"unknown", "sensitive_input":"unknown", "timing":"timing",
               "budget":"budget", "product_price":"price", "location_request":"location",
               "opt_out":"opt_out"}.get(raw_blocker, raw_blocker if raw_blocker in (None,"design") else "unknown")
    handoff_reason = {"human_requested":"explicit_human_request", "ready_order":"explicit_order_request",
                      "payment_support":"payment_verification", "order_support":"existing_order_support"}.get(stage)
    if state.get("owner") == "human" and not handoff_reason:
        handoff_reason = "sensitive_input" if state.get("sensitive_input_received") else "media_review" if raw_blocker == "media_needs_review" else "reminder_request" if state.get("reminder_request") else "advice_requested"
    evidence = []
    for present, name in ((state.get("design"),"design_preference"), (state.get("service"),"service_preference"),
                           (state.get("shown_total"),"quote_shown"), (state.get("last_faq"),"faq_requested"),
                           (state.get("human_requested"),"human_requested"), (stage=="ready_order","order_requested"),
                           (stage=="payment_support","payment_reported_unverified")):
        if present: evidence.append(name)
    return {"queue":queue,"stage":stage,"buying_readiness":state.get("buying_readiness","unknown"),
            "blocker":blocker,"handoff_reason":handoff_reason,"owner":state.get("owner","bot"),
            "human_requested":bool(state.get("human_requested")),"evidence":evidence,
            "payment_verified":False,"price_accepted":bool(state.get("price_accepted",False))}


def followup_eligible(state: dict, *, now: datetime, last_inbound: datetime,
                      last_bot_reply: datetime, pending_human=False) -> bool:
    """Virtual-clock check only; the founder runner never schedules these nudges."""
    if any(t.tzinfo is None for t in (now, last_inbound, last_bot_reply)):
        return False
    if state.get("owner") != "bot" or state.get("suppression") or pending_human or state.get("nudge_count", 0):
        return False
    if state.get("stage") not in ("menu", "service_choice", "next_step", "collect_design"):
        return False
    inbound_age, reply_age = (now-last_inbound).total_seconds(), (now-last_bot_reply).total_seconds()
    if last_inbound > last_bot_reply or not (0 <= inbound_age < 86400 and 14400 <= reply_age <= 21600):
        return False
    from datetime import timedelta
    return 10 <= now.astimezone(timezone(timedelta(hours=5, minutes=30))).hour < 20

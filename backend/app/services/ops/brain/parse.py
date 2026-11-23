"""Deterministic parser for the team's ops messages (ARCHITECTURE.md §7). Pure: no IO, no DB, no LLM.

It reads the way the team already writes in the WhatsApp group (Marathi in Roman and Devanagari, Hinglish, English):

    +91 98xxx xxxxx remaining payment and shippment      -> made
    98xxxxxxxx shipment / courier lav / print kadhun courier lav -> ship
    yache 2400 cod lav / Rs.3599 COD / COD karaych ahe     -> cod (amount)
    98xxxxxxxx refund / pickup / DIY / full service / self transfer
    advance aley ka? / payment aala ka / verify karun ghya -> payment question
    kuthe ahe / status? / courier lavl ka?                 -> where question
    tracking details share kara                            -> tracking

``parse(text)`` returns an ``Intent``. ``needs_llm`` is True only when the message looks like ops talk the rules could
not settle (an order reference with no known verb, or an asset/stock question). Chit-chat (birthdays, festivals,
"ok ok", emojis) is ``kind="none"`` with ``needs_llm=False``: the bot stays silent.

Phones come out as their last 10 digits (what ``queries.find_orders`` matches), order codes as ``CC-2611-0042`` (or the
``2611-0042`` tail form), amounts as ``Decimal``. Devanagari and other Indic digits are folded to ASCII first.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Optional

# ---------------------------------------------------------------- intents
KINDS = (
    "made",          # production finished: "<phone> remaining payment and shipment"
    "ship",          # dispatch it: "shipment", "courier lav", "print kadhun courier lav"
    "cod",           # cash on delivery for X: "2400 cod lav", "COD Rs.3599"
    "refund",        # refund asked
    "pickup",        # reverse pickup of the customer's card (full service)
    "service",       # DIY / full service / self transfer
    "make",          # start making: "card banava", "banvaycha"
    "return",        # parcel came back: "COD return", "RTO", "parat aala"
    "tracking",      # share the tracking: "tracking details share kara"
    "payment_q",     # "advance aley ka?", "payment aala ka", "verify karun ghya", "advance pending"
    "balance_q",     # "balance kiti", "kiti cod ye", "remaining kiti"
    "where_q",       # "kuthe ahe", "status?", "courier lavl ka?", "card receive zal ka?"
    "stats_q",       # "kiti cards banavle aaj", "any pending orders?"
    "asset_q",       # "kona kade ... photo ahe ka", "mirror silver ahe ka" (LLM)
    "none",          # chit-chat or nothing ops-related: stay silent
)
ACTIONABLE = frozenset({"made", "ship", "cod", "refund", "pickup", "service", "make", "return"})
QUESTIONS = frozenset({"tracking", "payment_q", "balance_q", "where_q", "stats_q", "asset_q"})


@dataclass(frozen=True)
class OrderRef:
    kind: str            # "phone" | "code"
    value: str           # last 10 digits | "CC-2611-0042" | "2611-0042" | "0042"
    raw: str = ""

    @property
    def query(self) -> str:
        """What to hand to queries.find_orders()."""
        return self.value


@dataclass(frozen=True)
class Intent:
    kind: str
    order_refs: tuple[OrderRef, ...] = ()
    amount: Optional[Decimal] = None
    confidence: float = 0.0
    needs_llm: bool = False
    service: Optional[str] = None        # "diy" | "full_service" for kind="service"
    courier: Optional[str] = None        # "dtdc", "india_post", "delhivery", ... when named
    lang: str = "en"                     # en | mr | hi (reply language)
    is_question: bool = False
    rule: str = ""                       # which rule matched (debugging/tests)
    amounts: tuple[Decimal, ...] = ()    # every amount seen (the first is .amount)

    @property
    def actionable(self) -> bool:
        return self.kind in ACTIONABLE

    @property
    def phones(self) -> tuple[str, ...]:
        return tuple(r.value for r in self.order_refs if r.kind == "phone")

    @property
    def codes(self) -> tuple[str, ...]:
        return tuple(r.value for r in self.order_refs if r.kind == "code")


# ---------------------------------------------------------------- normalisation
def fold_digits(text: str) -> str:
    """Any Unicode decimal digit (Devanagari ०-९, Arabic-Indic, full-width ...) -> ASCII 0-9."""
    if not text:
        return ""
    out = []
    for ch in text:
        if ch.isdigit() and not ("0" <= ch <= "9"):
            try:
                out.append(str(unicodedata.decimal(ch)))
                continue
            except (TypeError, ValueError):
                pass
        out.append(ch)
    return "".join(out)


_INVISIBLE = re.compile(r"[​-‏‪-‮⁠-⁤﻿­]")


def normalise(text: str) -> str:
    """Fold digits, drop zero-width marks (WhatsApp mentions carry U+2068/2069), collapse whitespace."""
    t = fold_digits(text or "")
    t = _INVISIBLE.sub("", t).replace("⁨", "").replace("⁩", "")
    t = t.replace(" ", " ")
    return re.sub(r"[ \t]+", " ", t).strip()


# ---------------------------------------------------------------- phones
_AWB_BEFORE = re.compile(r"(?:awb|tracking|track|docket|consignment|utr|ref)\W{0,3}(?:no\.?|number|id|#)?\W{0,3}$", re.IGNORECASE)


def _phone_from_digits(d: str, plus: bool) -> Optional[str]:
    """Last 10 digits when `d` is a plausible phone, else None."""
    n = len(d)
    if n == 10 and d[0] in "6789":
        return d
    if n == 11 and d[0] == "0" and d[1] in "6789":
        return d[1:]
    if n == 12 and d.startswith("91") and d[2] in "6789":
        return d[2:]
    if n == 13 and d.startswith("091") and d[3] in "6789":
        return d[3:]
    if plus and not d.startswith("91") and 10 <= n <= 15:   # international (+49 172 1234567): last 10 digits
        return d[-10:]
    return None


@dataclass(frozen=True)
class _Span:
    start: int
    end: int
    value: str
    raw: str


def _phone_spans(text: str, skip: tuple[tuple[int, int], ...] = ()) -> list[_Span]:
    """Phones typed any way: '+91 98765 43210', '+919876543210', '098765-43210', glued to words ('yache9876543210').
    Digit groups split by one space/dash/dot are joined greedily (longest valid phone wins), so a number typed after
    the phone ('98765 43210 2400 cod') stays an amount. Numbers right after 'AWB'/'tracking'/'UTR' are not phones."""
    spans: list[_Span] = []
    for m in re.finditer(r"\+?\d(?:[ \-.]?\d)*", text):
        plus = m.group().startswith("+")
        base = m.start() + (1 if plus else 0)
        groups = [(base + g.start(), base + g.end(), g.group()) for g in re.finditer(r"\d+", m.group().lstrip("+"))]
        i = 0
        while i < len(groups):
            best: Optional[tuple[int, str]] = None
            digits = ""
            for j in range(i, len(groups)):
                digits += groups[j][2]
                if len(digits) > 15:
                    break
                p = _phone_from_digits(digits, plus and i == 0)
                if p:
                    best = (j, p)
            if best is None:
                i += 1
                continue
            j, p = best
            start = groups[i][0] - (1 if plus and i == 0 else 0)
            end = groups[j][1]
            inside_skip = any(a < end and start < b for a, b in skip)
            left_char = text[start - 1] if start > 0 else " "
            after_awb = bool(_AWB_BEFORE.search(text[max(0, start - 20):start]))
            awb_like = left_char.isalpha() and start >= 2 and text[start - 2].isdigit()   # 7X123... AWBs
            if not (inside_skip or after_awb or awb_like):
                spans.append(_Span(start, end, p, text[start:end]))
            i = j + 1
    return spans


def extract_phones(text: str) -> list[str]:
    """Phones in the text as last-10-digit strings, in order, de-duplicated."""
    t = normalise(text)
    out: list[str] = []
    for s in _phone_spans(t):
        if s.value not in out:
            out.append(s.value)
    return out


def phone_key(text: str) -> Optional[str]:
    """One phone typed any way -> last 10 digits (or None)."""
    ph = extract_phones(text)
    return ph[0] if ph else None


# ---------------------------------------------------------------- order codes
_CODE = re.compile(r"(?<![A-Za-z0-9])(cc)[\s\-_#]*(\d{4})[\s\-_]*(\d{1,4})(?!\d)", re.IGNORECASE)
_CODE_TAIL = re.compile(r"(?<![\w\-#])(\d{4})-(\d{3,4})(?![\w\-])")
_CODE_HASH = re.compile(r"(?<![\w#])#(\d{3,4})(?!\d)")


def _code_spans(text: str) -> list[_Span]:
    spans: list[_Span] = []
    for m in _CODE.finditer(text):
        spans.append(_Span(m.start(), m.end(), f"CC-{m.group(2)}-{m.group(3).zfill(4)}", m.group()))
    taken = [(s.start, s.end) for s in spans]
    for rx, fmt in ((_CODE_TAIL, lambda m: f"{m.group(1)}-{m.group(2).zfill(4)}"), (_CODE_HASH, lambda m: m.group(1).zfill(4))):
        for m in rx.finditer(text):
            if any(a <= m.start() < b for a, b in taken):
                continue
            spans.append(_Span(m.start(), m.end(), fmt(m), m.group()))
    return sorted(spans, key=lambda s: s.start)


def extract_codes(text: str) -> list[str]:
    out: list[str] = []
    for s in _code_spans(normalise(text)):
        if s.value not in out:
            out.append(s.value)
    return out


# ---------------------------------------------------------------- amounts
_NUM = r"(\d{1,3}(?:,\d{2,3})+|\d{1,7})(?:\.(\d{1,2}))?"
_AMOUNT_RXS = (
    re.compile(r"(?:rs\.?|inr|₹|rupees?)\s*" + _NUM, re.IGNORECASE),                       # Rs.3599, ₹2400, INR 2,400
    re.compile(_NUM + r"\s*(?:/-|/=)", re.IGNORECASE),                                        # 3,599/-
    re.compile(_NUM + r"\s*(?:rs\b\.?|rupees?\b|₹|rupay\w*|rupaye)", re.IGNORECASE),        # 1000rs, 800 rupees
    re.compile(_NUM + r"\s*(?:cod|c\.o\.d)\b", re.IGNORECASE),                               # 2400 cod
    re.compile(r"\b(?:cod|c\.o\.d)\s*(?:of\s*|amount\s*|ka\s*|che\s*|chya\s*)?(?:rs\.?|₹)?\s*" + _NUM, re.IGNORECASE),  # cod 2400
    re.compile(r"\b(?:refund|advance|balance|remaining|baki|baaki)\s*(?:of\s*|amount\s*)?(?:rs\.?|₹)?\s*" + _NUM, re.IGNORECASE),
    re.compile(_NUM + r"\s*(?:refund|advance|balance|remaining)\b", re.IGNORECASE),
)


def _to_decimal(whole: str, frac: Optional[str]) -> Optional[Decimal]:
    try:
        v = Decimal(whole.replace(",", "") + ("." + frac if frac else ""))
    except (InvalidOperation, ValueError):
        return None
    return v if Decimal("0") < v < Decimal("10000000") else None


def _amount_spans(text: str, blocked: list[tuple[int, int]]) -> list[_Span]:
    seen: list[_Span] = []
    for rx in _AMOUNT_RXS:
        for m in rx.finditer(text):
            g = 1
            num_start, num_end = m.start(g), m.end(g)
            if any(a < num_end and num_start < b for a, b in blocked):
                continue
            if any(s.start <= num_start < s.end or num_start <= s.start < num_end for s in seen):
                continue
            v = _to_decimal(m.group(1), m.group(2))
            if v is None:
                continue
            seen.append(_Span(num_start, num_end, str(v), m.group()))
    return sorted(seen, key=lambda s: s.start)


def extract_amounts(text: str) -> list[Decimal]:
    t = normalise(text)
    blocked = [(s.start, s.end) for s in _phone_spans(t)] + [(s.start, s.end) for s in _code_spans(t)]
    out: list[Decimal] = []
    for s in _amount_spans(t, blocked):
        d = Decimal(s.value)
        if d not in out:
            out.append(d)
    return out


def _bare_numbers(text: str, blocked: list[tuple[int, int]]) -> list[Decimal]:
    """Plain numbers (3-6 digits) not inside a phone, code or other amount: '2400 cod lav' style fallbacks."""
    out = []
    for m in re.finditer(r"(?<![\w.,])(\d{1,3}(?:,\d{3})+|\d{3,6})(?![\w,]|\.\d)", text):
        if any(a < m.end() and m.start() < b for a, b in blocked):
            continue
        v = _to_decimal(m.group(1), None)
        if v is not None and v >= 100:
            out.append(v)
    return out


# ---------------------------------------------------------------- language
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
_MR_WORDS = re.compile(
    r"\b(ahe|aahe|ahet|aala|aali|aale|ala|aley|aleye|alay|ka|kay|ky|kuthe|kute|kiti|lav|lava|lavun|lavla|lavl|lavli|"
    r"kara|kra|karun|karaych|karaychay|karayche|zala|zale|zal|jhala|jhale|jhal|jhalet|zalet|yache|yacha|yachi|yecha|yeche|"
    r"hyache|hyacha|tyache|tyacha|nahi|nhi|banava|banva|banvaycha|banavun|banavle|kadhun|gheun|ghya|de|dya|pahije|"
    r"phije|udya|aaj|mhane|mhanun|re|bagh|bagha|zalyavar|houn|hoil|asel)\b", re.IGNORECASE)
_HI_WORDS = re.compile(
    r"\b(hai|hain|kya|kahan|kaha|kab|kitna|kitne|bhejo|bhej|lagao|laga|karo|kar|chahiye|aaya|aayi|gaya|gayi|nahi hai|"
    r"mila|mil|wala|wale|isme|kuch|bhi|abhi|kal|yeh|ye|uska|iska)\b", re.IGNORECASE)
_MR_DEV = re.compile(r"(आहे|आला|आलं|आली|का\b|कुठे|किती|लाव|करा|झाला|झालं|झाले|नाही|बनवा|पाहिजे|याचे|याचा)")
_HI_DEV = re.compile(r"(है|क्या|कहाँ|कहां|कितना|भेजो|लगाओ|चाहिए|आया|नहीं)")


def detect_lang(text: str) -> str:
    """'mr' | 'hi' | 'en' for the reply language (Roman or Devanagari input)."""
    t = text or ""
    if _DEVANAGARI.search(t):
        mr, hi = len(_MR_DEV.findall(t)), len(_HI_DEV.findall(t))
        return "hi" if hi > mr else "mr"
    mr, hi = len(_MR_WORDS.findall(t)), len(_HI_WORDS.findall(t))
    if mr == 0 and hi == 0:
        return "en"
    return "hi" if hi > mr else "mr"


# ---------------------------------------------------------------- keyword rules
def _rx(*alts: str) -> re.Pattern[str]:
    return re.compile("(?:" + "|".join(alts) + ")", re.IGNORECASE)


SHIP_WORD = r"(?:\b(?:ship+m?e?n?t|shipping|shiping|ship|courier|curier|currier|dispatch)\b|शिपमेंट|कुरियर)"
COD_WORD = r"(?:\bcod\b|c\.o\.d|cash on delivery|सीओडी|कॅश ऑन डिलिव्हरी)"
_NEG_COD = _rx(r"\b(?:bina|without|no|vina|विना|बिना)\s+cod\b", r"\bcod\s+(?:nahi|nko|nako|nhi|not|no)\b")
_MADE = _rx(
    r"remaining\s+(?:payment|pay|paymnt|pymt)?\s*(?:and|&|n|\+)?\s*" + SHIP_WORD,
    r"remaining\s+(?:payment|pay)\b",
    r"remaining\s+gheun\s+" + SHIP_WORD,
    r"remaining\s+(?:gheun|ghe|ghya)\b",
    r"\bbalance\s+(?:payment\s+)?(?:and|&)\s+" + SHIP_WORD,
    r"\bcards?\s+(?:ready|tayar|taiyar|banla|banle|zala|zale|jhala|jhale|jhalet|zalet|done|ban\s+gaya|ban\s+gaye)\b",
    r"\b(?:ready|tayar|taiyar)\s+(?:ahe|aahe|hai|zala|jhala)\b",
    r"\bjhalet\b|\bzalet\b",
    r"\bban\s+gay[ae]\b",
    r"\bmade\b|\bmarked\s+made\b",
    r"कार्ड\s*तयार|तयार\s*आहे|बनवून\s*झाल",
)
_SHIP = _rx(
    SHIP_WORD + r"\s+(?:lav|lava|lavun|lavane|lavto|lavte|kar|kara|book|karo|bhejo|lagao|de|dya)\b",
    r"print\s+kadhun\s+(?:courier|" + SHIP_WORD + r")",
    r"\b(?:courier|curier)\s+(?:lav|lava|lavun|kar|kara|de|dya)\b",
    r"\bbook\s+(?:the\s+)?(?:shipment|courier)\b",
    r"\bremaining\s+(?:ale|aale|aala|aali|aaley|aley|ala)\s+(?:ahe\s+)?" + SHIP_WORD,
    r"(?:^|\s)" + SHIP_WORD + r"\s*$",                       # "<phone> shippment"
    r"शिपमेंट\s*लाव|कुरियर\s*लाव",
)
_COD = _rx(COD_WORD)
_REFUND = _rx(r"\brefund\w*\b", r"\bpaise?\s+(?:wapas|parat)\b", r"\bmoney\s+back\b", r"रिफंड|परत\s*पैसे")
_PICKUP = _rx(r"\bpick\s?-?up\b", r"\bpikup\b", r"पिकअप")
_RETURN = _rx(r"\bcod\s+return\b", r"\brto\b", r"\breturn(?:ed)?\b", r"\bparat\s+(?:aala|aali|aale|ala)\b", r"रिटर्न")
_DIY = _rx(r"\bd\.?i\.?y\.?\b", r"\bself[\s\-]*transfer\b", r"\bself\s+chip\b", r"full\s+service\s+cancel", r"डीआयवाय")
_FULL = _rx(r"\bfull[\s\-]*service\b", r"\bfull[\s\-]*serv\b", r"फुल\s*सर्व्हिस")
_SERVICE_CHANGE = _rx(r"service\s+(?:type|option)?\s*change", r"\bchange\s+(?:to|kar|kara|kela|keli)\b", r"\bbadal\w*")
_MAKE = _rx(
    r"\bcard\s+(?:banava|banva|banvaycha|banavaycha|banavun|banvun|bana|banao|banado|banaa\s?do)\b",
    r"\bbanvaych\w*\b", r"\bbanavaych\w*\b", r"\bbanavun\s+(?:taka|tak|ghe|de)\b",
    r"\bcard\s+ready\s+kar\w*\b", r"\bmake\s+(?:the\s+)?card\b", r"\bstart\s+(?:making|production)\b",
    r"कार्ड\s*बनवा|बनवायच",
)
_TRACKING = _rx(r"\btracking\b.*\b(?:share|send|pathav|bhej|de|dya|kar|kra|kara)\w*", r"\btracking\s+(?:details|link|number|no)\b",
                r"\bawb\b", r"ट्रॅकिंग")
_PAY_Q = _rx(
    r"\b(?:advance|payment|paise|paisa|pement|paymnt|amount)\s+(?:ala|aala|aali|aale|aley|aleye|alay|aaley|aaya|aayi|"
    r"received|recieved|came|aa\s+gaya|mila|jama)\b",
    r"\b(?:ala|aala|aley|aaley|aleye)\s+ka\b",
    r"\bverif\w*\b", r"\badvance\s+(?:pending|baki|baaki|nahi|nhi|remaining)\b",
    r"\bpayment\s+(?:pending|done|status|ss)\b", r"\bpaid\s*\?",
    r"पेमेंट\s*आल|पैसे\s*आल|अॅडव्हान्स\s*आल|ऍडव्हान्स|आलं\s*का|आला\s*का",
)
_BAL_Q = _rx(
    r"\b(?:balance|remaining|baki|baaki|due)\s+(?:amount\s+)?(?:kiti|ky|kay|kitna|how\s+much|kitne|ky\s+ye|kay\s+ahe)\b",
    r"\bkiti\s+(?:cod|balance|remaining|baki|baaki|paise|amount)\b",
    r"\bhow\s+much\s+(?:balance|is\s+(?:left|due|pending|remaining))\b",
    r"\bbalance\s+amount\b.*\?|\bbalance\s+amount\s+ky\b", r"किती\s*(?:बाकी|सीओडी|पैसे)",
)
_WHERE_Q = _rx(
    r"\bkuthe\b|\bkute\b|\bkahan\b|\bkaha\s+hai\b|\bwhere\b", r"\bstatus\b", r"\bkabar\b", r"\bkab\s+tak\b",
    r"\b(?:courier|shipment|card)\s+(?:lavl|lavla|lavli|gela|geli|gel|gaya|receive|recieve|received|aal|aala|ala)\w*\s*(?:ka|kya|ahe\s+ka)?",
    r"\bkadhi\b|\bkevha\b", r"\bupdate\s*\?", r"कुठे|स्टेटस|कधी",
)
_STATS_Q = _rx(
    r"\bkiti\s+cards?\b", r"\bhow\s+many\s+cards?\b", r"\bany\s+pending\s+(?:orders?|cards?)\b",
    r"\bwhat'?s\s+pending\b", r"\bpending\s+(?:kiti|kay|ky|orders\s*\?)", r"\bkitne\s+cards?\b",
)
_ASSET_Q = _rx(
    r"\bkona\s?(?:kade|kd|kad|kde)\b", r"\bkonakade\b", r"\bkiske\s+paas\b", r"\banyone\s+(?:has|have)\b",
    r"\bphoto\s+(?:ahe|aahe|hai)\s+(?:ka|kya)\b", r"\bplain\s+cards?\b.*\b(?:ahe|aahe|hai|stock)\b",
    r"\bstock\s+(?:ahe|aahe|hai|madhe|me)\b", r"\bin\s+stock\b",
)
_QUESTION = re.compile(r"\?|\b(?:ka|kay|ky|kya|kiti|kuthe|kahan|kitna|kadhi|how|what|where|when|why|which|kona|kon)\s*[?.!]*\s*$|"
                       r"\b(?:anybody|anyone|koni)\b", re.IGNORECASE)
_CHITCHAT = _rx(
    r"\bhappy\s+(?:birthday|bday|diwali|dipawali|deepawali|dussehra|dasara|holi|new\s+year|ganesh|navratri|"
    r"independence|anniversary)\b", r"\bhbd\b", r"\bcongrat\w*\b", r"\bgood\s+(?:morning|night|evening)\b",
    r"\bshubh\b", r"\bbirthday\b", r"वाढदिवस|शुभेच्छा|दिवाळी",
)
_COURIERS = {
    "dtdc": r"\bdtdc\b", "india_post": r"\bindia\s*post\b|\bspeed\s*post\b|\bpost(?:al)?\b", "delhivery": r"\bdelhivery\b|\bdelivery\s+(?:co|company)\b",
    "bluedart": r"\bblue\s*dart\b", "xpressbees": r"\bxpress\s*bees\b", "ekart": r"\bekart\b", "shiprocket": r"\bshiprocket\b",
    "dhl": r"\bdhl\b", "fedex": r"\bfedex\b", "ups": r"\bups\b",
}
_EMOJI_ONLY = re.compile(r"^[\W_]*$", re.UNICODE)


def _courier(text: str) -> Optional[str]:
    for name, rx in _COURIERS.items():
        if re.search(rx, text, re.IGNORECASE):
            return name
    return None


# ---------------------------------------------------------------- the parser
def parse(text: str, *, has_reply_context: bool = False) -> Intent:
    """Classify one team message. `has_reply_context`: the message replies to an order card / message whose order is
    known, so a verb without a phone/code is still actionable ("yache 2400 cod lav")."""
    t = normalise(text)
    lang = detect_lang(t)
    if not t or _EMOJI_ONLY.match(t):
        return Intent("none", lang=lang, rule="empty")

    code_spans = _code_spans(t)
    phone_spans = _phone_spans(t, tuple((s.start, s.end) for s in code_spans))
    refs = tuple([OrderRef("code", s.value, s.raw) for s in code_spans] +
                 [OrderRef("phone", s.value, s.raw) for s in phone_spans])
    refs = tuple(dict.fromkeys(refs))
    blocked = [(s.start, s.end) for s in phone_spans + code_spans]
    amount_spans = _amount_spans(t, blocked)
    amounts = [Decimal(s.value) for s in amount_spans]
    # text with refs removed, so "9876543210 kuthe" does not read digits as words
    words = t
    for s in sorted(phone_spans + code_spans, key=lambda s: -s.start):
        words = words[:s.start] + " " + words[s.end:]
    words = re.sub(r"\s+", " ", words).strip()
    is_q = bool(_QUESTION.search(words))
    has_ref = bool(refs) or has_reply_context
    courier = _courier(words)

    def out(kind: str, conf: float, rule: str, **kw: object) -> Intent:
        amt = amounts[0] if amounts else None
        if kind == "cod" and amt is None:
            bare = _bare_numbers(t, blocked)
            amt = bare[0] if bare else None
            all_amts = tuple(bare) if bare else ()
        else:
            all_amts = tuple(amounts)
        if not has_ref and kind in ACTIONABLE | {"tracking", "payment_q", "balance_q", "where_q"}:
            conf = min(conf, 0.4)    # a verb with no order: nothing to act on without reply context
        return Intent(kind, refs, amt, conf, bool(kw.pop("needs_llm", False)), lang=lang, is_question=is_q, rule=rule,
                      courier=courier, amounts=all_amts, **kw)  # type: ignore[arg-type]

    # chit-chat wins over everything when there is no order reference: birthdays, festivals, greetings
    if _CHITCHAT.search(words) and not refs:
        return Intent("none", lang=lang, is_question=is_q, rule="chitchat")

    # --- questions first when phrased as questions (so "advance aley ka?" is not read as an action)
    if _ASSET_Q.search(words) and not refs:
        return Intent("asset_q", (), None, 0.5, True, lang=lang, is_question=True, rule="asset")
    if _STATS_Q.search(words) and not refs:
        return out("stats_q", 0.8, "stats")
    if _TRACKING.search(words) and not _MADE.search(words):
        return out("tracking", 0.9, "tracking")
    if _BAL_Q.search(words):
        return out("balance_q", 0.9, "balance_q")
    if _PAY_Q.search(words) and not _MADE.search(words) and not (_SHIP.search(words) and not is_q):
        return out("payment_q", 0.85 if is_q or "verif" in words.lower() or "pending" in words.lower() else 0.7, "payment_q")

    # --- actions
    neg_cod = bool(_NEG_COD.search(words))
    made = bool(_MADE.search(words))
    if _RETURN.search(words) and not made:
        strong = re.search(r"\bcod\s+return\b|\brto\b|\breturned\b|\bparat\s+(?:aala|aali|aale|ala)\b|रिटर्न", words, re.IGNORECASE)
        if strong or (not is_q and not _REFUND.search(words)):
            return out("return", 0.8, "return")
    if _REFUND.search(words):
        return out("refund", 0.9, "refund")
    if (_DIY.search(words) or _FULL.search(words)) and re.search(r"service\s+(?:type|option)?\s*change|\bchange\s+to\b", words, re.I):
        return out("service", 0.9, "service_change", service="diy" if _DIY.search(words) else "full_service")
    if _COD.search(words) and not neg_cod and not is_q:
        return out("cod", 0.9, "cod")
    if made:
        return out("made", 0.95 if "remaining" in words.lower() else 0.85, "made")
    if _SHIP.search(words) or (neg_cod and re.search(SHIP_WORD + r"|\blav\b", words, re.IGNORECASE)):
        return out("ship", 0.9, "ship")
    if _PICKUP.search(words) and not is_q:
        return out("pickup", 0.9, "pickup")
    if _MAKE.search(words):
        return out("make", 0.8, "make")
    if _DIY.search(words) or _FULL.search(words):
        svc = "diy" if _DIY.search(words) else "full_service"
        # a bare "DIY" caption (screenshot label) is a service *statement*; it only acts with an order reference
        conf = 0.85 if has_ref and (_SERVICE_CHANGE.search(words) or len(words.split()) <= 3) else 0.5
        return out("service", conf, "service", service=svc)
    if _COD.search(words) and is_q:
        return out("balance_q", 0.8, "cod_q")
    if _PICKUP.search(words) and is_q:
        return out("where_q", 0.6, "pickup_q")
    if _WHERE_Q.search(words) or (is_q and has_ref):
        return out("where_q", 0.85 if _WHERE_Q.search(words) else 0.6, "where_q")

    # --- an order reference with words we do not know: the LLM may read it (when enabled); else silence
    if refs:
        rest = re.sub(r"[^\wऀ-ॿ]+", " ", words).strip()
        if not rest:
            return Intent("where_q", refs, None, 0.6, False, lang=lang, is_question=True, rule="bare_ref")
        return Intent("none", refs, amounts[0] if amounts else None, 0.2, True, lang=lang, is_question=is_q,
                      rule="unknown_with_ref", amounts=tuple(amounts))
    return Intent("none", (), None, 0.0, False, lang=lang, is_question=is_q, rule="silent")


# ---------------------------------------------------------------- file names (shipping labels)
_LABEL = re.compile(r"shipping[_\- ]?label[_\- ]?([A-Za-z0-9]{6,24})(?:[_\- ]\d+)?\.pdf$", re.IGNORECASE)
_AWB_TEXT = re.compile(r"\b(?:awb|tracking)\s*(?:no\.?|number|#|:)?\s*[:\-]?\s*([A-Za-z0-9]{8,24})\b", re.IGNORECASE)


def awb_from_filename(name: Optional[str]) -> Optional[str]:
    """Shipping_Label_7X123398859.pdf -> '7X123398859' (Shiprocket / India Post / DTDC label names)."""
    if not name:
        return None
    m = _LABEL.search(name.strip())
    if not m:
        return None
    awb = m.group(1).upper()
    return awb if re.search(r"\d", awb) else None


def awb_from_text(text: Optional[str]) -> Optional[str]:
    """'AWB 7X123398859' / 'tracking no: 1234567890123' in a caption or extracted PDF text."""
    if not text:
        return None
    m = _AWB_TEXT.search(normalise(text))
    if not m:
        return None
    awb = m.group(1).upper()
    return awb if sum(c.isdigit() for c in awb) >= 6 else None

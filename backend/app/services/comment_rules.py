"""
CarbonCraft AI System - Comment Sentinel: deterministic fast-lane rules (Stage 0)

The cheap, high-precision first stage of the two-stage classifier. It catches the
*unambiguous, structurally-detectable* threats and returns a delete verdict with
ZERO LLM latency — essential on the real-time webhook path, where a brand @-tag
must die in milliseconds, not after a ~0.5s model round-trip.

Everything that does NOT match a rule here returns None and is handed to the LLM
(Stage 1) for the nuanced calls. We deliberately keep this layer narrow:

  * Only @-TAGS of brand/bank/regulator handles are treated as brand risk — a
    plain-text brand NAME ("convert my card to American Express style") is almost
    always a LEAD and must NOT be deleted here.
  * Legal-threat / defamation are NOT keyword-matched here (too nuanced in
    Hinglish — "is this illegal?" is a customer question; "this is illegal" is a
    threat). Those are the LLM's job.
  * Spam / slur rules use word boundaries and selling-context cues to avoid the
    Hinglish false positives that plague substring matching ("bana"=make,
    "credit"->"cred", "banglore"->"ban").

Pure stdlib so it is trivially unit-testable and import-light.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, List, Optional, Tuple

# ---------------------------------------------------------------------------
# Brand / bank / network / regulator handle roots.
# An @-mention whose normalized handle CONTAINS (long roots, >=5 chars) or
# STARTS WITH (short roots, <5 chars) one of these is a takedown vector.
# Short roots use startswith to avoid matching unrelated handles (e.g. "visa"
# must not flag "@krishnavishal").
# ---------------------------------------------------------------------------
BRAND_HANDLE_ROOTS: frozenset = frozenset(
    {
        # Card networks
        "americanexpress", "amex", "visa", "mastercard", "rupay", "diners",
        "discover", "unionpay",
        # Indian banks / issuers
        "hdfc", "icici", "axisbank", "sbicard", "sbi", "kotak", "yesbank",
        "idfc", "indusind", "aubank", "rblbank", "rbl", "citibank", "citi",
        "hsbc", "standardchartered", "bobcard", "bankofbaroda", "pnb", "canara",
        "federalbank", "dbs",
        # Global banks
        "chase", "capitalone", "barclays", "bankofamerica", "wellsfargo",
        # Regulators / authorities
        "rbi", "reservebank", "npci", "sebi",
        # Fintech / card products
        "paytm", "phonepe", "onecard", "slice", "cred", "jupiter", "niyo",
    }
)

_MENTION_RE = re.compile(r"@([a-zA-Z0-9._]{2,})")

# High-precision spam patterns. (name, compiled_regex)
_SPAM_PATTERNS: List[Tuple[str, "re.Pattern[str]"]] = [
    # Any external http(s) link that is NOT an instagram.com URL (self-reshares ok)
    ("ext_link", re.compile(r"https?://(?!(?:[a-z0-9.-]+\.)?instagram\.com)", re.I)),
    # Known link shorteners / chat deep-links
    ("shortener", re.compile(r"\b(?:bit\.ly|t\.me|wa\.me|tinyurl|cutt\.ly|rb\.gy)/", re.I)),
    # "50 rs = 750 followers"
    ("followers_sale", re.compile(r"\d+\s*(?:rs|₹|inr)\s*=\s*\d+\s*(?:followers?|likes?|subs?)", re.I)),
    # buy/sell/cheap/free followers|likes
    ("followers_trade", re.compile(r"\b(?:buy|sell|cheap|free|get)\s+\d*\s*(?:followers?|likes?|subscribers?)\b", re.I)),
    # loan solicitation (English, needs a solicitation cue to avoid FPs)
    ("loan_en", re.compile(r"\bloan\b.*\b(?:chahiye|lena|apply|contact|sampark|interest|emi|%)\b", re.I)),
    # loan solicitation (Hindi/Devanagari)
    ("loan_hi", re.compile(r"(?:लोन|फाइनेंस).*(?:चाहिए|चाहते|लेना|संपर्क|अप्लाई|कीजिए)")),
    # promo / growth spam
    ("promo", re.compile(
        r"\b(?:dm\s+for\s+promo(?:tion)?|paid\s+promotion|link\s+in\s+bio|"
        r"grow\s+your\s+(?:account|page|followers?)|increase\s+your?\s+followers?)\b",
        re.I,
    )),
    ("telegram", re.compile(r"\btelegram\b", re.I)),
]

# Slurs / explicit harassment. ASCII terms are word-boundaried (no Scunthorpe);
# Devanagari terms are matched directly. Kept deliberately small + exact.
_SLURS_ASCII: Tuple[str, ...] = (
    "madarchod", "madrchod", "madarjat", "behenchod", "bhenchod", "bhosdi",
    "bhosadi", "bsdk", "gaandu", "gandu", "chutiya", "chutiye", "chutia",
    "randi", "harami", "lavde", "lawde", "teri maa", "teri ma", "maa ko chod",
    "ma ko chod", "teri behan",
)
_SLURS_DEVANAGARI: Tuple[str, ...] = ("मादरचोद", "भोसडी", "रंडी", "चूतिया", "हरामी")

_SLUR_RES: List["re.Pattern[str]"] = [
    re.compile(rf"(?<![a-z]){re.escape(s)}(?![a-z])", re.I) for s in _SLURS_ASCII
] + [re.compile(s) for s in _SLURS_DEVANAGARI]


@dataclass(frozen=True)
class RuleVerdict:
    """A deterministic Stage-0 decision. category in brand_tag|spam|abuse."""

    category: str
    action: str  # "delete" | "hide"
    reason: str
    contains_brand_tag: bool = False
    brand_or_entity: Optional[str] = None


def _norm_handle(handle: str) -> str:
    return re.sub(r"[._]", "", handle.lower())


def _brand_for_handle(handle: str) -> Optional[str]:
    hd = _norm_handle(handle)
    for root in BRAND_HANDLE_ROOTS:
        if len(root) >= 5:
            if root in hd:
                return root
        elif hd == root or hd.startswith(root):
            return root
    return None


def find_brand_tag(
    text: str, extra_handles: Iterable[str] = ()
) -> Optional[Tuple[str, str]]:
    """
    Return (matched_handle, brand_root) for the first brand/authority @-tag in
    the text, else None. extra_handles is the editable denylist from settings.
    """
    extra = {_norm_handle(h.lstrip("@")) for h in extra_handles}
    for mention in _MENTION_RE.findall(text or ""):
        root = _brand_for_handle(mention)
        if root:
            return ("@" + mention.lower(), root)
        if _norm_handle(mention) in extra:
            return ("@" + mention.lower(), mention.lower())
    return None


def classify_by_rules(
    text: str,
    extra_brand_handles: Iterable[str] = (),
    abuse_action: str = "delete",
) -> Optional[RuleVerdict]:
    """
    Apply the deterministic fast-lane. Returns a RuleVerdict (always action
    "delete" for brand_tag/spam; abuse uses abuse_action) or None when no rule
    fires — in which case the caller should escalate to the LLM classifier.
    """
    if not text or not text.strip():
        return None

    # 1) Brand / authority @-tag -> the #1 takedown vector -> delete
    brand_tag = find_brand_tag(text, extra_brand_handles)
    if brand_tag is not None:
        handle, brand = brand_tag
        return RuleVerdict(
            category="brand_tag",
            action="delete",
            reason=f"Tags brand/authority handle {handle}",
            contains_brand_tag=True,
            brand_or_entity=brand,
        )

    # 2) High-precision spam -> delete
    for name, pattern in _SPAM_PATTERNS:
        if pattern.search(text):
            return RuleVerdict(category="spam", action="delete", reason=f"Spam pattern: {name}")

    # 3) Slur / harassment -> delete (aggressive) or hide
    for slur_re in _SLUR_RES:
        if slur_re.search(text):
            return RuleVerdict(category="abuse", action=abuse_action, reason="Slur / harassment term")

    return None

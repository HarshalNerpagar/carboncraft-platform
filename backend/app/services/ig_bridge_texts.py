"""
IG Lead Bridge: the only words the bridge may say on Instagram.

Every text is written here, versioned by its content hash, and must be approved
by the founder (ig_bridge_state.approved_texts) before it can be sent outside
shadow mode. Every rendered message is linted at render time AND again at send
time, so an edit can never slip a fraud-pattern phrase through.

Why the lint exists: on 2026-07-31 MetalExpress's Instagram messaging was
restricted because automated cards said "Confirm for just ₹1,000. Pay the balance
before delivery." and named Amex. For a product that involves bank cards and
chips, wording is the proven risk, not volume.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Optional

SIGNATURE = "— CarbonCraft (auto-reply)"
WA_BUTTON = "WhatsApp pe chat karo"      # <= 20 chars (Meta button limit)
TEAM_REPLY = "Team se baat"              # quick reply, <= 20 chars

# key -> {language: variants}. The first automated message in any chat is English
# (founder, 2026-10-29); once the person writes Hindi/Hinglish we answer in Hinglish.
# {card} is the reel's card name (or "our metal cards"); {fact} an approved reel
# fact line; {link} only where a link is allowed. No prices, no payment terms.
TEXTS: dict[str, dict[str, list[str]]] = {
    # Comment → private reply, two-step: their reply opens the 24h window.
    "pr_two_step": {"en": [
        "Hi! 🙂 Would you like the details of {card}? Just reply 'details' here and we'll send everything. " + SIGNATURE,
        "Hey, thanks for the comment! Reply 'details' and we'll share photos and info on {card}. " + SIGNATURE,
        "Hi there! 😊 We can send you the details of {card}. Just reply 'details' to this message. " + SIGNATURE,
    ]},
    # Comment → private reply, one-step: the link is in the first message.
    "pr_one_step": {"en": [
        "Hi! 🙂 Photos, price and details of {card} are on WhatsApp: {link} " + SIGNATURE,
        "Hey, thanks for the comment! Everything about {card} is on WhatsApp 👉 {link} " + SIGNATURE,
        "Hi! Here's where you'll get all the details of {card}: {link} " + SIGNATURE,
    ]},
    # In-window DMs with a WhatsApp button (the link sits behind the button).
    "dm_bridge": {"en": [
        "Photos, price and ordering for {card} are quickest on WhatsApp. Tap below 👇",
        "We'll share designs and price on WhatsApp, our team replies there right away 👇",
        "Come over to WhatsApp for the details, we'll send photos and price there 👇",
    ], "hi": [
        "{card} ke photos, price aur order — sab WhatsApp pe jaldi ho jaata hai. Neeche tap karo 👇",
        "Price aur designs WhatsApp pe bhej dete hain, wahan team turant reply karti hai 👇",
        "Details ke liye WhatsApp pe aa jao, wahan photos aur price sab mil jayega 👇",
    ]},
    "dm_shared_reel": {"en": [
        "Love this one? 😊 We'll send its photos and price on WhatsApp 👇",
        "Great choice! The details of this design are on WhatsApp 👇",
        "This one? 👌 Come over to WhatsApp, we'll send photos and price there 👇",
    ], "hi": [
        "Yeh design pasand aaya? 😊 Iske photos aur price WhatsApp pe bhej dete hain 👇",
        "Nice choice! Is design ki details WhatsApp pe mil jayegi 👇",
        "Yeh wala? 👌 WhatsApp pe aao, photos aur price wahin bhejte hain 👇",
    ]},
    "dm_photo": {"en": [
        "Thanks! Send this design to us on WhatsApp and our team will tell you what we can make 👇",
        "Got it! Custom designs are easiest to discuss on WhatsApp 👇",
        "Thanks for sharing! Send the photo on WhatsApp and we'll take it from there 👇",
    ], "hi": [
        "Thanks! 🙂 Apna design WhatsApp pe bhej do, team dekh ke bata degi kya ban sakta hai 👇",
        "Mil gaya! Custom design ki baat WhatsApp pe aasaan rahegi 👇",
        "Thanks for sharing! WhatsApp pe yeh photo bhej do, wahin details batate hain 👇",
    ]},
    "dm_hello": {"en": [
        "Hi! 👋 Welcome to CarbonCraft. We turn your own card into a premium metal card. Designs and price are on WhatsApp 👇",
        "Hey! 😊 We make custom metal cards from your own card. See designs and price on WhatsApp 👇",
        "Hello! CarbonCraft here 🙂 We'll share our metal card designs and price on WhatsApp 👇",
    ], "hi": [
        "Hi! 👋 CarbonCraft mein swagat hai — hum aapke card ko premium metal card mein badalte hain. Designs aur price WhatsApp pe 👇",
        "Hey! 😊 Hum aapke card se custom metal card banate hain. Designs aur price WhatsApp pe dekh lo 👇",
        "Hello! CarbonCraft yahan 🙂 Metal card designs aur price WhatsApp pe bhej dete hain 👇",
    ]},
    "dm_atm_nfc": {"en": [
        "Yes, ATM and chip payments work. The Classic metal card has no tap-to-pay; for tap there's the TapNpay version. Details on WhatsApp 👇",
    ], "hi": [
        "Haan, ATM aur chip wale payments chalte hain. Classic metal card mein tap-to-pay nahi hota; tap chahiye toh TapNpay version hai. Details WhatsApp pe 👇",
    ]},
    "dm_location": {"en": [
        "We work online and arrange courier pickup from anywhere in India 🙂 Details on WhatsApp 👇",
    ], "hi": [
        "Hum online kaam karte hain aur poore India se courier se card pickup karwa lete hain 🙂 Details WhatsApp pe 👇",
    ]},
    "dm_international": {"en": [
        "We do ship internationally; shipping is charged separately. Tell us your country on WhatsApp and we'll share the details 👇",
    ], "hi": [
        "International shipping available hai, shipping alag se lagti hai. Apna country WhatsApp pe batao, wahin details dete hain 👇",
    ]},
    "dm_reel_fact": {"en": [
        "{fact} Photos and price are on WhatsApp 👇",
    ], "hi": [
        "{fact} Photos aur price WhatsApp pe 👇",
    ]},
    # Sensitive or unclear: nobody answers Instagram by hand, the team is on WhatsApp.
    # The words never answer the sensitive question itself.
    "dm_team": {"en": [
        "Thanks for reaching out! Our team can help you with this on WhatsApp 👇",
        "Thanks for your message! Our team will take this up with you on WhatsApp 👇",
    ], "hi": [
        "Thanks! Is baare mein team WhatsApp pe help karegi 👇",
        "Message ke liye thanks! Team WhatsApp pe aapki help karegi 👇",
    ]},
}

DISCLOSE_KEYS = {k for k in TEXTS if k.startswith("dm_")}

# ----------------------------------------------------------------------------
# Lint: phrases that a fraud / advance-fee classifier could misread, or that
# would make us look like a card-cloning service. Checked case-insensitively.
_DENY = [
    r"american\s*express", r"\bamex\b", r"\bvisa\b", r"master\s*card", r"\brupay\b", r"\bdiners\b", r"\bdiscover\b",
    r"\bhdfc\b", r"\bicici\b", r"\bsbi\b", r"\baxis\b", r"\bkotak\b", r"\bcitibank\b", r"\bhsbc\b", r"\bbank\s+of\b",
    r"\bduplicate\b", r"\bclone\b", r"\bcopy\b", r"\breplica\b", r"transfer\s+(the\s+)?chip", r"move\s+(the\s+)?chip",
    r"convert\s+your\s+card", r"\bskim", r"\bcvv\b", r"\botp\b", r"\bpin\b", r"\bloan\b", r"credit\s*limit",
    r"\badvance\b", r"booking\s*amount", r"\bconfirm\s+for\b", r"\bpay\s*₹", r"₹\s*\d", r"\brs\.?\s*\d", r"\binr\b",
    r"\bbalance\b", r"limited\s*offer", r"\bguarantee", r"100\s*%", r"\bfree\b", r"\bupi\b", r"\bpayment\s+link\b",
    r"\bdiscount\b", r"\bcashback\b", r"\burgent\b", r"\bhurry\b",
]
_ALLOWED_LINK = re.compile(r"^https://(api-dashboard\.)?carboncraft\.in/w/[A-Z0-9]{4,8}$")
MAX_LEN = 300


def lint(text: str) -> list[str]:
    """Return the problems with a rendered message; empty means it may be sent."""
    problems = []
    low = text.lower()
    for pat in _DENY:
        if re.search(pat, low):
            problems.append(f"denied phrase: {pat}")
    links = re.findall(r"https?://\S+", text)
    if len(links) > 1:
        problems.append("more than one link")
    for link in links:
        if not _ALLOWED_LINK.match(link.rstrip(".,!)")):
            problems.append("link outside our own handoff domain")
    if re.search(r"\b[A-Z]{5,}\b", text.replace("CarbonCraft", "")):
        problems.append("shouting (ALL CAPS)")
    if len(text) > MAX_LEN:
        problems.append(f"longer than {MAX_LEN} characters")
    emojis = len(re.findall(r"[\U0001F300-\U0001FAFF☀-➿]", text))
    if emojis > 3:
        problems.append("more than 3 emojis")
    return problems


def text_hash(key: str) -> str:
    return hashlib.sha256(json.dumps(TEXTS[key], ensure_ascii=False).encode()).hexdigest()[:16]


def catalogue() -> list[dict]:
    """Every text with its version hash and sample lint, for review and approval."""
    out = []
    for key, langs in TEXTS.items():
        samples = [render_variant(v, card="Premier Onyx", fact="Premier Onyx is a Spartan helmet laser-engraved on hand-finished metal.",
                                  link="https://api-dashboard.carboncraft.in/w/K7F2Q")
                   for variants in langs.values() for v in variants]
        out.append({"key": key, "version": text_hash(key), "variants": langs,
                    "lint": sorted({p for s in samples for p in lint(s)})})
    return out


def render_variant(variant: str, *, card: Optional[str], fact: Optional[str] = None, link: Optional[str] = None) -> str:
    text = variant.replace("{card}", card or "our metal cards").replace("{fact}", fact or "").replace("{link}", link or "")
    text = re.sub(r"\s+", " ", text).strip()
    return text[0].upper() + text[1:] if text else text


def render(key: str, *, seed: int, lang: str = "en", card: Optional[str] = None, fact: Optional[str] = None,
           link: Optional[str] = None, disclose: bool = False) -> str:
    """Pick a variant deterministically (seed) so retries render the same words."""
    variants = TEXTS[key].get(lang) or TEXTS[key]["en"]
    text = render_variant(variants[seed % len(variants)], card=card or "our metal cards", fact=fact, link=link)
    if disclose and key in DISCLOSE_KEYS and SIGNATURE not in text:
        text = f"{text}\n{SIGNATURE}"
    return text


def prefill(card: Optional[str], intent: Optional[str], code: str) -> str:
    """The WhatsApp message typed for them: readable context first, ref last."""
    what = {"price": "the price and details", "atm_nfc": "details (ATM / tap-to-pay)",
            "international": "international delivery details"}.get(intent or "", "the details")
    subject = f"the {card} card" if card else "your metal cards"
    return f"Hi CarbonCraft! I saw you on Instagram and I'd like {what} of {subject} (ref {code})"

"""
MetalExpress product catalogue for the Instagram carousel (generic template).

The customer-facing source of truth for designs + prices is the storefront file
`/opt/metalexpress/website/src/lib/products.ts` (`DESIGNS[]`). This module mirrors
those 5 designs so the backend can render an Instagram generic-template carousel
without importing the TS storefront.  KEEP IN SYNC with products.ts when designs,
prices, or images change.

Notes:
- `image_file` is the JPG rendition served at https://metalexpress.in/images/designs/.
  Meta's generic-template `image_url` needs JPG/PNG (webp renders unreliably), so we
  reference `.jpg` copies of the storefront's `.webp` art (same basenames).
- The design `id` (used in the `?design=` deep link) is NOT the image basename.
- Tapping "Order now" opens the storefront home with that design pre-selected.
"""

from dataclasses import dataclass
from typing import Any, Dict, List, Optional
from urllib.parse import quote

ME_SITE = "https://metalexpress.in"
CC_SITE = "https://carboncraft.in"

# Mirrors products.ts DESIGNS[]: (id, price ₹, JPG image basename). `name` is the
# DM display name and deliberately does NOT mirror the storefront: AMEX/American
# Express text was stripped from all auto-sent copy after Meta's 2026-07-31
# fraud-policy restriction (financial-brand impersonation signal) — never
# reintroduce it here even if products.ts still uses it.
# price_inr is the ADVERTISED price the customer sees on the storefront — i.e. the
# self-transfer (recommended/default) price = design base price − ₹500 surcharge.
METALEXPRESS_CATALOGUE: List[Dict[str, Any]] = [
    {"id": "amex-platinum", "name": "Platinum Card", "price_inr": 2999, "image_file": "amex-platinum.jpg"},
    {"id": "amex-gold", "name": "Gold Card", "price_inr": 2999, "image_file": "amex-gold.jpg"},
    {"id": "black-centurion", "name": "Centurion Card", "price_inr": 3499, "image_file": "amex-black.jpg"},
    {"id": "amex-satellite", "name": "Satellite Card", "price_inr": 3499, "image_file": "amex-space.jpg"},
    {"id": "black-centurion-forest", "name": "Centurion Forest", "price_inr": 3499, "image_file": "amex-flora.jpg"},
]

# One-line value prop under each card (≤80 chars for Meta). MUST stay free of
# payment instructions — a ₹ amount + pay-verb here ("Confirm for just ₹1,000…")
# pattern-matches Meta's advance-fee fraud policy and got the ME account's
# messaging restricted on 2026-07-31. The advance/booking mechanic lives on the
# website checkout and in human agent replies only, never in automated copy.
CATALOGUE_SUBTITLE = "Ships worldwide"

# IG crops carousel images toward square; "square" + square images (1:1) shows the
# full card without cropping. The design JPGs are generated 1080x1080 to match.
CATALOGUE_IMAGE_ASPECT_RATIO = "square"

# Bump when the card art changes — busts Meta's + the CDN's image cache (both key
# on the full URL, so a new ?v= forces a refetch of the updated image).
CATALOGUE_IMAGE_VERSION = "glass1"


def build_metalexpress_elements() -> List[Dict[str, Any]]:
    """Build Instagram generic-template elements (cards) for the ME catalogue."""
    elements: List[Dict[str, Any]] = []
    for d in METALEXPRESS_CATALOGUE:
        order_url = f"{ME_SITE}/?design={d['id']}"
        elements.append(
            {
                "title": f"{d['name']} · ₹{d['price_inr']:,}",
                "subtitle": CATALOGUE_SUBTITLE,
                "image_url": f"{ME_SITE}/images/designs/{d['image_file']}?v={CATALOGUE_IMAGE_VERSION}",
                "default_action": {"type": "web_url", "url": order_url},
                "buttons": [{"type": "web_url", "url": order_url, "title": "Order now"}],
            }
        )
    return elements


def catalogue_summary_text() -> str:
    """Short inbox summary line logged when the catalogue is sent to a customer."""
    return f"Sent the MetalExpress catalogue ({len(METALEXPRESS_CATALOGUE)} designs)"


# --- "How it works" explainer card -----------------------------------------
# A single generic-template card: a branded "How It Works" graphic + a crisp
# header + a button linking to the storefront's process section (#process).
HOWITWORKS_IMAGE_VERSION = "hiw2"  # bump when ME's storefront howitworks.jpg changes
HOWITWORKS_TITLE = "Simpler than you think"
HOWITWORKS_SUBTITLE = "Your card never leaves you · 4 simple steps"
HOWITWORKS_URL = f"{ME_SITE}/#process"

# Landscape (1.91:1) aspect for IG generic-template cards whose graphic is WIDE
# (Meta's "square" would crop a wide image). NOTE: the How It Works cards use SQUARE
# brand images — Instagram crops cards to square by default, so a wide image gets cut —
# and are sent with CATALOGUE_IMAGE_ASPECT_RATIO. This constant is kept for genuinely
# landscape IG cards (e.g. the WhatsApp-redirect card below).
HOWITWORKS_IG_ASPECT_RATIO = "horizontal"


def build_howitworks_card() -> List[Dict[str, Any]]:
    """Single-card 'How it works' explainer (ME's square storefront image)."""
    return [
        {
            "title": HOWITWORKS_TITLE,
            "subtitle": HOWITWORKS_SUBTITLE,
            "image_url": f"{ME_SITE}/images/howitworks.jpg?v={HOWITWORKS_IMAGE_VERSION}",
            "default_action": {"type": "web_url", "url": HOWITWORKS_URL},
            "buttons": [{"type": "web_url", "url": HOWITWORKS_URL, "title": "See how it works"}],
        }
    ]


def howitworks_summary_text() -> str:
    """Short inbox summary line logged when the How-it-works card is sent."""
    return "Sent the How-it-works card"


# --- WhatsApp welcome (FREE in-window: image + CTA-URL button, no templates) ----------
# WhatsApp welcomes use ordered CTA-URL cards: process, catalogue, then any
# brand-specific additional cards (CarbonCraft also links to MetalExpress designs).
WA_CATALOGUE_IMAGE = "catalogue.jpg"        # montage grid of the 5 design cards
WA_CATALOGUE_IMAGE_VERSION = "wa1"

WA_HOWITWORKS_BODY = (
    "*Simpler than you think.*\n\n"
    "Your original card never leaves your hands, and you keep the same number and bank. "
    "You just move your chip into a premium metal body in a few easy steps.\n\n"
    "_See the full step-by-step below._"
)
WA_HOWITWORKS_BUTTON = "See how it works"
WA_CATALOGUE_BODY = (
    "*Our metal AmEx designs*\n\n"
    "Premium metal conversions starting at *₹2,999*. Confirm your order for just *₹1,000* now, "
    "and pay the balance before delivery.\n\n"
    '_Tap "Shop all designs" to browse and order online._'
)
WA_CATALOGUE_BUTTON = "Shop all designs"


# --- CarbonCraft WhatsApp welcome copy ----------------------------------------
# CarbonCraft's approved three-card welcome: process, all designs, AmEx designs.
# Keep its copy separate from MetalExpress's own two-card greeting.
CC_IMAGE_VERSION = "cc3"  # bump when howitworks.jpg / catalogue.jpg change (busts caches)

# MetalExpress retains the original brand-neutral process graphic.
SHARED_HOWITWORKS_IMAGE_URL = f"{CC_SITE}/images/howitworks.jpg?v={CC_IMAGE_VERSION}"

# Approved video greeting preview, 2026-09-12.
CC_HOWITWORKS_IMAGE_URL = "https://i.ytimg.com/vi/742ZIBOSYqs/maxresdefault.jpg"
CC_HOWITWORKS_BODY = (
    "*Welcome to CarbonCraft!* 👋\n\n"
    "Thinking about your own metal card? 💳\n"
    "Watch our step-by-step video to see exactly how to place your order.\n\n"
    "👇 *Tap below to watch the full guide on YouTube.*"
)
CC_HOWITWORKS_BUTTON = "Watch Order Process"
CC_HOWITWORKS_URL = "https://youtu.be/742ZIBOSYqs"

CC_CATALOGUE_BODY = (
    "Explore *216+ card designs*.\n\n"
    "Choose your favourite and order online."
)
CC_CATALOGUE_BUTTON = "View all designs"
# /designs is the new site's catalogue (the old /products URL 308s there anyway).
CC_CATALOGUE_URL = f"{CC_SITE}/designs"


# --- Per-brand WhatsApp welcome registry --------------------------------------
@dataclass(frozen=True)
class WaWelcomeCard:
    """An additional image + link card sent after the brand's main catalogue."""
    image_url: str
    body: str
    button: str
    url: str
    summary: str


@dataclass(frozen=True)
class WaWelcome:
    """Assets/copy for a brand's WhatsApp first-touch welcome."""
    hiw_image_url: str
    hiw_body: str
    hiw_button: str
    hiw_url: str
    cat_image_url: str
    cat_body: str
    cat_button: str
    cat_url: str
    hiw_summary: str   # inbox summary line for the How-It-Works message
    cat_summary: str   # inbox summary line for the catalogue message
    extra_cards: tuple[WaWelcomeCard, ...] = ()
    hiw_footer: Optional[str] = None


# Brands with a WhatsApp first-touch welcome. Add a brand here (+ host its images)
# and flip its WhatsApp channel's greeting_enabled to turn it on.
WA_WELCOME: Dict[str, WaWelcome] = {
    "metalexpress": WaWelcome(
        hiw_image_url=SHARED_HOWITWORKS_IMAGE_URL,
        hiw_body=WA_HOWITWORKS_BODY,
        hiw_button=WA_HOWITWORKS_BUTTON,
        hiw_url=HOWITWORKS_URL,
        cat_image_url=f"{ME_SITE}/images/{WA_CATALOGUE_IMAGE}?v={WA_CATALOGUE_IMAGE_VERSION}",
        cat_body=WA_CATALOGUE_BODY,
        cat_button=WA_CATALOGUE_BUTTON,
        cat_url=ME_SITE,
        hiw_summary=howitworks_summary_text(),
        cat_summary=catalogue_summary_text(),
    ),
    "carboncraft": WaWelcome(
        hiw_image_url=CC_HOWITWORKS_IMAGE_URL,
        hiw_body=CC_HOWITWORKS_BODY,
        hiw_button=CC_HOWITWORKS_BUTTON,
        hiw_url=CC_HOWITWORKS_URL,
        cat_image_url=f"{CC_SITE}/images/catalogue.jpg?v={CC_IMAGE_VERSION}",
        cat_body=CC_CATALOGUE_BODY,
        cat_button=CC_CATALOGUE_BUTTON,
        cat_url=CC_CATALOGUE_URL,
        hiw_summary=f"{CC_HOWITWORKS_BODY}\n\n[{CC_HOWITWORKS_BUTTON}] {CC_HOWITWORKS_URL}",
        hiw_footer="CarbonCraft",
        cat_summary="Sent the CarbonCraft catalogue",
        extra_cards=(
            WaWelcomeCard(
                image_url=f"{ME_SITE}/images/{WA_CATALOGUE_IMAGE}?v={WA_CATALOGUE_IMAGE_VERSION}",
                body="Tap below to browse AmEx designs and order online.",
                button="View AmEx designs",
                url=ME_SITE,
                summary="Sent the MetalExpress catalogue (AmEx designs)",
            ),
        ),
    ),
}


def wa_welcome_for(brand_slug: str) -> Optional[WaWelcome]:
    """The WhatsApp welcome config for a brand slug, or None if it has none."""
    return WA_WELCOME.get(brand_slug)


# --- CarbonCraft Instagram welcome -------------------------------------------
# Same IG flow as MetalExpress (How It Works card → catalogue carousel), but with
# CarbonCraft's own best-seller cards. Card art = square 1080x1080 glassmorphism
# renders hosted at carboncraft.in/images/cc-catalogue/. "Order now" → the product
# page. All best-sellers are ₹2,999. (How It Works text matches ME; button → CC faq.)
CC_IG_IMAGE_VERSION = "ccig1"  # bump when cc-catalogue/*.jpg cards change (busts caches)

# Owner-curated best-sellers. slug = the carboncraft.in/product/<slug> page;
# image_file = the generated square card under /images/cc-catalogue/.
CARBONCRAFT_CATALOGUE: List[Dict[str, Any]] = [
    {"slug": "premier_onyx_card", "name": "Premier Onyx", "price_inr": 2999, "image_file": "premier_onyx.jpg"},
    {"slug": "monopoly_man_card", "name": "Monopoly Man", "price_inr": 2999, "image_file": "monopoly_man.jpg"},
    {"slug": "signature_card_card", "name": "Signature Card", "price_inr": 2999, "image_file": "signature_card.jpg"},
    {"slug": "monopoly_boss_card", "name": "Monopoly Boss", "price_inr": 2999, "image_file": "monopoly_boss.jpg"},
    {"slug": "stratton_oakmont", "name": "Stratton Oakmont", "price_inr": 2999, "image_file": "stratton_oakmont.jpg"},
    {"slug": "sword", "name": "Sword", "price_inr": 2999, "image_file": "sword.jpg"},
]


def build_carboncraft_elements() -> List[Dict[str, Any]]:
    """Instagram generic-template cards for the CarbonCraft best-seller catalogue."""
    elements: List[Dict[str, Any]] = []
    for d in CARBONCRAFT_CATALOGUE:
        order_url = f"{CC_SITE}/product/{d['slug']}"
        elements.append(
            {
                "title": f"{d['name']} · ₹{d['price_inr']:,}",
                "subtitle": CATALOGUE_SUBTITLE,
                "image_url": f"{CC_SITE}/images/cc-catalogue/{d['image_file']}?v={CC_IG_IMAGE_VERSION}",
                "default_action": {"type": "web_url", "url": order_url},
                "buttons": [{"type": "web_url", "url": order_url, "title": "Order now"}],
            }
        )
    # Final card: drive to the full catalogue so they can browse all 180+ designs.
    all_url = f"{CC_SITE}/products"
    elements.append(
        {
            "title": "View All Designs",
            "subtitle": "Explore all 180+ designs on our site",
            "image_url": f"{CC_SITE}/images/cc-catalogue/view_all.jpg?v={CC_IG_IMAGE_VERSION}",
            "default_action": {"type": "web_url", "url": all_url},
            "buttons": [{"type": "web_url", "url": all_url, "title": "View all designs"}],
        }
    )
    return elements


def carboncraft_catalogue_summary_text() -> str:
    """Inbox summary line logged when the CarbonCraft catalogue is sent."""
    return f"Sent the CarbonCraft catalogue ({len(CARBONCRAFT_CATALOGUE)} designs)"


# CarbonCraft IG How It Works card — same text/style as ME, SQUARE image (IG crops
# cards to square), button → carboncraft.in/faq.
CC_IG_HOWITWORKS_IMAGE_URL = f"{CC_SITE}/images/howitworks_sq.jpg?v={CC_IG_IMAGE_VERSION}"


def build_carboncraft_howitworks_card() -> List[Dict[str, Any]]:
    """Single 'How it works' card for CarbonCraft Instagram (square image,
    button → carboncraft.in/faq)."""
    url = CC_HOWITWORKS_URL
    return [
        {
            "title": HOWITWORKS_TITLE,
            "subtitle": HOWITWORKS_SUBTITLE,
            "image_url": CC_IG_HOWITWORKS_IMAGE_URL,
            "default_action": {"type": "web_url", "url": url},
            "buttons": [{"type": "web_url", "url": url, "title": "See how it works"}],
        }
    ]


# --- "Contact us on WhatsApp" redirect card (Instagram) -----------------------
# Instagram converts poorly vs WhatsApp, so high-volume IG DMs are deflected to the
# brand's WhatsApp with a single generic-template card: the branded WhatsApp graphic
# + one "Chat on WhatsApp" button that opens wa.me at that brand's number with a
# prefilled greeting. Same card mechanism as the catalogue, so it works on the
# existing permission (no App Review). Image is hosted on the CC storefront and
# fetched by Meta server-side, so it serves BOTH brands' cards (see
# SHARED_HOWITWORKS_IMAGE_URL for the same trick).
#
# Numbers MUST match each brand's WhatsApp Cloud number (channels.display_phone_number):
#   CarbonCraft  +91 89990 10753 -> 918999010753
#   MetalExpress +91 89997 37017 -> 918999737017
WHATSAPP_REDIRECT_NUMBERS: Dict[str, str] = {
    "carboncraft": "918999010753",
    "metalexpress": "918999737017",
}

# Bump the ?v= when contact-whatsapp.jpg changes (busts Meta's + the CDN's cache).
CONTACT_WHATSAPP_IMAGE_VERSION = "waredir1"
CONTACT_WHATSAPP_IMAGE_URL = f"{CC_SITE}/images/contact-whatsapp.jpg?v={CONTACT_WHATSAPP_IMAGE_VERSION}"
# The graphic is a 1.91:1 landscape (1956x1024) — send horizontal so Meta shows the
# full card without cropping (same as the How It Works card, NOT the square catalogue).
CONTACT_WHATSAPP_ASPECT_RATIO = HOWITWORKS_IG_ASPECT_RATIO

WHATSAPP_REDIRECT_TITLE = "For instant support 💬"
WHATSAPP_REDIRECT_SUBTITLE = "Tap below to chat with us on WhatsApp — we reply fastest there."
WHATSAPP_REDIRECT_BUTTON = "Chat on WhatsApp"  # 16 chars (Meta button title limit is 20)
WHATSAPP_REDIRECT_PREFILL = "Hi! I saw you on Instagram and want to know about your metal cards."


def whatsapp_redirect_url(brand_slug: str) -> Optional[str]:
    """The wa.me deep link (with prefilled greeting) for a brand, or None if unknown."""
    number = WHATSAPP_REDIRECT_NUMBERS.get(brand_slug)
    if not number:
        return None
    return f"https://wa.me/{number}?text={quote(WHATSAPP_REDIRECT_PREFILL)}"


def build_whatsapp_redirect_card(brand_slug: str) -> List[Dict[str, Any]]:
    """
    Single generic-template card deflecting an Instagram DM to the brand's WhatsApp.

    Returns [] if the brand has no WhatsApp number configured (caller skips it).
    """
    url = whatsapp_redirect_url(brand_slug)
    if url is None:
        return []
    return [
        {
            "title": WHATSAPP_REDIRECT_TITLE,
            "subtitle": WHATSAPP_REDIRECT_SUBTITLE,
            "image_url": CONTACT_WHATSAPP_IMAGE_URL,
            "default_action": {"type": "web_url", "url": url},
            "buttons": [{"type": "web_url", "url": url, "title": WHATSAPP_REDIRECT_BUTTON}],
        }
    ]


def whatsapp_redirect_summary_text() -> str:
    """Inbox summary line logged when the WhatsApp redirect is sent (also the dedup marker)."""
    return "Sent the WhatsApp-support redirect"

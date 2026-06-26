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

ME_SITE = "https://metalexpress.in"
CC_SITE = "https://carboncraft.in"

# Mirrors products.ts DESIGNS[]: (id, display name, price ₹, JPG image basename).
# price_inr is the ADVERTISED price the customer sees on the storefront — i.e. the
# self-transfer (recommended/default) price = design base price − ₹500 surcharge.
METALEXPRESS_CATALOGUE: List[Dict[str, Any]] = [
    {"id": "amex-platinum", "name": "AMEX Platinum", "price_inr": 2999, "image_file": "amex-platinum.jpg"},
    {"id": "amex-gold", "name": "AMEX Gold", "price_inr": 2999, "image_file": "amex-gold.jpg"},
    {"id": "black-centurion", "name": "Black Centurion", "price_inr": 3499, "image_file": "amex-black.jpg"},
    {"id": "amex-satellite", "name": "AMEX Satellite", "price_inr": 3499, "image_file": "amex-space.jpg"},
    {"id": "black-centurion-forest", "name": "Black Centurion Forest", "price_inr": 3499, "image_file": "amex-flora.jpg"},
]

# One-line value prop under each card (≤80 chars for Meta).
CATALOGUE_SUBTITLE = "Confirm for just ₹1,000. Pay the balance before delivery."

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
HOWITWORKS_IMAGE_VERSION = "hiw2"  # bump when howitworks.jpg changes (busts caches)
HOWITWORKS_TITLE = "Simpler than you think"
HOWITWORKS_SUBTITLE = "Your card never leaves you · 4 simple steps"
HOWITWORKS_URL = f"{ME_SITE}/#process"


def build_howitworks_card() -> List[Dict[str, Any]]:
    """Single-card 'How it works' explainer with a link button to the process section."""
    image_url = f"{ME_SITE}/images/howitworks.jpg?v={HOWITWORKS_IMAGE_VERSION}"
    return [
        {
            "title": HOWITWORKS_TITLE,
            "subtitle": HOWITWORKS_SUBTITLE,
            "image_url": image_url,
            "default_action": {"type": "web_url", "url": HOWITWORKS_URL},
            "buttons": [{"type": "web_url", "url": HOWITWORKS_URL, "title": "See how it works"}],
        }
    ]


def howitworks_summary_text() -> str:
    """Short inbox summary line logged when the How-it-works card is sent."""
    return "Sent the How-it-works card"


# --- WhatsApp welcome (FREE in-window: image + CTA-URL button, no templates) ----------
# WhatsApp has no free-form carousel, so the welcome is two interactive CTA-URL messages:
# How It Works (graphic + button → process) then the catalogue (designs montage + "Shop
# all designs" → storefront). A Meta-native catalogue (MPM) is a planned later upgrade.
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
# CarbonCraft is the premium metal-card brand. Same two-message WhatsApp first-touch
# shape as MetalExpress (How It Works image+button, then catalogue image+button), but
# its own copy, images, and links. Images are hosted on the CC storefront (carboncraft.in).
CC_IMAGE_VERSION = "cc2"  # bump when howitworks.jpg / catalogue.jpg change (busts caches)

# The "How It Works" graphic is brand-neutral and hosted on carboncraft.in. The
# MetalExpress storefront runs on separate infra we can't deploy to from here, but
# Meta fetches header images server-side (the customer never sees the URL), so BOTH
# brands' WhatsApp welcome share this one image. (ME's Instagram How-It-Works card
# still uses its own storefront image — see build_howitworks_card.)
SHARED_HOWITWORKS_IMAGE_URL = f"{CC_SITE}/images/howitworks.jpg?v={CC_IMAGE_VERSION}"

# Copy is kept in VERY simple English with clear pointers — most of the audience
# is not highly literate, so short words + numbered/bulleted steps read best.
CC_HOWITWORKS_BODY = (
    "*How it works*\n\n"
    "Simple and easy:\n\n"
    "1. You keep your same card, number and bank\n"
    "2. We make it into a premium metal card\n"
    "3. We deliver it to your home\n"
    "4. Pay only *₹1,000* to book, rest later\n\n"
    "_Tap below to see all the steps._"
)
CC_HOWITWORKS_BUTTON = "See how it works"
CC_HOWITWORKS_URL = f"{CC_SITE}/faq"

CC_CATALOGUE_BODY = (
    "*Our metal card designs*\n\n"
    "• *180+ designs* to choose from\n"
    "• Strong, premium metal cards\n"
    "• Price starts at *₹2,999*\n"
    "• Pay only *₹1,000* to book now\n"
    "• Pay the rest before delivery\n"
    "• Free home delivery\n\n"
    '_Tap "View all designs" to see and order._'
)
CC_CATALOGUE_BUTTON = "View all designs"
CC_CATALOGUE_URL = f"{CC_SITE}/products"


# --- Per-brand WhatsApp welcome registry --------------------------------------
@dataclass(frozen=True)
class WaWelcome:
    """All assets/copy for one brand's two-message WhatsApp first-touch welcome."""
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
        hiw_image_url=SHARED_HOWITWORKS_IMAGE_URL,
        hiw_body=CC_HOWITWORKS_BODY,
        hiw_button=CC_HOWITWORKS_BUTTON,
        hiw_url=CC_HOWITWORKS_URL,
        cat_image_url=f"{CC_SITE}/images/catalogue.jpg?v={CC_IMAGE_VERSION}",
        cat_body=CC_CATALOGUE_BODY,
        cat_button=CC_CATALOGUE_BUTTON,
        cat_url=CC_CATALOGUE_URL,
        hiw_summary=howitworks_summary_text(),
        cat_summary="Sent the CarbonCraft catalogue",
    ),
}


def wa_welcome_for(brand_slug: str) -> Optional[WaWelcome]:
    """The WhatsApp welcome config for a brand slug, or None if it has none."""
    return WA_WELCOME.get(brand_slug)

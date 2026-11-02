"""The founder's order-guide video (742ZIBOSYqs) and its chapters.

Pure data, shared by the tracked-link signer and Mira's approved resources, so a
chapter's id, start second and title are written exactly once.
"""
VIDEO_ID = "742ZIBOSYqs"
VIDEO_URL = f"https://youtu.be/{VIDEO_ID}"
THUMBNAIL_URL = f"https://i.ytimg.com/vi/{VIDEO_ID}/maxresdefault.jpg"
DURATION_SECONDS = 11 * 60 + 25

# resource id -> (start second, title). The id doubles as the tracked-link kind.
CHAPTERS = {
    "guide_order_design": (28, "How to order and choose a design"),
    "guide_custom_design": (60, "Create your own custom design"),
    "guide_booking_advance": (110, "Booking and advance payment"),
    "guide_full_service": (172, "Full service: we handle the transfer"),
    "guide_self_transfer": (225, "Self-transfer: keep your original card"),
    "guide_chip_vs_swipe": (276, "Chip insert vs magnetic swipe"),
    "guide_classic_vs_tapnpay": (297, "Classic vs TapNpay metal cards"),
    "guide_pricing_cod": (363, "Pricing, balance payment and COD"),
    "guide_about_us": (440, "About CarbonCraft and our production room"),
    "guide_design_approval": (582, "Approving your design before production"),
    "guide_nashik_office": (596, "Visiting our Nashik office"),
    "guide_card_works": (621, "Card working demonstration"),
    "guide_quality_checks": (651, "Quality checks before dispatch"),
}


def stamp(seconds):
    """Minutes and seconds the way YouTube shows them, for example 5:03."""
    return f"{seconds // 60}:{seconds % 60:02d}"


def chapter_url(key):
    return f"{VIDEO_URL}?t={CHAPTERS[key][0]}"

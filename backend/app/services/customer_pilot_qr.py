"""Deterministic branded QR artwork for trials and order-bound checkout.

Direct UPI embeds a suggested amount, not an enforced amount or receipt proof.
Provider fixed-amount QRs require a separately activated provider integration.
The QR matrix and its quiet zone are never covered by logos or decoration.
"""
from io import BytesIO
from pathlib import Path
import re
from urllib.parse import urlencode

from PIL import Image, ImageDraw, ImageFont
import qrcode


def direct_upi_uri(*, upi_id: str, recipient: str, amount_paise: int, reference: str) -> str:
    if not re.fullmatch(r"[a-zA-Z0-9._-]{2,64}@[a-zA-Z0-9.-]{2,32}", upi_id):
        raise ValueError("Invalid receiving UPI address")
    if not isinstance(recipient, str) or not 2 <= len(recipient) <= 100 or any(ord(c) < 32 for c in recipient):
        raise ValueError("Invalid receiving name")
    if type(amount_paise) is not int or not 0 < amount_paise <= 10_000_000:
        raise ValueError("Amount must be positive integer paise")
    if not re.fullmatch(r"[A-Za-z0-9-]{4,32}", reference):
        raise ValueError("Invalid reference")
    return "upi://pay?" + urlencode({"pa": upi_id, "pn": recipient,
        "am": f"{amount_paise // 100}.{amount_paise % 100:02d}", "cu": "INR",
        "tn": f"CarbonCraft {reference}", "tr": reference})


def fixed_qr_request(*, amount_paise: int, reference: str, expires_at: int) -> dict:
    """Prepare a provider payload without network access or automatic retries."""
    if type(amount_paise) is not int or amount_paise <= 0:
        raise ValueError("Invalid amount")
    if not re.fullmatch(r"[A-Za-z0-9-]{4,32}", reference):
        raise ValueError("Invalid reference")
    if type(expires_at) is not int or expires_at <= 0:
        raise ValueError("Invalid expiry")
    return {"type": "upi_qr", "name": "CarbonCraft payment", "usage": "single_use",
        "fixed_amount": True, "payment_amount": amount_paise, "close_by": expires_at,
        "description": f"CarbonCraft {reference}",
        "notes": {"kind": "carboncraft_founder_qr_probe", "test_id": reference,
                  "purpose": "payment_test_no_order"}}


def validate_fixed_qr(response: dict, request: dict) -> None:
    """A provider failure or unexpected QR must never become a payable image."""
    if (not isinstance(response.get("id"), str) or not response["id"].startswith("qr_")
        or response.get("status") != "active" or response.get("fixed_amount") is not True
        or response.get("usage") != "single_use" or response.get("type") != "upi_qr"
        or type(response.get("payment_amount")) is not int
        or response.get("payment_amount") != request["payment_amount"]
        or response.get("notes", {}).get("test_id") != request["notes"]["test_id"]
        or response.get("close_by") != request["close_by"]):
        raise ValueError("Provider QR does not match the prepared test")


def render_direct_upi_test(*, upi_id: str, recipient: str, amount_paise: int,
                           reference: str, logo_path: Path, font_dir: Path,
                           theme: str = "gold", order_number: str | None = None,
                           payment_label: str = "ADVANCE") -> bytes:
    """Render a legible PNG with an exact UPI QR. Explicitly a test, not an order."""
    uri = direct_upi_uri(upi_id=upi_id, recipient=recipient,
                         amount_paise=amount_paise, reference=reference)
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=4)
    qr.add_data(uri)
    qr.make(fit=True)
    # Integer module scaling avoids blurred or uneven QR modules.
    qr.box_size = 660 // (qr.modules_count + 8)
    qr_image = qr.make_image(fill_color="black", back_color="white").convert("RGB")
    palettes = {
        "gold": dict(background="#171C1C", ink="#202726", accent="#CCAE71",
                     muted="#69716D", lines="#293231", rule="#5C5340",
                     tint="#F4F2EC", divider="#DEDCCF", footer="#B6BDB6"),
        "blue": dict(background="#102D51", ink="#153152", accent="#3E7CCA",
                     muted="#62768B", lines="#1C4068", rule="#3C638F",
                     tint="#EDF4FD", divider="#D2DFEF", footer="#B8CCE3"),
    }
    if theme not in palettes:
        raise ValueError("Unknown payment artwork theme")
    colors = palettes[theme]
    frame = Image.new("RGB", (1080, 1512), colors["background"])
    d = ImageDraw.Draw(frame)
    dark, accent, muted = colors["ink"], colors["accent"], colors["muted"]

    def font(size, bold=False):
        return ImageFont.truetype(str(font_dir / ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf")), size)

    def centered(text, y, size, color=dark, bold=False, max_width=900):
        f = font(size, bold)
        while d.textlength(text, font=f) > max_width and size > 14:
            size -= 1
            f = font(size, bold)
        d.text(((1080-d.textlength(text, font=f))/2, y), text, font=f, fill=color)

    # Restrained metal-inspired linework belongs outside the scannable area.
    for offset in range(0, 420, 48):
        d.line((790+offset, 0, 1080, 290-offset), fill=colors["lines"], width=1)
    with Image.open(logo_path) as logo:
        logo = logo.convert("RGB").resize((98, 98), Image.Resampling.LANCZOS)
        frame.paste(logo, (72, 56))
    d.text((196, 56), "CarbonCraft", font=font(48, True), fill="#FAFAF6")
    d.text((199, 121), "CUSTOM METAL CARDS", font=font(18), fill="#C4D9F1" if theme == "blue" else accent)
    d.line((72, 193, 1008, 193), fill=colors["rule"], width=1)

    # A single white payment sheet keeps the mobile reading order clear.
    d.rounded_rectangle((56, 235, 1024, 1357), radius=36, fill="#FCFDFB")
    d.rounded_rectangle((56, 235, 1024, 440), radius=36, fill=colors["tint"])
    d.rectangle((56, 398, 1024, 440), fill=colors["tint"])
    d.text((104, 280), "Pay with UPI", font=font(38, True), fill=dark)
    d.text((106, 345), "Scan. Check the name. Pay.", font=font(24), fill=muted)
    amount = f"₹{amount_paise // 100:,}" + (f".{amount_paise % 100:02d}" if amount_paise % 100 else "")
    amount_size = 76
    while d.textlength(amount, font=font(amount_size, True)) > 270 and amount_size > 24:
        amount_size -= 1
    d.text((972-d.textlength(amount, font=font(amount_size, True)), 271), amount,
           font=font(amount_size, True), fill=dark)
    label = payment_label if order_number else "TEST PAYMENT"
    d.text((970-d.textlength(label, font=font(16, True)), 365), label,
           font=font(16, True), fill=muted)
    d.line((104, 427, 976, 427), fill=colors["divider"], width=1)

    # Name is adjacent to the QR so it can be compared with the UPI app.
    centered("PAYING TO", 478, 17, muted, True)
    centered(recipient, 512, 30, bold=True, max_width=850)
    qr_x, qr_y = (1080-qr_image.width)//2, 570
    frame.paste(qr_image, (qr_x, qr_y))
    # Corner marks remain outside the QR's existing four-module quiet zone.
    x0, x1, y0, y1 = qr_x-12, qr_x+qr_image.width+12, qr_y-12, qr_y+qr_image.height+12
    for x, y, dx, dy in [(x0,y0,1,1),(x1,y0,-1,1),(x0,y1,1,-1),(x1,y1,-1,-1)]:
        d.line((x+dx*25,y,x,y,x,y+dy*25),fill=accent,width=3)
    centered("Open your UPI app to scan", 1242, 26, bold=True)
    centered("On the same phone? Choose this image from your gallery.", 1290, 21, muted)
    centered("carboncraft.in", 1400, 26, "#F5F3EA", True)
    centered("Questions? WhatsApp +91 89990 10753", 1445, 20, colors["footer"])
    centered(order_number or "Test only · No card order", 1480, 16, colors["footer"])
    out = BytesIO()
    frame.save(out, format="PNG", optimize=True)
    return out.getvalue()

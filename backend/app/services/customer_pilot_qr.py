"""Deterministic branded QR artwork for the founder trial; not a checkout route.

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
                           reference: str, logo_path: Path, font_dir: Path) -> bytes:
    """Render a legible PNG with an exact UPI QR. Explicitly a test, not an order."""
    uri = direct_upi_uri(upi_id=upi_id, recipient=recipient,
                         amount_paise=amount_paise, reference=reference)
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=4)
    qr.add_data(uri)
    qr.make(fit=True)
    # Integer module scaling avoids blurred or uneven QR modules.
    qr.box_size = 660 // (qr.modules_count + 8)
    qr_image = qr.make_image(fill_color="black", back_color="white").convert("RGB")
    frame = Image.new("RGB", (1080, 1480), "#F7F5F0")
    d = ImageDraw.Draw(frame)
    dark, gold, muted = "#171A1B", "#BD964A", "#626662"

    def font(size, bold=False):
        return ImageFont.truetype(str(font_dir / ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf")), size)

    def centered(text, y, size, color=dark, bold=False, max_width=900):
        f = font(size, bold)
        while d.textlength(text, font=f) > max_width and size > 14:
            size -= 1
            f = font(size, bold)
        d.text(((1080-d.textlength(text, font=f))/2, y), text, font=f, fill=color)

    d.rectangle((0, 0, 1080, 196), fill=dark)
    d.rectangle((0, 194, 1080, 198), fill=gold)
    with Image.open(logo_path) as logo:
        logo = logo.convert("RGB").resize((112, 112), Image.Resampling.LANCZOS)
        frame.paste(logo, (76, 40))
    d.text((218, 55), "CarbonCraft", font=font(48, True), fill="#FFFFFF")
    d.text((222, 119), "CUSTOM METAL CARDS", font=font(20), fill="#D7C498")
    centered("PAY WITH UPI", 242, 26, muted, True)
    amount = f"₹{amount_paise // 100:,}" + (f".{amount_paise % 100:02d}" if amount_paise % 100 else "")
    centered(amount, 281, 96, bold=True)
    centered("Payment experience test", 405, 25, muted)

    d.rounded_rectangle((156, 471, 924, 1230), radius=30, fill="white", outline="#E5DFD2", width=2)
    frame.paste(qr_image, ((1080-qr_image.width)//2, 507))
    centered("Scan with your UPI app", 1177, 25)
    centered("PAYING TO", 1260, 19, muted, True)
    centered(recipient, 1292, 30, bold=True)
    centered(reference + "  ·  Test only, no card order", 1352, 19, muted)
    centered("carboncraft.in", 1413, 21, muted)
    out = BytesIO()
    frame.save(out, format="PNG", optimize=True)
    return out.getvalue()

"""
Create the 'payment_check_v1' UTILITY template (IMAGE header, three quick replies).

The approver gets the customer's payment screenshot with Received / Not received /
Check later buttons. Outside the 24-hour window only an approved template is delivered.
The review sample is a synthetic image; no real receipt or customer data is uploaded.

Idempotent: if the template exists, prints its status and exits.

  docker exec carboncraft_backend python scripts/create_payment_check_template.py
"""
import asyncio
import io

from PIL import Image, ImageDraw

from app.core.config import settings
from app.services.shiprocket_pickup_template_registration import Graph, RegistrationError, checked, inspect

NAME = "payment_check_v1"
LANGUAGE = "en"
WABA = settings.whatsapp_business_account_id or "869377562929829"
BODY = ("Payment confirmation needed for order {{1}}.\n\nAmount: {{2}}\nCustomer: {{3}}\n"
        "Screenshot received: {{4}}\n\nPlease check the bank account, not only the attached screenshot. "
        "Tap Received only if this exact amount has arrived.")
EXAMPLES = ["CC-2610-0000", "₹1,000", "Sample Customer", "31 Oct, 3:41 PM"]
BUTTONS = ["Received", "Not received", "Check later"]


def sample_jpeg():
    image = Image.new("RGB", (640, 480), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((20, 20, 619, 459), outline="black", width=3)
    draw.text((60, 220), "Sample payment receipt", fill="black")
    out = io.BytesIO()
    image.save(out, "JPEG", quality=85)
    return out.getvalue()


def payload(handle):
    return {"name": NAME, "language": LANGUAGE, "category": "UTILITY", "components": [
        {"type": "HEADER", "format": "IMAGE", "example": {"header_handle": [handle]}},
        {"type": "BODY", "text": BODY, "example": {"body_text": [EXAMPLES]}},
        {"type": "BUTTONS", "buttons": [{"type": "QUICK_REPLY", "text": text} for text in BUTTONS]}]}


def main():
    graph = Graph(settings.whatsapp_token)
    found = checked(graph.call("GET", f"{WABA}/message_templates", params={
        "name": NAME, "fields": "name,status,category,language", "limit": 100}))
    rows = [t for t in found.get("data", []) if t.get("name") == NAME and t.get("language") == LANGUAGE]
    if rows:
        print("EXISTS", NAME, rows[0].get("status"), rows[0].get("category"))
        return
    app_id = inspect(graph)["app_id"]
    jpeg = sample_jpeg()
    session_id = checked(graph.call("POST", f"{app_id}/uploads", params={
        "file_name": "payment-check-sample.jpg", "file_length": len(jpeg), "file_type": "image/jpeg"})).get("id")
    handle = checked(graph.call("POST", session_id, content=jpeg, headers={
        "Authorization": "OAuth " + graph.token, "file_offset": "0", "Content-Type": "image/jpeg"})).get("h")
    if not handle:
        print("FAILED no sample handle returned")
        return
    status, value = graph.call("POST", f"{WABA}/message_templates", payload=payload(handle))
    if status >= 400:
        error = value.get("error", {})
        print("FAILED", status, error.get("message"), error.get("error_user_msg"))
        return
    print("CREATED", NAME, value.get("status"), value.get("category"))


if __name__ == "__main__":
    try:
        main()
    except RegistrationError as error:
        print("FAILED", error)

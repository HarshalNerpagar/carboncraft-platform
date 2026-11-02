"""
Create the 'owed_item_v1' UTILITY template (text body, one quick-reply button "Done").

One message per owed item goes to the person who owes it: what to do, the customer's WhatsApp
number (it auto-links, so they can reply from their own WhatsApp), the order number and the due
time. The Done button's payload is set at send time (owed_done:<task id>). Business-started
messages outside the 24-hour window only deliver as an approved template. Sample values are
synthetic; no real customer data is submitted.

Idempotent: if the template exists, prints its status and exits.

  docker exec carboncraft_backend python scripts/create_owed_item_template.py
"""
from app.core.config import settings
from app.services.shiprocket_pickup_template_registration import Graph, RegistrationError, checked

NAME = "owed_item_v1"
LANGUAGE = "en"
WABA = settings.whatsapp_business_account_id or "869377562929829"
BODY = ("Follow-up owed to a customer: {{1}}\n\nCustomer WhatsApp: {{2}}\nOrder: {{3}}\nDue: {{4}}\n\n"
        "Tap Done once this is handled.")
EXAMPLES = ["Call the customer about the design preview", "+919800000000", "CC-2611-0000", "2 Nov, 4:30 PM IST"]
BUTTONS = ["Done"]


def payload():
    return {"name": NAME, "language": LANGUAGE, "category": "UTILITY", "components": [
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
    status, value = graph.call("POST", f"{WABA}/message_templates", payload=payload())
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

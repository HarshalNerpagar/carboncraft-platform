"""
Create the 'owed_digest_v1' UTILITY template (text only, no buttons, no customer text).

The team gets one short digest of what is still owed to customers: counts by kind, how many
are past due, and the three oldest as an order number or a short reference. Business-started
messages outside the 24-hour window only deliver as an approved template.

Not run by the code that adds it: submit it by hand when the founder agrees the wording.
Idempotent: if the template exists, prints its status and exits.

  docker exec carboncraft_backend python scripts/create_owed_digest_template.py
"""
from app.core.config import settings
from app.services.shiprocket_pickup_template_registration import Graph, RegistrationError, checked

NAME = "owed_digest_v1"
LANGUAGE = "en"
WABA = settings.whatsapp_business_account_id or "869377562929829"
BODY = ("Team follow-ups still owed: {{1}}. Past due: {{2}}. Oldest: {{3}}. "
        "Please open the dashboard and answer these customers.")
EXAMPLES = ["2 call requests, 3 questions", "1", "CC-2610-0000 (3h), ref a1b2c3 (2h)"]


def payload():
    return {"name": NAME, "language": LANGUAGE, "category": "UTILITY", "components": [
        {"type": "BODY", "text": BODY, "example": {"body_text": [EXAMPLES]}}]}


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

"""Frozen, read-only planning for the September 2026 international identity migration.

Wamid decoding is a legacy-data recovery tool, NOT a runtime identity source.
New webhooks persist their explicit `from` identity. Unknown encodings, mixed
identities, or duplicate destinations abort the migration for manual review.
"""
import base64
import re

EVIDENCE_QUERY = """
SELECT c.id::text AS id, c.phone,
       array_agg(DISTINCT m.whatsapp_message_id)
         FILTER (WHERE m.id IS NOT NULL) AS wamids
FROM customers c
LEFT JOIN conversations v ON v.customer_id=c.id AND v.channel='whatsapp'
LEFT JOIN messages m ON m.conversation_id=v.id AND m.sender_type='customer'
  AND m.whatsapp_message_id IS NOT NULL
WHERE c.phone IS NOT NULL
GROUP BY c.id
"""
_DIGITS = re.compile(r"[1-9][0-9]{6,14}\Z")


def decode_legacy_sender(wamid: str) -> str:
    """Decode only the observed length-prefixed sender field, never arbitrary digits."""
    if not wamid.startswith("wamid."):
        raise ValueError("Unrecognized legacy message identity")
    encoded = wamid[6:]
    raw = base64.b64decode(encoded + "=" * (-len(encoded) % 4), validate=True)
    if len(raw) < 4 or raw[:2] != b"\x1c\x18":
        raise ValueError("Unrecognized legacy message encoding")
    length = raw[2]
    sender = raw[3:3 + length].decode("ascii")
    if len(sender) != length or not _DIGITS.fullmatch(sender):
        raise ValueError("Invalid legacy sender field")
    return sender


def plan_customer_phones(rows):
    """Return all changes, or reject the entire plan on ambiguous evidence."""
    changes, targets = [], {}
    for row in rows:
        old = row["phone"]
        evidence = {decode_legacy_sender(w) for w in (row["wamids"] or [])}
        if len(evidence) > 1:
            raise ValueError(f"Multiple WhatsApp identities on customer {row['id']}")
        if evidence:
            digits = next(iter(evidence))
            # A full identity, an Indian local number, or an old truncation must
            # explain the existing row. Never silently repurpose an unrelated row.
            if old.lstrip("+") not in (digits, digits[-10:]):
                raise ValueError(f"Phone/evidence mismatch on customer {row['id']}")
        elif old.startswith("+"):
            digits = old[1:]
        elif len(old) == 10 and old[0] in "6789":
            # No inbound evidence: preserve the documented pre-migration meaning.
            digits = "91" + old
        elif len(old) > 10:
            digits = old
        else:
            raise ValueError(f"Unresolved legacy phone on customer {row['id']}")
        if not _DIGITS.fullmatch(digits):
            raise ValueError(f"Invalid international identity on customer {row['id']}")
        new = "+" + digits
        if new in targets:
            raise ValueError(f"Identity collision: customers {targets[new]} and {row['id']}")
        targets[new] = row["id"]
        if new != old:
            changes.append({"id": row["id"], "old": old, "new": new,
                            "evidence": bool(evidence)})
    return changes

"""
Repair customers whose phone numbers were mangled by the old Indian-only
normalizer, which truncated every long number to its last 10 digits
(+92 331 8080180 was stored as "3318080180" and displayed as +91).

Ground truth: inbound WhatsApp message ids ("wamid.<base64>") embed the
sender's full wa_id, so the true international number of every customer who
ever messaged us is recoverable from the messages table.

For each customer with WhatsApp conversations:
  - decode the wa_id from their inbound messages
  - exactly one wa_id whose normalized form differs from the stored phone
    -> fix the stored phone (this is the mangled case)
  - more than one wa_id -> the row holds several real people merged by digit
    collision; reported for manual review, never auto-changed
  - target phone already taken by another customer -> reported, not changed

Usage (inside the backend container):
  python scripts/fix_foreign_phone_numbers.py             # dry-run, prints plan
  python scripts/fix_foreign_phone_numbers.py --apply     # write the fixes
  python scripts/fix_foreign_phone_numbers.py --report FILE.csv
                                                          # CSV of all foreign
                                                          # customers + dates
"""

import argparse
import asyncio
import base64
import csv
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import select, text

from app.core.database import async_session_maker
from app.utils.phone import normalize_phone_for_db

WAMID_DIGITS = re.compile(rb"[0-9]{10,15}")

# Country calling codes we actually see in this business, longest prefix wins.
COUNTRY_CODES = {
    "1": "US/Canada", "7": "Russia/Kazakhstan", "20": "Egypt", "27": "South Africa",
    "31": "Netherlands", "33": "France", "34": "Spain", "39": "Italy",
    "44": "United Kingdom", "49": "Germany", "55": "Brazil", "60": "Malaysia",
    "61": "Australia", "62": "Indonesia", "63": "Philippines", "65": "Singapore",
    "66": "Thailand", "81": "Japan", "82": "South Korea", "84": "Vietnam",
    "86": "China", "90": "Turkey", "92": "Pakistan", "93": "Afghanistan",
    "94": "Sri Lanka", "95": "Myanmar", "98": "Iran", "212": "Morocco",
    "230": "Mauritius", "234": "Nigeria", "254": "Kenya", "255": "Tanzania",
    "351": "Portugal", "353": "Ireland", "355": "Albania", "380": "Ukraine",
    "852": "Hong Kong", "880": "Bangladesh", "886": "Taiwan", "960": "Maldives",
    "961": "Lebanon", "962": "Jordan", "965": "Kuwait", "966": "Saudi Arabia",
    "968": "Oman", "971": "UAE", "972": "Israel", "973": "Bahrain",
    "974": "Qatar", "975": "Bhutan", "977": "Nepal",
    "30": "Greece", "32": "Belgium", "36": "Hungary", "40": "Romania",
    "41": "Switzerland", "43": "Austria", "45": "Denmark", "46": "Sweden",
    "47": "Norway", "48": "Poland", "52": "Mexico", "54": "Argentina",
    "56": "Chile", "57": "Colombia", "58": "Venezuela", "64": "New Zealand",
    "233": "Ghana", "249": "Sudan", "250": "Rwanda", "256": "Uganda",
    "356": "Malta", "357": "Cyprus", "420": "Czechia", "670": "Timor-Leste",
    "673": "Brunei", "679": "Fiji", "855": "Cambodia", "856": "Laos",
    "870": "Satellite", "964": "Iraq", "967": "Yemen", "976": "Mongolia",
    "992": "Tajikistan", "993": "Turkmenistan", "994": "Azerbaijan",
    "995": "Georgia", "996": "Kyrgyzstan", "998": "Uzbekistan",
}


def country_for(wa_id: str) -> str:
    if wa_id.startswith("91") and len(wa_id) == 12:
        return "India"
    for length in (3, 2, 1):
        name = COUNTRY_CODES.get(wa_id[:length])
        if name:
            return name
    return "Unknown"


def decode_wamid(wamid: str) -> Optional[str]:
    """Extract the wa_id embedded in a WhatsApp message id.

    A wamid is "wamid." + base64; the decoded bytes start with a short tag
    followed by the length-prefixed ASCII wa_id, so the FIRST digit run of
    10-15 characters is the wa_id (later runs can be noise from the random
    message-hash part).
    """
    if not wamid or not wamid.startswith("wamid."):
        return None
    b64 = wamid[len("wamid."):]
    try:
        raw = base64.b64decode(b64 + "=" * (-len(b64) % 4))
    except Exception:
        return None
    m = WAMID_DIGITS.search(raw)
    return m.group(0).decode() if m else None


async def load_customer_evidence() -> Dict[str, dict]:
    """For every customer with WhatsApp conversations, decode wa_ids from their
    inbound messages and collect first/last inbound timestamps and brands."""
    async with async_session_maker() as db:
        rows = (
            await db.execute(
                text(
                    """
                    SELECT cu.id::text AS customer_id, cu.phone, cu.name,
                           m.whatsapp_message_id AS wamid,
                           m.created_at, b.name AS brand
                    FROM customers cu
                    JOIN conversations c ON c.customer_id = cu.id
                    JOIN brands b ON b.id = c.brand_id
                    JOIN messages m ON m.conversation_id = c.id
                    WHERE c.channel = 'whatsapp'
                      AND m.sender_type = 'customer'
                      AND m.whatsapp_message_id IS NOT NULL
                      AND cu.phone IS NOT NULL
                    ORDER BY m.created_at
                    """
                )
            )
        ).mappings().all()

    customers: Dict[str, dict] = {}
    for r in rows:
        info = customers.setdefault(
            r["customer_id"],
            {
                "phone": r["phone"],
                "name": r["name"],
                "wa_ids": {},           # wa_id -> message count
                "first_msg": r["created_at"],
                "last_msg": r["created_at"],
                "brands": set(),
                "inbound": 0,
            },
        )
        info["last_msg"] = r["created_at"]
        info["brands"].add(r["brand"])
        info["inbound"] += 1
        wa_id = decode_wamid(r["wamid"])
        if wa_id:
            info["wa_ids"][wa_id] = info["wa_ids"].get(wa_id, 0) + 1
    return customers


def plan_fixes(customers: Dict[str, dict]) -> Tuple[List[dict], List[dict]]:
    """Split evidence into (fixes, conflicts)."""
    fixes: List[dict] = []
    conflicts: List[dict] = []
    phone_owner = {info["phone"]: cid for cid, info in customers.items()}

    for cid, info in customers.items():
        wa_ids = info["wa_ids"]
        if not wa_ids:
            continue
        if len(wa_ids) > 1:
            conflicts.append({
                "customer_id": cid, "phone": info["phone"], "name": info["name"],
                "reason": "multiple wa_ids on one customer (digit-collision merge)",
                "wa_ids": dict(wa_ids),
            })
            continue
        wa_id = next(iter(wa_ids))
        target = normalize_phone_for_db(wa_id)
        if target == info["phone"]:
            continue  # already stored correctly
        # The truncated row must be consistent with the real wa_id — a decoded
        # wa_id that does not even end with the stored digits means the row's
        # history is not this sender's; report instead of rewriting.
        if not wa_id.endswith(info["phone"][-10:]):
            conflicts.append({
                "customer_id": cid, "phone": info["phone"], "name": info["name"],
                "reason": f"decoded wa_id {wa_id} does not match stored phone",
                "wa_ids": dict(wa_ids),
            })
            continue
        owner = phone_owner.get(target)
        if owner and owner != cid:
            conflicts.append({
                "customer_id": cid, "phone": info["phone"], "name": info["name"],
                "reason": f"target phone {target} already belongs to customer {owner}",
                "wa_ids": dict(wa_ids),
            })
            continue
        fixes.append({
            "customer_id": cid, "old_phone": info["phone"], "new_phone": target,
            "name": info["name"], "country": country_for(wa_id),
        })
    return fixes, conflicts


async def apply_fixes(fixes: List[dict]) -> int:
    applied = 0
    async with async_session_maker() as db:
        for fix in fixes:
            result = await db.execute(
                text(
                    """
                    UPDATE customers SET phone = :new_phone
                    WHERE id = :cid AND phone = :old_phone
                      AND NOT EXISTS (SELECT 1 FROM customers WHERE phone = :new_phone)
                    """
                ),
                {"new_phone": fix["new_phone"], "cid": fix["customer_id"],
                 "old_phone": fix["old_phone"]},
            )
            if result.rowcount:
                applied += 1
                print(f"  fixed: {fix['old_phone']} -> {fix['new_phone']}  "
                      f"({fix['country']}, {fix['name'] or 'no name'})")
            else:
                print(f"  SKIPPED (raced/conflict): {fix['old_phone']} -> {fix['new_phone']}")
        await db.commit()
    return applied


def write_report(customers: Dict[str, dict], path: str) -> int:
    """CSV of every customer whose real wa_id is non-Indian."""
    rows = []
    for cid, info in customers.items():
        for wa_id, count in info["wa_ids"].items():
            if wa_id.startswith("91") and len(wa_id) == 12:
                continue
            rows.append({
                "phone": f"+{wa_id}",
                "country": country_for(wa_id),
                "name": info["name"] or "",
                "first_message": info["first_msg"].strftime("%Y-%m-%d %H:%M"),
                "last_message": info["last_msg"].strftime("%Y-%m-%d %H:%M"),
                "inbound_messages": count,
                "brands": "+".join(sorted(info["brands"])),
                "customer_id": cid,
            })
    rows.sort(key=lambda r: r["first_message"])
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["phone"])
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="write fixes to the DB")
    parser.add_argument("--report", metavar="FILE", help="write CSV of foreign customers")
    args = parser.parse_args()

    print("Loading inbound-message evidence for all WhatsApp customers...")
    customers = await load_customer_evidence()
    print(f"  {len(customers)} customers with decodable history")

    if args.report:
        n = write_report(customers, args.report)
        print(f"  report: {n} foreign-number rows -> {args.report}")

    fixes, conflicts = plan_fixes(customers)
    print(f"\n{len(fixes)} customers to fix, {len(conflicts)} conflicts for manual review")
    for c in conflicts:
        print(f"  CONFLICT {c['phone']} ({c['name'] or 'no name'}): {c['reason']} {c['wa_ids']}")

    if not args.apply:
        for fix in fixes:
            print(f"  would fix: {fix['old_phone']} -> {fix['new_phone']}  "
                  f"({fix['country']}, {fix['name'] or 'no name'})")
        print("\nDry-run only. Re-run with --apply to write these changes.")
        return

    applied = await apply_fixes(fixes)
    print(f"\nApplied {applied}/{len(fixes)} fixes.")


if __name__ == "__main__":
    raise SystemExit("Retired: use scripts/audit_phone_identities.py and the canonical_customer_phones_001 migration. Legacy normalization can conflate different people.")

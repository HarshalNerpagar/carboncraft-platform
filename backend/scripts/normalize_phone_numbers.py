"""
Phone Number Normalization Script

Finds and merges duplicate customers with the same phone number
stored in different formats (e.g., 918149804558 vs 8149804558).

Run with: python scripts/normalize_phone_numbers.py
"""

import asyncio
import sys
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_session_maker
from app.models.customer import Customer
from app.models.conversation import Conversation
from app.models.message import Message


def normalize_indian_phone(phone: str) -> str:
    """
    Normalize phone number to consistent 10-digit Indian format.
    """
    if not phone:
        return phone

    # Remove all non-digit characters
    digits = ''.join(c for c in phone if c.isdigit())

    # Handle various formats
    if len(digits) == 12 and digits.startswith('91'):
        # 918149804558 -> 8149804558
        return digits[2:]
    elif len(digits) == 11 and digits.startswith('0'):
        # 08149804558 -> 8149804558
        return digits[1:]
    elif len(digits) == 10:
        # Already correct format
        return digits
    elif len(digits) > 10:
        # Take last 10 digits as fallback
        return digits[-10:]
    else:
        # Return as-is for shorter numbers
        return digits


async def find_duplicate_customers(db: AsyncSession) -> dict:
    """
    Find customers with duplicate phone numbers (different formats).

    Returns dict mapping normalized_phone -> list of customer records
    """
    # Get all customers
    result = await db.execute(select(Customer))
    customers = result.scalars().all()

    # Group by normalized phone
    phone_groups: dict = {}
    for customer in customers:
        normalized = normalize_indian_phone(customer.phone)
        if normalized not in phone_groups:
            phone_groups[normalized] = []
        phone_groups[normalized].append(customer)

    # Filter to only duplicates
    duplicates = {
        phone: custs for phone, custs in phone_groups.items()
        if len(custs) > 1
    }

    return duplicates


async def merge_customers(db: AsyncSession, customers: list, normalized_phone: str) -> Customer:
    """
    Merge duplicate customers into one.

    Strategy:
    - Keep the customer with the most conversations/messages
    - Move all conversations from other customers to the kept one
    - Delete the duplicate customers
    """
    if len(customers) <= 1:
        return customers[0] if customers else None

    print(f"\n  Merging {len(customers)} customers with phone {normalized_phone}:")
    for c in customers:
        print(f"    - ID: {c.id}, Name: {c.name}, Phone: {c.phone}")

    # Count conversations per customer
    customer_scores = []
    for customer in customers:
        conv_result = await db.execute(
            select(func.count(Conversation.id)).where(
                Conversation.customer_id == customer.id
            )
        )
        conv_count = conv_result.scalar() or 0

        msg_result = await db.execute(
            select(func.count(Message.id)).where(
                Message.conversation_id.in_(
                    select(Conversation.id).where(Conversation.customer_id == customer.id)
                )
            )
        )
        msg_count = msg_result.scalar() or 0

        customer_scores.append({
            'customer': customer,
            'conversations': conv_count,
            'messages': msg_count,
            'score': conv_count * 100 + msg_count,
            'already_normalized': customer.phone == normalized_phone
        })

    # Sort: prefer already normalized phones, then by score
    customer_scores.sort(key=lambda x: (x['already_normalized'], x['score']), reverse=True)

    # The primary customer to keep
    primary = customer_scores[0]['customer']
    print(f"  Keeping: {primary.id} ({primary.name}) - {customer_scores[0]['conversations']} convs, {customer_scores[0]['messages']} msgs")

    # Merge name if primary doesn't have one
    if not primary.name:
        for cs in customer_scores[1:]:
            if cs['customer'].name:
                primary.name = cs['customer'].name
                print(f"  Taking name from duplicate: {primary.name}")
                break

    # Move conversations from duplicates to primary and delete them
    for cs in customer_scores[1:]:
        duplicate = cs['customer']

        # Move conversations using raw SQL to avoid ORM issues
        from sqlalchemy import text
        await db.execute(
            text("UPDATE conversations SET customer_id = :primary_id WHERE customer_id = :dup_id"),
            {"primary_id": str(primary.id), "dup_id": str(duplicate.id)}
        )
        print(f"  Moved {cs['conversations']} conversations from {duplicate.id}")

        # Delete the duplicate customer using raw SQL
        await db.execute(
            text("DELETE FROM customers WHERE id = :dup_id"),
            {"dup_id": str(duplicate.id)}
        )
        print(f"  Deleted duplicate: {duplicate.id}")

    # Now update primary's phone to normalized format if needed
    if primary.phone != normalized_phone:
        primary.phone = normalized_phone

    await db.commit()
    return primary


async def normalize_all_phones(db: AsyncSession):
    """
    Normalize all customer phone numbers to 10-digit format.
    Skips phones that would create duplicates (those should have been merged already).
    """
    result = await db.execute(select(Customer))
    customers = result.scalars().all()

    # Build a set of existing normalized phones
    existing_phones = set()
    for customer in customers:
        normalized = normalize_indian_phone(customer.phone)
        if customer.phone == normalized:
            existing_phones.add(normalized)

    updated = 0
    skipped = 0
    for customer in customers:
        normalized = normalize_indian_phone(customer.phone)
        if customer.phone != normalized:
            # Check if this would create a duplicate
            if normalized in existing_phones:
                print(f"  SKIPPED (would duplicate): {customer.phone} -> {normalized} ({customer.name})")
                skipped += 1
            else:
                print(f"  Normalizing: {customer.phone} -> {normalized} ({customer.name})")
                customer.phone = normalized
                existing_phones.add(normalized)
                updated += 1

    await db.commit()
    print(f"\n  Normalized {updated} phone numbers, skipped {skipped}")


async def main():
    """Main migration function."""
    print("=" * 60)
    print("PHONE NUMBER NORMALIZATION")
    print("=" * 60)

    async with async_session_maker() as db:
        # Step 1: Find duplicates
        print("\n📱 Step 1: Finding duplicate customers...")
        duplicates = await find_duplicate_customers(db)

        if duplicates:
            print(f"\n  Found {len(duplicates)} phone numbers with duplicates:")
            for phone, custs in duplicates.items():
                print(f"    {phone}: {len(custs)} customers")

            # Step 2: Merge duplicates
            print("\n🔄 Step 2: Merging duplicates...")
            for phone, customers in duplicates.items():
                await merge_customers(db, customers, phone)

            print("\n  ✅ Duplicates merged!")
        else:
            print("\n  ✅ No duplicates found!")

        # Step 3: Normalize all remaining phones
        print("\n📝 Step 3: Normalizing all phone numbers...")
        await normalize_all_phones(db)

    print("\n" + "=" * 60)
    print("DONE!")
    print("=" * 60)


if __name__ == "__main__":
    raise SystemExit("Retired: use scripts/audit_phone_identities.py and the canonical_customer_phones_001 migration. Legacy normalization can conflate different people.")

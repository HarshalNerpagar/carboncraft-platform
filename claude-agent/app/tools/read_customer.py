"""Read-only customer profile tool for Claude Agent."""

import json
from typing import Any

from claude_agent_sdk import tool
from sqlalchemy import text

from ..database import get_readonly_session


def normalize_phone(phone: str) -> str:
    """Normalize phone to 10-digit Indian format."""
    digits = ''.join(c for c in phone if c.isdigit())
    return digits[-10:] if len(digits) >= 10 else digits


@tool(
    name="get_customer_profile",
    description="Get customer profile, preferences, order history summary, and lead score. Use to personalize conversations and understand customer background.",
    input_schema={
        "type": "object",
        "properties": {
            "phone": {
                "type": "string",
                "description": "Customer phone number (any format - will be normalized)"
            }
        },
        "required": ["phone"]
    }
)
async def get_customer_profile_tool(args: dict[str, Any]) -> dict[str, Any]:
    """Read-only customer profile lookup."""

    phone = normalize_phone(args.get("phone", ""))

    if len(phone) < 10:
        return {
            "content": [{
                "type": "text",
                "text": "Invalid phone number format. Please provide a valid 10-digit number."
            }]
        }

    try:
        async with get_readonly_session() as db:
            # Query customer profile
            query = text("""
                SELECT
                    id,
                    phone,
                    name,
                    email,
                    lead_status,
                    lead_score,
                    preferred_language,
                    preferred_products,
                    budget_range,
                    communication_style,
                    total_orders,
                    total_spent,
                    last_order_date,
                    favorite_card_type,
                    total_conversations,
                    common_objections,
                    is_converted,
                    converted_at,
                    city,
                    state,
                    created_at
                FROM customers
                WHERE phone = :phone
            """)

            result = await db.execute(query, {"phone": phone})
            customer = result.fetchone()

            if not customer:
                return {
                    "content": [{
                        "type": "text",
                        "text": "New customer - no profile found. This is their first interaction."
                    }]
                }

            # Build profile summary
            profile = {
                "name": customer.name or "Not provided",
                "lead_status": customer.lead_status,
                "lead_score": f"{customer.lead_score}/100",
            }

            # Add conversion info
            if customer.is_converted:
                profile["customer_type"] = "Existing Customer"
                profile["total_orders"] = customer.total_orders
                profile["total_spent"] = f"Rs.{customer.total_spent:,.0f}" if customer.total_spent else "Rs.0"
                if customer.last_order_date:
                    profile["last_order"] = customer.last_order_date.strftime("%d %b %Y")
                if customer.favorite_card_type:
                    profile["favorite_product"] = customer.favorite_card_type
            else:
                profile["customer_type"] = "Prospect (not yet ordered)"

            # Preferences
            preferences = {}
            if customer.preferred_language:
                preferences["language"] = customer.preferred_language
            if customer.budget_range:
                preferences["budget"] = customer.budget_range
            if customer.preferred_products:
                preferences["interested_in"] = customer.preferred_products
            if customer.communication_style:
                preferences["style"] = customer.communication_style

            if preferences:
                profile["preferences"] = preferences

            # Location
            if customer.city or customer.state:
                location_parts = [p for p in [customer.city, customer.state] if p]
                if location_parts:
                    profile["location"] = ", ".join(location_parts)

            # Objections history (important for sales)
            if customer.common_objections:
                profile["past_objections"] = customer.common_objections

            # Engagement
            profile["total_conversations"] = customer.total_conversations or 0
            if customer.created_at:
                profile["first_contact"] = customer.created_at.strftime("%d %b %Y")

            return {
                "content": [{
                    "type": "text",
                    "text": f"Customer profile:\n{json.dumps(profile, indent=2, ensure_ascii=False)}"
                }]
            }

    except Exception as e:
        return {
            "content": [{
                "type": "text",
                "text": f"Error fetching customer profile: {str(e)}"
            }],
            "is_error": True
        }

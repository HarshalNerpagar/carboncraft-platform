"""Read-only order lookup tool for Claude Agent."""

import json
from typing import Any

from claude_agent_sdk import tool
from sqlalchemy import select

from ..database import get_readonly_session


def normalize_phone(phone: str) -> str:
    """Normalize phone to 10-digit Indian format."""
    digits = ''.join(c for c in phone if c.isdigit())
    return digits[-10:] if len(digits) >= 10 else digits


@tool(
    name="get_orders",
    description="Look up customer orders by phone number. Returns order status, items, tracking, and payment info. Use to check order status or provide delivery updates.",
    input_schema={
        "type": "object",
        "properties": {
            "phone": {
                "type": "string",
                "description": "Customer phone number (any format - will be normalized)"
            },
            "limit": {
                "type": "integer",
                "description": "Maximum number of orders to return (default 5)",
                "default": 5
            }
        },
        "required": ["phone"]
    }
)
async def get_orders_tool(args: dict[str, Any]) -> dict[str, Any]:
    """Read-only order lookup for customer context."""

    phone = normalize_phone(args.get("phone", ""))
    limit = args.get("limit", 5)

    if len(phone) < 10:
        return {
            "content": [{
                "type": "text",
                "text": f"Invalid phone number format. Please provide a valid 10-digit number."
            }]
        }

    try:
        async with get_readonly_session() as db:
            # Import models inside to avoid circular imports
            from sqlalchemy import text

            # Query customers and orders
            query = text("""
                SELECT
                    o.order_number,
                    o.status,
                    o.card_type,
                    o.card_design,
                    o.amount,
                    o.advance_paid,
                    o.balance_paid,
                    o.tracking_number,
                    o.courier,
                    o.estimated_delivery,
                    o.shipping_address,
                    o.created_at,
                    o.confirmed_at,
                    o.shipped_at,
                    o.delivered_at,
                    c.name as customer_name
                FROM orders o
                JOIN customers c ON o.customer_id = c.id
                WHERE c.phone = :phone
                ORDER BY o.created_at DESC
                LIMIT :limit
            """)

            result = await db.execute(query, {"phone": phone, "limit": limit})
            orders = result.fetchall()

            if not orders:
                return {
                    "content": [{
                        "type": "text",
                        "text": f"No orders found for this customer."
                    }]
                }

            # Format orders for Claude
            order_summaries = []
            for order in orders:
                amount = float(order.amount) if order.amount else 0
                advance_paid = float(order.advance_paid) if order.advance_paid else 0
                balance_paid = float(order.balance_paid) if order.balance_paid else 0
                balance_due = amount - advance_paid - balance_paid

                summary = {
                    "order_number": order.order_number or "N/A",
                    "status": order.status,
                    "card_type": order.card_type,
                    "design": order.card_design,
                    "total_amount": f"Rs.{amount:,.0f}",
                    "paid": f"Rs.{advance_paid + balance_paid:,.0f}",
                    "balance_due": f"Rs.{balance_due:,.0f}" if balance_due > 0 else "Fully paid",
                    "created": order.created_at.strftime("%d %b %Y") if order.created_at else None,
                }

                if order.tracking_number:
                    summary["tracking"] = order.tracking_number
                    summary["courier"] = order.courier or "Delhivery"

                if order.estimated_delivery:
                    summary["estimated_delivery"] = order.estimated_delivery.strftime("%d %b %Y")

                if order.shipped_at:
                    summary["shipped_date"] = order.shipped_at.strftime("%d %b %Y")

                if order.delivered_at:
                    summary["delivered_date"] = order.delivered_at.strftime("%d %b %Y")

                order_summaries.append(summary)

            return {
                "content": [{
                    "type": "text",
                    "text": f"Found {len(orders)} order(s):\n{json.dumps(order_summaries, indent=2, ensure_ascii=False)}"
                }]
            }

    except Exception as e:
        return {
            "content": [{
                "type": "text",
                "text": f"Error looking up orders: {str(e)}"
            }],
            "is_error": True
        }

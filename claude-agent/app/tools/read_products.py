"""Read-only product catalog tool for Claude Agent."""

import json
from typing import Any

from claude_agent_sdk import tool
from sqlalchemy import text

from ..database import get_readonly_session


@tool(
    name="get_products",
    description="Get available metal card products with current prices. Use to answer pricing questions or recommend products based on customer needs.",
    input_schema={
        "type": "object",
        "properties": {
            "category": {
                "type": "string",
                "description": "Filter by category: metal_card, nfc_card, custom_design, accessory",
                "enum": ["metal_card", "nfc_card", "custom_design", "accessory"]
            },
            "active_only": {
                "type": "boolean",
                "description": "Only show products currently available for sale (default true)",
                "default": True
            }
        },
        "required": []
    }
)
async def get_products_tool(args: dict[str, Any]) -> dict[str, Any]:
    """Read-only product catalog lookup."""

    category = args.get("category")
    active_only = args.get("active_only", True)

    try:
        async with get_readonly_session() as db:
            # Build query
            query_parts = ["""
                SELECT
                    name,
                    display_name,
                    sku,
                    base_price,
                    discount_percentage,
                    final_price,
                    category,
                    card_type,
                    has_nfc,
                    features,
                    short_description,
                    stock,
                    is_active
                FROM products
                WHERE 1=1
            """]
            params = {}

            if active_only:
                query_parts.append(" AND is_active = true")

            if category:
                query_parts.append(" AND category = :category")
                params["category"] = category

            query_parts.append(" ORDER BY display_order ASC, final_price ASC")

            query = text("".join(query_parts))
            result = await db.execute(query, params)
            products = result.fetchall()

            if not products:
                return {
                    "content": [{
                        "type": "text",
                        "text": "No products found matching the criteria."
                    }]
                }

            # Format products for Claude
            product_list = []
            for p in products:
                base_price = float(p.base_price) if p.base_price else 0
                final_price = float(p.final_price) if p.final_price else 0
                discount = int(p.discount_percentage) if p.discount_percentage else 0

                product_info = {
                    "name": p.display_name or p.name,
                    "price": f"Rs.{final_price:,.0f}",
                    "category": p.category,
                    "in_stock": p.stock > 0 if p.stock else True,
                }

                if discount > 0:
                    product_info["original_price"] = f"Rs.{base_price:,.0f}"
                    product_info["discount"] = f"{discount}% off"

                if p.has_nfc:
                    product_info["nfc"] = "Yes - Tap to Pay enabled"

                if p.card_type:
                    product_info["card_type"] = p.card_type

                if p.features:
                    product_info["features"] = p.features

                if p.short_description:
                    product_info["description"] = p.short_description

                product_list.append(product_info)

            # Create a summary with pricing overview
            summary = f"Available products ({len(product_list)}):\n\n"
            summary += json.dumps(product_list, indent=2, ensure_ascii=False)

            return {
                "content": [{
                    "type": "text",
                    "text": summary
                }]
            }

    except Exception as e:
        return {
            "content": [{
                "type": "text",
                "text": f"Error fetching products: {str(e)}"
            }],
            "is_error": True
        }

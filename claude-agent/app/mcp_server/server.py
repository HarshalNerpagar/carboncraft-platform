#!/usr/bin/env python
"""
MCP Server for CarbonCraft database tools.

This is a standalone MCP server that exposes read-only database tools
for the Claude Code CLI to use during conversations.

Tools:
- get_orders: Look up customer orders by phone number
- get_products: Get available metal card products
- get_customer_profile: Get customer profile and history

Run directly:
    python -m app.mcp_server.server

Or via MCP config:
    {
      "command": "python",
      "args": ["-m", "app.mcp_server.server"]
    }
"""

import asyncio
import json
import os
import sys
from contextlib import asynccontextmanager
from typing import Any, AsyncGenerator

import structlog
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import TextContent, Tool
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

# Configure logging for MCP server (stderr only, stdout is for MCP protocol)
structlog.configure(
    processors=[
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.JSONRenderer()
    ],
    wrapper_class=structlog.BoundLogger,
    context_class=dict,
    logger_factory=structlog.PrintLoggerFactory(file=sys.stderr),
)
logger = structlog.get_logger(__name__)

# Database configuration from environment
DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql+asyncpg://carboncraft:carboncraft@postgres:5432/carboncraft_db")

# Create async engine
engine = create_async_engine(
    DATABASE_URL,
    echo=False,
    pool_size=3,
    max_overflow=5,
    pool_pre_ping=True,
)

async_session_maker = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


@asynccontextmanager
async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Get a database session."""
    async with async_session_maker() as session:
        try:
            yield session
        finally:
            await session.close()


def normalize_phone(phone: str) -> str:
    """Normalize phone to 10-digit Indian format."""
    digits = ''.join(c for c in phone if c.isdigit())
    return digits[-10:] if len(digits) >= 10 else digits


# ============================================================================
# Tool implementations
# ============================================================================

async def get_orders_impl(phone: str, limit: int = 5) -> str:
    """Look up customer orders by phone number."""
    phone = normalize_phone(phone)

    if len(phone) < 10:
        return "Invalid phone number format. Please provide a valid 10-digit number."

    try:
        async with get_db_session() as db:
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
                return "No orders found for this customer."

            # Format orders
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

            return f"Found {len(orders)} order(s):\n{json.dumps(order_summaries, indent=2, ensure_ascii=False)}"

    except Exception as e:
        logger.error("Error looking up orders", error=str(e))
        return f"Error looking up orders: {str(e)}"


async def get_products_impl(category: str = None, active_only: bool = True) -> str:
    """Get available metal card products."""
    try:
        async with get_db_session() as db:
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
                return "No products found matching the criteria."

            # Format products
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

            return f"Available products ({len(product_list)}):\n{json.dumps(product_list, indent=2, ensure_ascii=False)}"

    except Exception as e:
        logger.error("Error fetching products", error=str(e))
        return f"Error fetching products: {str(e)}"


async def get_customer_profile_impl(phone: str) -> str:
    """Get customer profile and history."""
    phone = normalize_phone(phone)

    if len(phone) < 10:
        return "Invalid phone number format. Please provide a valid 10-digit number."

    try:
        async with get_db_session() as db:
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
                return "New customer - no profile found. This is their first interaction."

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

            # Objections history
            if customer.common_objections:
                profile["past_objections"] = customer.common_objections

            # Engagement
            profile["total_conversations"] = customer.total_conversations or 0
            if customer.created_at:
                profile["first_contact"] = customer.created_at.strftime("%d %b %Y")

            return f"Customer profile:\n{json.dumps(profile, indent=2, ensure_ascii=False)}"

    except Exception as e:
        logger.error("Error fetching customer profile", error=str(e))
        return f"Error fetching customer profile: {str(e)}"


# ============================================================================
# MCP Server setup
# ============================================================================

server = Server("carboncraft_db")


@server.list_tools()
async def list_tools() -> list[Tool]:
    """List available tools."""
    return [
        Tool(
            name="get_orders",
            description="Look up customer orders by phone number. Returns order status, items, tracking, and payment info. Use to check order status or provide delivery updates.",
            inputSchema={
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
        ),
        Tool(
            name="get_products",
            description="Get available metal card products with current prices. Use to answer pricing questions or recommend products based on customer needs.",
            inputSchema={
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
        ),
        Tool(
            name="get_customer_profile",
            description="Get customer profile, preferences, order history summary, and lead score. Use to personalize conversations and understand customer background.",
            inputSchema={
                "type": "object",
                "properties": {
                    "phone": {
                        "type": "string",
                        "description": "Customer phone number (any format - will be normalized)"
                    }
                },
                "required": ["phone"]
            }
        ),
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict[str, Any]) -> list[TextContent]:
    """Handle tool calls."""
    logger.info("Tool called", tool=name, arguments=arguments)

    try:
        if name == "get_orders":
            result = await get_orders_impl(
                phone=arguments.get("phone", ""),
                limit=arguments.get("limit", 5)
            )
        elif name == "get_products":
            result = await get_products_impl(
                category=arguments.get("category"),
                active_only=arguments.get("active_only", True)
            )
        elif name == "get_customer_profile":
            result = await get_customer_profile_impl(
                phone=arguments.get("phone", "")
            )
        else:
            result = f"Unknown tool: {name}"

        return [TextContent(type="text", text=result)]

    except Exception as e:
        logger.error("Tool execution error", tool=name, error=str(e))
        return [TextContent(type="text", text=f"Error executing {name}: {str(e)}")]


async def run_server():
    """Run the MCP server."""
    logger.info("Starting CarbonCraft MCP server")

    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            server.create_initialization_options()
        )


def main():
    """Entry point."""
    asyncio.run(run_server())


if __name__ == "__main__":
    main()

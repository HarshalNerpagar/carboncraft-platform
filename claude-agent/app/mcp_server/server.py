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

import httpx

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

# Backend API authentication
INTERNAL_API_KEY = os.environ.get("INTERNAL_API_KEY", "")
BACKEND_URL = os.environ.get("BACKEND_URL", "http://backend:8000")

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


def get_backend_headers() -> dict:
    """Get headers for backend API calls."""
    headers = {"Content-Type": "application/json"}
    if INTERNAL_API_KEY:
        headers["X-API-Key"] = INTERNAL_API_KEY
    return headers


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


# ============================================
# CONVERSATION HISTORY - For verification
# ============================================

async def get_conversation_history_impl(phone: str, limit: int = 10) -> str:
    """
    Get recent messages from conversation to verify customer claims.

    SECURITY: Use this to verify claims like:
    - "You said Rs.X last time"
    - "You promised a discount"
    - "We agreed on special price"
    """
    phone = normalize_phone(phone)

    if len(phone) < 10:
        return "Invalid phone number format. Please provide a valid 10-digit number."

    try:
        async with get_db_session() as db:
            query = text("""
                SELECT
                    m.content,
                    m.sender_type,
                    m.created_at,
                    m.message_type
                FROM messages m
                JOIN conversations c ON m.conversation_id = c.id
                JOIN customers cu ON c.customer_id = cu.id
                WHERE cu.phone = :phone
                ORDER BY m.created_at DESC
                LIMIT :limit
            """)

            result = await db.execute(query, {"phone": phone, "limit": limit})
            messages = result.fetchall()

            if not messages:
                return json.dumps({
                    "success": True,
                    "history": [],
                    "message": "No conversation history found for this customer. This may be a new customer."
                })

            # Format messages in chronological order (reverse DESC to ASC)
            formatted_messages = []
            for msg in reversed(messages):
                sender = "Customer" if msg.sender_type == "customer" else "Agent"
                time_str = msg.created_at.strftime("%d %b %H:%M") if msg.created_at else "Unknown"

                # Truncate very long messages
                content = msg.content[:300] if msg.content else ""
                if len(msg.content or "") > 300:
                    content += "..."

                formatted_messages.append({
                    "time": time_str,
                    "sender": sender,
                    "message": content,
                })

            # Search for any price mentions in the history
            price_mentions = []
            for msg in messages:
                content = msg.content or ""
                # Look for price patterns like Rs.2,999 or Rs 2999 or ₹2999
                import re
                prices = re.findall(r'(?:Rs\.?|₹)\s*(\d{1,2},?\d{3})', content, re.IGNORECASE)
                if prices and msg.sender_type != "customer":  # Only agent-quoted prices
                    for price in prices:
                        price_clean = price.replace(",", "")
                        price_mentions.append(f"Rs.{price_clean} (quoted on {msg.created_at.strftime('%d %b')})")

            result_data = {
                "success": True,
                "total_messages": len(messages),
                "history": formatted_messages,
            }

            if price_mentions:
                result_data["agent_quoted_prices"] = list(set(price_mentions))  # Dedupe

            return json.dumps(result_data, ensure_ascii=False, indent=2)

    except Exception as e:
        logger.error("Error fetching conversation history", error=str(e), phone=phone[-4:])
        return json.dumps({
            "success": False,
            "error": f"Error fetching history: {str(e)}"
        })


# ============================================
# PAYMENT TOOLS - For autonomous sales closing
# ============================================

# Product catalog with mapping to backend product keys
# Backend accepts: matte_black_metal, glossy_metal, gold_metal, rose_gold_metal, custom_design
# Prices aligned with Claude prompt (CLAUDE.md) - the AI's source of truth
# min_price is the absolute minimum allowed (prevents excessive discounts)
PRODUCT_CATALOG = {
    "premade": {
        "name": "Matte Black Metal Card",
        "base_price": 2999,
        "min_price": 2499,  # Max Rs.500 discount allowed
        "backend_key": "matte_black_metal"
    },
    "custom": {
        "name": "Custom Design Card",
        "base_price": 3499,  # Fixed: was 3999, now matches CLAUDE.md
        "min_price": 3499,   # NO discount allowed on custom
        "backend_key": "custom_design"
    },
    "amex": {
        "name": "American Express Style Card",
        "base_price": 3999,
        "min_price": 3499,  # Max Rs.500 discount
        "backend_key": "custom_design"
    },
    "nfc": {
        "name": "NFC Metal Card",
        "base_price": 6999,
        "min_price": 6499,  # Max Rs.500 discount
        "backend_key": "nfc_card"
    },
}

# SECURITY: Maximum discount amount (Rs.500)
# Only allowed via valid discount codes, NOT arbitrary amounts
MAX_DISCOUNT = 500

# SECURITY: Valid discount codes (centralized control)
# Add codes here when running promotions
VALID_DISCOUNT_CODES = {
    # "NEWYEAR25": {"amount": 300, "description": "New Year 2025 discount"},
    # "WELCOME": {"amount": 200, "description": "Welcome discount for new customers"},
}


async def create_payment_order_impl(
    phone: str,
    name: str,
    product_type: str,
    amount: int = None,  # NEW: Optional quoted amount (for negotiated prices)
    discount_code: str = None,  # SECURITY: Optional authorized discount code
    description: str = None,
    expiry_minutes: int = 60,
) -> str:
    """
    Create and send WhatsApp payment link to customer.

    Amount handling:
    - If 'amount' is provided: Use that exact amount (validated against min/max)
    - If 'amount' is None: Use base_price from catalog
    - discount_code can still apply additional discount on top

    This allows AI to honor negotiated prices while preventing manipulation.
    """
    try:
        # Validate product
        if product_type not in PRODUCT_CATALOG:
            valid_products = list(PRODUCT_CATALOG.keys())
            return json.dumps({
                "success": False,
                "error": f"Invalid product. Use: {', '.join(valid_products)}"
            })

        product = PRODUCT_CATALOG[product_type]
        base_price = product["base_price"]
        min_price = product["min_price"]
        discount_applied = 0
        discount_reason = None

        # Determine final amount
        if amount is not None:
            # SECURITY: Validate quoted amount is within allowed range
            if amount > base_price:
                return json.dumps({
                    "success": False,
                    "error": f"Amount Rs.{amount} exceeds base price Rs.{base_price} for {product_type}"
                })
            if amount < min_price:
                return json.dumps({
                    "success": False,
                    "error": f"Amount Rs.{amount} is below minimum Rs.{min_price} for {product_type}. Cannot discount below minimum."
                })
            final_amount = amount
            discount_applied = base_price - amount
            if discount_applied > 0:
                discount_reason = "negotiated_price"
            logger.info(
                "Using quoted amount",
                quoted=amount,
                base_price=base_price,
                discount=discount_applied,
                product=product_type,
            )
        else:
            # No amount specified - use base price
            final_amount = base_price

        # Apply discount code on top (if valid and amount allows)
        if discount_code and discount_code.upper() in VALID_DISCOUNT_CODES:
            discount_info = VALID_DISCOUNT_CODES[discount_code.upper()]
            code_discount = min(discount_info["amount"], MAX_DISCOUNT)
            potential_amount = final_amount - code_discount

            if potential_amount >= min_price:
                final_amount = potential_amount
                discount_applied += code_discount
                discount_reason = discount_info["description"]
                logger.info(
                    "Discount code applied",
                    code=discount_code,
                    additional_discount=code_discount,
                    final_amount=final_amount,
                )
            else:
                logger.warning(
                    "Discount code would exceed minimum price, not applied",
                    code=discount_code,
                    current_amount=final_amount,
                    min_price=min_price,
                )
        elif discount_code:
            # Invalid discount code provided
            logger.warning(
                "Invalid discount code attempted",
                code=discount_code,
                phone=phone[-4:],
            )
            # Continue without discount, don't error out

        # Clean phone number
        phone_clean = normalize_phone(phone)

        if len(phone_clean) < 10:
            return json.dumps({
                "success": False,
                "error": "Invalid phone number. Please provide a valid 10-digit number."
            })

        # Get backend product key (maps simplified names to actual backend keys)
        backend_product_key = product["backend_key"]

        # Call backend API
        # Backend will ALSO validate the amount against catalog (defense in depth)
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{BACKEND_URL}/admin/whatsapp-payments/create",
                json={
                    "customer_phone": phone_clean,
                    "customer_name": name,
                    "amount": float(final_amount),
                    "product_type": backend_product_key,
                    "description": description or product["name"],
                    "expiry_minutes": expiry_minutes,
                },
                headers=get_backend_headers(),
            )

            if response.status_code in [200, 201]:
                data = response.json()
                result = {
                    "success": True,
                    "message": f"Payment link sent to {name}!",
                    "order_number": data.get("order_number"),
                    "amount": f"Rs.{final_amount:,.0f}",
                    "product": product["name"],
                    "expires_in": f"{expiry_minutes} minutes",
                    "reference_id": data.get("reference_id"),
                    "instruction": "Customer will receive payment option in WhatsApp."
                }

                # Include discount info if applied
                if discount_applied > 0:
                    result["original_price"] = f"Rs.{base_price:,.0f}"
                    result["discount_applied"] = f"Rs.{discount_applied:,.0f}"
                    result["discount_reason"] = discount_reason

                return json.dumps(result, ensure_ascii=False)
            else:
                error_detail = response.text[:200] if response.text else "Unknown error"
                return json.dumps({
                    "success": False,
                    "error": f"API error: {response.status_code}",
                    "details": error_detail
                })

    except httpx.TimeoutException:
        return json.dumps({"success": False, "error": "Request timed out. Try again."})
    except Exception as e:
        logger.error("Payment order error", error=str(e))
        return json.dumps({"success": False, "error": str(e)})


async def get_payment_catalog_impl() -> str:
    """Get product catalog with prices."""
    products = []
    for product_type, info in PRODUCT_CATALOG.items():
        products.append({
            "type": product_type,
            "name": info["name"],
            "base_price": f"Rs.{info['base_price']:,}",
            "min_price": f"Rs.{info['min_price']:,}",
        })

    return json.dumps({
        "success": True,
        "products": products,
        "note": "Use 'type' value when creating payment orders. Use 'amount' param to specify negotiated price (must be >= min_price)."
    }, ensure_ascii=False)


async def create_advance_payment_impl(
    phone: str,
    name: str,
    product_type: str,
    advance_amount: int,
    total_amount: int,
    description: str = None,
    expiry_minutes: int = 60,
) -> str:
    """
    Create order with ADVANCE payment link.

    Use this when customer wants to pay advance first (e.g., Rs.1,000).
    Balance will be collected after production.
    """
    try:
        # Map simplified product types to backend keys
        product_mapping = {
            "premade": "matte_black_metal",
            "custom": "custom_design",
            "amex": "custom_design",
            "nfc": "nfc_card",
            "matte_black_metal": "matte_black_metal",
            "glossy_metal": "glossy_metal",
            "gold_metal": "gold_metal",
            "rose_gold_metal": "rose_gold_metal",
            "custom_design": "custom_design",
            "nfc_card": "nfc_card",
        }

        backend_product = product_mapping.get(product_type.lower())
        if not backend_product:
            return json.dumps({
                "success": False,
                "error": f"Invalid product type: {product_type}. Use: premade, custom, amex, nfc"
            })

        # SECURITY: Validate total_amount against PRODUCT_CATALOG
        # Prevents AI from passing arbitrary total_amount values
        product_type_normalized = product_type.lower()
        # Map to canonical product type for catalog lookup
        canonical_type = {
            "premade": "premade",
            "matte_black_metal": "premade",
            "custom": "custom",
            "custom_design": "custom",
            "amex": "amex",
            "nfc": "nfc",
            "nfc_card": "nfc",
        }.get(product_type_normalized)

        if canonical_type and canonical_type in PRODUCT_CATALOG:
            expected_base = PRODUCT_CATALOG[canonical_type]["base_price"]
            min_price = PRODUCT_CATALOG[canonical_type]["min_price"]
            if total_amount < min_price:
                return json.dumps({
                    "success": False,
                    "error": f"Invalid total_amount Rs.{total_amount}. Minimum for {canonical_type} is Rs.{min_price}"
                })
            if total_amount > expected_base:
                return json.dumps({
                    "success": False,
                    "error": f"Invalid total_amount Rs.{total_amount}. Base price for {canonical_type} is Rs.{expected_base}"
                })
            logger.info(
                "Advance payment total validated",
                product=canonical_type,
                total=total_amount,
                base=expected_base,
                min_price=min_price,
            )

        # Validate amounts
        if advance_amount < 100:
            return json.dumps({
                "success": False,
                "error": "Minimum advance amount is Rs.100"
            })

        if advance_amount >= total_amount:
            return json.dumps({
                "success": False,
                "error": "Advance must be less than total. For full payment, use create_payment_order instead."
            })

        # Clean phone number
        phone_clean = normalize_phone(phone)
        if len(phone_clean) < 10:
            return json.dumps({
                "success": False,
                "error": "Invalid phone number. Please provide a valid 10-digit number."
            })

        # Call backend API
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{BACKEND_URL}/admin/whatsapp-payments/create-advance",
                json={
                    "customer_phone": phone_clean,
                    "customer_name": name,
                    "advance_amount": float(advance_amount),
                    "total_amount": float(total_amount),
                    "product_type": backend_product,
                    "description": description,
                    "expiry_minutes": expiry_minutes,
                },
                headers=get_backend_headers(),
            )

            if response.status_code in [200, 201]:
                data = response.json()
                balance = total_amount - advance_amount
                return json.dumps({
                    "success": True,
                    "message": f"Advance payment link sent to {name}!",
                    "order_number": data.get("order_number"),
                    "advance_amount": f"Rs.{advance_amount:,}",
                    "total_amount": f"Rs.{total_amount:,}",
                    "balance_due": f"Rs.{balance:,} (after production)",
                    "reference_id": data.get("reference_id"),
                    "expires_in": f"{expiry_minutes} minutes",
                    "instruction": "Customer will receive advance payment button in WhatsApp. Balance collected after card is ready.",
                }, ensure_ascii=False)
            else:
                error_detail = response.text[:200] if response.text else "Unknown error"
                return json.dumps({
                    "success": False,
                    "error": f"API error: {response.status_code}",
                    "details": error_detail
                })

    except httpx.TimeoutException:
        return json.dumps({"success": False, "error": "Request timed out. Try again."})
    except Exception as e:
        logger.error("Advance payment order error", error=str(e))
        return json.dumps({"success": False, "error": str(e)})


async def check_payment_status_impl(order_number: str) -> str:
    """Check payment status of an order."""
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                f"{BACKEND_URL}/admin/orders",
                params={"search": order_number},
                headers=get_backend_headers(),
            )

            if response.status_code == 200:
                data = response.json()
                orders = data.get("orders", [])

                for order in orders:
                    if order.get("order_number") == order_number:
                        return json.dumps({
                            "success": True,
                            "order_number": order.get("order_number"),
                            "payment_status": order.get("payment_status"),
                            "order_status": order.get("status"),
                            "amount": f"Rs.{order.get('amount', 0):,.0f}",
                        }, ensure_ascii=False)

                return json.dumps({"success": False, "error": "Order not found"})
            else:
                return json.dumps({"success": False, "error": f"API error: {response.status_code}"})

    except Exception as e:
        logger.error("Payment status check error", error=str(e))
        return json.dumps({"success": False, "error": str(e)})


# ============================================
# PAYMENT VERIFICATION - SECURITY CRITICAL
# ============================================

async def verify_customer_payment_impl(phone: str) -> str:
    """
    SECURITY-CRITICAL: Verify if customer has actually paid.

    Use this BEFORE accepting any payment claims/screenshots.
    Returns: Recent payments for phone number with verification status.

    INCIDENT CONTEXT (2026-01-26):
    Customer sent fake payment screenshot, AI said "Payment successful!" without
    database verification. This tool prevents that fraud by checking actual payment
    status in database before confirming to customer.
    """
    try:
        # Normalize phone number to 10-digit format
        normalized = normalize_phone(phone)

        if len(normalized) < 10:
            return json.dumps({
                "success": False,
                "verified": False,
                "error": "Invalid phone number format. Please provide valid 10-digit number."
            })

        logger.info(
            "Verifying customer payment",
            phone_last4=normalized[-4:],
        )

        async with get_db_session() as db:
            # Get customer's recent orders with payment status
            query = text("""
                SELECT
                    o.order_number,
                    o.status as order_status,
                    o.amount,
                    o.advance_paid,
                    o.balance_paid,
                    o.created_at,
                    o.confirmed_at,
                    CASE
                        WHEN o.advance_paid > 0 AND o.advance_paid >= o.amount THEN 'fully_paid'
                        WHEN o.advance_paid > 0 THEN 'advance_paid'
                        WHEN o.confirmed_at IS NOT NULL THEN 'confirmed_pending'
                        ELSE 'pending'
                    END as payment_status
                FROM orders o
                JOIN customers c ON o.customer_id = c.id
                WHERE c.phone = :phone
                ORDER BY o.created_at DESC
                LIMIT 5
            """)

            result = await db.execute(query, {"phone": normalized})
            orders = result.fetchall()

            if not orders:
                logger.info(
                    "No orders found for customer",
                    phone_last4=normalized[-4:],
                )
                return json.dumps({
                    "success": True,
                    "verified": False,
                    "message": "No orders found for this customer. Payment NOT verified. If customer claims to have paid, ask for order number or check if they used correct payment link.",
                    "payments": []
                }, ensure_ascii=False)

            payments = []
            has_confirmed_payment = False

            for order in orders:
                amount = float(order.amount) if order.amount else 0
                advance_paid = float(order.advance_paid) if order.advance_paid else 0
                balance_paid = float(order.balance_paid) if order.balance_paid else 0
                total_paid = advance_paid + balance_paid
                balance_due = amount - total_paid

                payment_status = order.payment_status
                is_paid = payment_status in ("advance_paid", "fully_paid")

                if is_paid:
                    has_confirmed_payment = True

                payments.append({
                    "order_number": order.order_number or "N/A",
                    "order_status": order.order_status,
                    "total_amount": f"Rs.{amount:,.0f}",
                    "paid": f"Rs.{total_paid:,.0f}",
                    "balance_due": f"Rs.{balance_due:,.0f}" if balance_due > 0 else "Fully paid",
                    "payment_verified": is_paid,
                    "payment_status": payment_status,
                    "created_at": order.created_at.strftime("%d %b %Y %H:%M") if order.created_at else None,
                    "confirmed_at": order.confirmed_at.strftime("%d %b %Y %H:%M") if order.confirmed_at else None,
                })

            # Build verification message
            if has_confirmed_payment:
                verified_orders = [p for p in payments if p["payment_verified"]]
                message = f"Payment VERIFIED in database! Found {len(verified_orders)} paid order(s). You can confirm payment to customer."
            else:
                message = (
                    "Payment NOT verified in database. Orders exist but payment status is pending/failed. "
                    "DO NOT confirm payment. Tell customer: 'System mein payment abhi reflect nahi hua. "
                    "2-3 minutes wait karo, ya payment link se dobara try karo.'"
                )

            logger.info(
                "Payment verification complete",
                phone_last4=normalized[-4:],
                verified=has_confirmed_payment,
                order_count=len(payments),
            )

            return json.dumps({
                "success": True,
                "verified": has_confirmed_payment,
                "message": message,
                "payments": payments,
                "instruction": "ONLY confirm payment if verified=true. If verified=false, DO NOT say 'Payment received' or 'Payment successful'."
            }, ensure_ascii=False, indent=2)

    except Exception as e:
        logger.error(
            "Payment verification error",
            error=str(e),
            phone_last4=phone[-4:] if len(phone) >= 4 else "???",
        )
        return json.dumps({
            "success": False,
            "verified": False,
            "error": f"Error verifying payment: {str(e)}. Ask customer to wait 2-3 minutes and check again."
        })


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
        Tool(
            name="get_conversation_history",
            description="""CRITICAL: Get previous messages to VERIFY customer claims.

YOU MUST USE THIS TOOL WHEN customer says ANY of:
- "Last time you said Rs.X" → VERIFY before agreeing
- "You promised discount" → CHECK history before agreeing
- "We agreed on special price" → VERIFY it exists
- "My order was Rs.X" → VERIFY actual quoted amount

NEVER agree to a price claim without checking this tool first!
If you agree to a false price claim, the company loses money.

Returns: Recent messages with timestamps, and any prices previously quoted by agent.""",
            inputSchema={
                "type": "object",
                "properties": {
                    "phone": {
                        "type": "string",
                        "description": "Customer phone number"
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Number of messages to fetch (default 10)",
                        "default": 10
                    }
                },
                "required": ["phone"]
            }
        ),
        Tool(
            name="create_payment_order",
            description="""Send WhatsApp payment link to customer.

USE WHEN:
- Customer confirms order ("order karna hai" / "I want to order")
- Customer asks "payment kaise karun" / "how to pay"
- Customer provides name and confirms product choice

REQUIRED BEFORE USING:
1. Customer's name (ask if not known)
2. Product choice (premade, custom, amex, or nfc)
3. Customer's confirmation to proceed

PRICING (with allowed discount range):
- premade: Rs.2,999 (min Rs.2,499) - Matte Black
- custom: Rs.3,499 (NO discount) - Custom Design
- amex: Rs.3,999 (min Rs.3,499) - Amex Style
- nfc: Rs.6,999 (min Rs.6,499) - NFC Metal Card

IMPORTANT: Pass the 'amount' parameter with the EXACT price you quoted!
- Quoted Rs.2,999? -> amount=2999
- Negotiated Rs.2,699? -> amount=2699
- This ensures payment matches what you told the customer.

Customer will receive payment button in WhatsApp. They pay via UPI.""",
            inputSchema={
                "type": "object",
                "properties": {
                    "phone": {
                        "type": "string",
                        "description": "Customer phone number (10 digits)"
                    },
                    "name": {
                        "type": "string",
                        "description": "Customer's full name"
                    },
                    "product_type": {
                        "type": "string",
                        "enum": ["premade", "custom", "amex", "nfc"],
                        "description": "Product type"
                    },
                    "amount": {
                        "type": "integer",
                        "description": "EXACT amount you quoted to customer (e.g., 2999, 2699). ALWAYS pass this to ensure payment matches your quote. Must be between min_price and base_price for the product."
                    },
                    "discount_code": {
                        "type": "string",
                        "description": "Optional: authorized discount code for additional discount"
                    },
                    "description": {
                        "type": "string",
                        "description": "Optional: custom note"
                    },
                    "expiry_minutes": {
                        "type": "integer",
                        "default": 60,
                        "description": "Link validity in minutes"
                    }
                },
                "required": ["phone", "name", "product_type"]
            }
        ),
        Tool(
            name="get_payment_catalog",
            description="Get products and prices. Use when customer asks about options or pricing.",
            inputSchema={
                "type": "object",
                "properties": {},
                "required": []
            }
        ),
        Tool(
            name="check_payment_status",
            description="Check if customer paid. Use order number like CC-2601-0043.",
            inputSchema={
                "type": "object",
                "properties": {
                    "order_number": {
                        "type": "string",
                        "description": "Order number like CC-2601-0043"
                    }
                },
                "required": ["order_number"]
            }
        ),
        Tool(
            name="create_advance_payment",
            description="""Send ADVANCE payment link (e.g., Rs.1,000) for new order.

USE WHEN customer says:
- "Pehle Rs.1,000 advance dena hai"
- "Advance payment karna hai"
- "Part payment pehle"
- Any request for partial/advance payment

This is DIFFERENT from create_payment_order:
- create_payment_order: Full product price payment
- create_advance_payment: Advance payment first, balance later

FLOW:
1. Customer confirms order + provides name
2. YOU CALL create_advance_payment with:
   - advance_amount: Rs.1,000 (or whatever customer agreed)
   - total_amount: Full product price (e.g., Rs.2,999)
3. Customer pays advance via WhatsApp
4. Balance collected after production (use send_balance_payment later)

EXAMPLE:
Customer: "₹1,000 advance dena hai, baaki baad mein"
→ create_advance_payment(phone, name, "premade", advance_amount=1000, total_amount=2999)""",
            inputSchema={
                "type": "object",
                "properties": {
                    "phone": {
                        "type": "string",
                        "description": "Customer phone number (10 digits)"
                    },
                    "name": {
                        "type": "string",
                        "description": "Customer's full name"
                    },
                    "product_type": {
                        "type": "string",
                        "enum": ["premade", "custom", "amex", "nfc"],
                        "description": "Product type"
                    },
                    "advance_amount": {
                        "type": "integer",
                        "description": "Advance amount to collect now (e.g., 1000)"
                    },
                    "total_amount": {
                        "type": "integer",
                        "description": "Total order amount (e.g., 2999, 5599)"
                    },
                    "description": {
                        "type": "string",
                        "description": "Optional: order description"
                    },
                    "expiry_minutes": {
                        "type": "integer",
                        "default": 60,
                        "description": "Link validity in minutes"
                    }
                },
                "required": ["phone", "name", "product_type", "advance_amount", "total_amount"]
            }
        ),
        Tool(
            name="verify_customer_payment",
            description="""🚨 SECURITY-CRITICAL: Verify if customer has actually paid.

USE THIS TOOL BEFORE confirming ANY payment claims!

⚠️ MANDATORY WHEN customer:
- Sends payment screenshot/receipt image
- Says "Payment ho gaya" / "Already paid"
- Shows UPI confirmation image
- Claims "Check karein, payment ho gaya"

🔒 WORKFLOW:
1. Customer claims payment → YOU CALL verify_customer_payment(phone)
2. Check "verified" field in response
3. ONLY IF verified=true → Confirm payment to customer
4. IF verified=false → Tell customer "System mein abhi reflect nahi hua, 2-3 min wait karo"

❌ NEVER say "Payment received!" or "Payment successful!" without calling this tool first.

⚡ WHY THIS EXISTS:
On 2026-01-26, AI confirmed "Payment successful! 🎉" based on a screenshot without
database verification. Payment was actually failed/pending. This tool prevents fraud.""",
            inputSchema={
                "type": "object",
                "properties": {
                    "phone": {
                        "type": "string",
                        "description": "Customer's phone number (10 digits or with +91)"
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
        elif name == "get_conversation_history":
            result = await get_conversation_history_impl(
                phone=arguments.get("phone", ""),
                limit=arguments.get("limit", 10)
            )
        elif name == "create_payment_order":
            result = await create_payment_order_impl(
                phone=arguments.get("phone", ""),
                name=arguments.get("name", ""),
                product_type=arguments.get("product_type", ""),
                amount=arguments.get("amount"),  # Optional: quoted amount
                discount_code=arguments.get("discount_code"),
                description=arguments.get("description"),
                expiry_minutes=arguments.get("expiry_minutes", 60),
            )
        elif name == "get_payment_catalog":
            result = await get_payment_catalog_impl()
        elif name == "check_payment_status":
            result = await check_payment_status_impl(
                order_number=arguments.get("order_number", "")
            )
        elif name == "create_advance_payment":
            result = await create_advance_payment_impl(
                phone=arguments.get("phone", ""),
                name=arguments.get("name", ""),
                product_type=arguments.get("product_type", ""),
                advance_amount=arguments.get("advance_amount", 1000),
                total_amount=arguments.get("total_amount", 2999),
                description=arguments.get("description"),
                expiry_minutes=arguments.get("expiry_minutes", 60),
            )
        elif name == "verify_customer_payment":
            result = await verify_customer_payment_impl(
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

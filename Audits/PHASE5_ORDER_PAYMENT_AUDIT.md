# CarbonCraft CISS - Phase 5: Order & Payment System Audit

**Audit Date:** December 8, 2025
**Auditor:** Claude (AI Security Auditor)
**Scope:** Order management, payment processing, Razorpay integration, WhatsApp payments
**Classification:** COMPREHENSIVE SECURITY & ARCHITECTURE AUDIT

---

## Executive Summary

The Order & Payment System is a sophisticated e-commerce engine with multiple payment channels including Razorpay, WhatsApp Pay, UPI, and COD. This audit reveals a **well-designed payment architecture** with proper signature verification and comprehensive order lifecycle management, but identifies **critical authentication gaps** in all API endpoints that must be addressed before production deployment.

### Overall Assessment: 78/100

| Category | Score | Status |
|----------|-------|--------|
| Data Model Design | 92/100 | Excellent |
| Payment Processing | 88/100 | Good |
| Razorpay Integration | 90/100 | Excellent |
| WhatsApp Payments | 85/100 | Good |
| API Security | 45/100 | Critical Issues |
| Order Lifecycle | 88/100 | Good |
| Frontend UX | 80/100 | Good |

---

## SECTION 1: Order Model Audit

### File: `/backend/app/models/order.py` (399 lines)

#### Table Schema: `orders`

| Field | Type | Nullable | Default | Index | FK | Description |
|-------|------|----------|---------|-------|-----|-------------|
| `id` | UUID | No | uuid4() | PK | - | Primary identifier |
| `order_number` | String(20) | Yes | None | Yes (Unique) | - | Human-readable: CC-YYMM-NNNN |
| `customer_id` | UUID | No | - | Yes | customers.id | FK with CASCADE delete |
| `conversation_id` | UUID | Yes | None | No | conversations.id | FK with SET NULL |
| `agent_id` | UUID | Yes | None | No | agents.id | Agent who created/handled |
| `product_id` | UUID | Yes | None | No | products.id | Primary product |
| `card_type` | Enum | No | - | No | - | CardType enum |
| `service_type` | Enum | No | DIY | No | - | DIY or FULL_SERVICE |
| `card_design` | String(200) | Yes | None | No | - | Product/design name |
| `design_description` | Text | Yes | None | No | - | Custom design details |
| `customization_notes` | Text | Yes | None | No | - | Special requests |
| `name_on_card` | String(100) | Yes | None | No | - | Name for engraving |
| `name_position` | String(20) | Yes | "front" | No | - | front/back |
| `status` | Enum | No | PENDING | No | - | OrderStatus enum |
| `payment_status` | Enum | No | PENDING | No | - | PaymentStatus enum |
| `subtotal` | Numeric(10,2) | No | 0.00 | No | - | Before discount |
| `discount` | Numeric(10,2) | No | 0.00 | No | - | Discount amount |
| `discount_code` | String(50) | Yes | None | No | - | Coupon code |
| `amount` | Numeric(10,2) | No | - | No | - | Total after discount |
| `advance_amount` | Numeric(10,2) | No | 1000.00 | No | - | Required advance |
| `advance_paid` | Numeric(10,2) | No | 0.00 | No | - | Advance received |
| `balance_paid` | Numeric(10,2) | No | 0.00 | No | - | Balance received |
| `shipping_name` | String(100) | Yes | None | No | - | Recipient name |
| `shipping_phone` | String(20) | Yes | None | No | - | Contact phone |
| `shipping_address` | Text | Yes | None | No | - | Full address |
| `shipping_city` | String(100) | Yes | None | No | - | City |
| `shipping_state` | String(100) | Yes | None | No | - | State |
| `shipping_pincode` | String(10) | Yes | None | No | - | PIN code |
| `tracking_number` | String(100) | Yes | None | No | - | Courier tracking |
| `courier` | String(50) | Yes | "Delhivery" | No | - | Courier service |
| `estimated_delivery` | Date | Yes | None | No | - | Estimated date |
| `razorpay_order_id` | String(100) | Yes | None | Yes | - | Razorpay order ID |
| `razorpay_payment_id` | String(100) | Yes | None | No | - | Razorpay payment ID |
| `source` | Enum | No | WEBSITE | No | - | OrderSource enum |
| `internal_notes` | Text | Yes | None | No | - | Agent notes |
| `is_priority` | Boolean | No | False | No | - | Priority flag |
| `created_at` | DateTime | No | now() | No | - | Creation timestamp |
| `updated_at` | DateTime | No | now() | No | - | Update timestamp |
| `confirmed_at` | DateTime | Yes | None | No | - | Confirmation time |
| `production_started_at` | DateTime | Yes | None | No | - | Production start |
| `shipped_at` | DateTime | Yes | None | No | - | Shipping time |
| `delivered_at` | DateTime | Yes | None | No | - | Delivery time |

**Computed Properties:**
- `balance_due` - `amount - advance_paid - balance_paid`
- `is_fully_paid` - `balance_due <= 0`
- `total_paid` - `advance_paid + balance_paid`

**Strengths:**
- Comprehensive lifecycle timestamp tracking
- Proper decimal handling for money (Numeric(10,2))
- Default advance amount of ₹1000
- Source tracking (website/whatsapp/instagram/dashboard)

**Issues:**

1. **MISSING INDEX on status** (Line 178)
   ```python
   status: Mapped[OrderStatus] = mapped_column(
       Enum(OrderStatus, ...),
       default=OrderStatus.PENDING,
       # MISSING: index=True
   )
   ```

2. **MISSING INDEX on payment_status** (Line 183)

3. **MISSING INDEX on created_at** (Line 313)
   - Frequently sorted by but not indexed

---

## SECTION 2: Order Status State Machine

### OrderStatus Enum (Lines 30-44)

```python
class OrderStatus(str, enum.Enum):
    PENDING = "pending"              # Initial state
    CONFIRMED = "confirmed"          # Payment received
    ADVANCE_RECEIVED = "advance_received"  # Advance paid
    DESIGN_PENDING = "design_pending"      # Awaiting design
    DESIGN_APPROVED = "design_approved"    # Design confirmed
    IN_PRODUCTION = "in_production"        # Manufacturing
    QUALITY_CHECK = "quality_check"        # QC phase
    READY_TO_SHIP = "ready_to_ship"        # Awaiting pickup
    SHIPPED = "shipped"              # In transit
    DELIVERED = "delivered"          # Completed
    CANCELLED = "cancelled"          # Cancelled
    REFUNDED = "refunded"            # Refund issued
```

### State Transition Diagram

```
                    ┌──────────────────────────────────────────┐
                    │              CANCELLED                   │
                    │                  ↑                       │
                    │    (Can cancel from most states)         │
                    └──────────────────────────────────────────┘
                                       ↑
┌──────────┐     ┌───────────┐     ┌───────────────┐     ┌────────────────┐
│ PENDING  │────→│ CONFIRMED │────→│ DESIGN_PENDING│────→│ DESIGN_APPROVED│
└──────────┘     └───────────┘     └───────────────┘     └────────────────┘
     │                                                            │
     │           ┌────────────────────────────────────────────────┘
     │           ↓
     │      ┌───────────────┐     ┌──────────────┐     ┌───────────────┐
     │      │ IN_PRODUCTION │────→│ QUALITY_CHECK│────→│ READY_TO_SHIP │
     │      └───────────────┘     └──────────────┘     └───────────────┘
     │                                                        │
     │                                                        ↓
     │                                   ┌─────────┐     ┌───────────┐
     └───────────────────────────────────│ SHIPPED │────→│ DELIVERED │
                                         └─────────┘     └───────────┘
                                              │                │
                                              ↓                ↓
                                         ┌──────────┐    ┌──────────┐
                                         │CANCELLED │    │ REFUNDED │
                                         └──────────┘    └──────────┘
```

### PaymentStatus Enum (Lines 70-77)

```python
class PaymentStatus(str, enum.Enum):
    PENDING = "pending"        # No payment received
    ADVANCE_PAID = "advance_paid"  # Advance only
    FULLY_PAID = "fully_paid"      # Complete payment
    COD = "cod"                # Cash on delivery
    REFUNDED = "refunded"      # Payment refunded
```

---

## SECTION 3: Payment Model Audit

### File: `/backend/app/models/payment.py` (210 lines)

#### Table Schema: `payments`

| Field | Type | Nullable | Default | Index | FK | Description |
|-------|------|----------|---------|-------|-----|-------------|
| `id` | UUID | No | uuid4() | PK | - | Primary identifier |
| `order_id` | UUID | No | - | Yes | orders.id | FK with CASCADE |
| `amount` | Numeric(10,2) | No | - | No | - | Payment amount |
| `currency` | String(3) | No | "INR" | No | - | Currency code |
| `payment_type` | Enum | No | - | No | - | advance/balance/full/refund |
| `status` | Enum | No | PENDING | No | - | Transaction status |
| `method` | Enum | Yes | None | No | - | UPI/Card/etc |
| `razorpay_payment_id` | String(100) | Yes | None | Yes | - | Razorpay payment ID |
| `razorpay_order_id` | String(100) | Yes | None | Yes | - | Razorpay order ID |
| `razorpay_signature` | String(255) | Yes | None | No | - | Signature for verification |
| `payment_link` | String(500) | Yes | None | No | - | Payment link URL |
| `payment_link_id` | String(100) | Yes | None | No | - | Link ID |
| `bank_reference` | String(100) | Yes | None | No | - | Bank ref for transfers |
| `upi_id` | String(100) | Yes | None | No | - | UPI ID used |
| `gateway_response` | JSONB | Yes | None | No | - | Raw gateway response |
| `error_code` | String(50) | Yes | None | No | - | Error code if failed |
| `error_description` | Text | Yes | None | No | - | Error description |
| `notes` | Text | Yes | None | No | - | Additional notes |
| `created_at` | DateTime | No | now() | No | - | Creation time |
| `verified_at` | DateTime | Yes | None | No | - | Verification time |
| `refunded_at` | DateTime | Yes | None | No | - | Refund time |

### Payment Method Support

| Method | Enum Value | Integration | Notes |
|--------|------------|-------------|-------|
| UPI | `upi` | Razorpay/Direct | Most common in India |
| Card | `card` | Razorpay | Credit/Debit |
| Net Banking | `netbanking` | Razorpay | Bank transfer |
| Wallet | `wallet` | Razorpay | PayTM, etc |
| COD | `cod` | Manual | Cash on delivery |
| Bank Transfer | `bank_transfer` | Manual | NEFT/IMPS |

---

## SECTION 4: Order Service Audit

### File: `/backend/app/services/order_service.py` (512 lines)

#### Core Methods

| Method | Lines | Purpose |
|--------|-------|---------|
| `generate_order_number()` | 30-47 | Creates CC-YYMM-NNNN format |
| `create_order()` | 49-195 | Full order creation |
| `get_order()` | 197-208 | Fetch with relationships |
| `get_order_by_number()` | 210-217 | Fetch by order number |
| `list_orders()` | 219-289 | Paginated list with filters |
| `update_order()` | 291-305 | Update order fields |
| `update_status()` | 307-340 | Status change with timestamps |
| `add_tracking()` | 342-362 | Add tracking & ship |
| `get_order_stats()` | 364-452 | Dashboard statistics |
| `get_orders_for_customer()` | 454-462 | Customer order history |
| `get_order_for_conversation()` | 464-473 | Order linked to conversation |
| `record_payment()` | 475-511 | Record payment transaction |

### Order Number Generation (Lines 30-47)

```python
async def generate_order_number(self) -> str:
    """CC-YYMM-NNNN format - e.g., CC-2512-0001"""
    now = datetime.utcnow()
    prefix = f"CC-{now.strftime('%y%m')}-"

    # Count orders for this month
    result = await self.db.execute(
        select(func.count(Order.id))
        .where(Order.order_number.like(f"{prefix}%"))
    )
    order_count = result.scalar_one() or 0
    new_num = order_count + 1

    return f"{prefix}{new_num:04d}"
```

**Issue: RACE CONDITION** (Lines 40-47)
- Two concurrent order creations could get same number
- No database-level sequence or lock
- Should use `SELECT ... FOR UPDATE` or PostgreSQL sequence

### Price Calculation Logic (Lines 76-116)

```python
# Priority: 1. Explicit subtotal, 2. unit_price * quantity, 3. Card type default
if data.subtotal is not None:
    subtotal = data.subtotal
elif data.unit_price is not None:
    subtotal = data.unit_price * data.quantity
else:
    base_price = get_card_price(data.card_type)
    subtotal = base_price * data.quantity

total = subtotal - discount

# Payment option determines advance
if data.payment_option == "full":
    advance_amount = total
elif data.payment_option == "cod":
    advance_amount = Decimal("0")
else:  # advance
    advance_amount = Decimal("1000")
```

**Strengths:**
- Flexible pricing with multiple input options
- Support for COD, full payment, and advance payment
- Default ₹1000 advance for partial payments

---

## SECTION 5: Payment Service Audit

### File: `/backend/app/services/payment_service.py` (702 lines)

#### Razorpay Integration

**Configuration:**
```python
self._razorpay_client = razorpay.Client(
    auth=(settings.razorpay_key_id, settings.razorpay_key_secret)
)
```

**Order Creation (Lines 43-94):**
```python
async def create_razorpay_order(self, amount: Decimal, order_id: UUID) -> Dict:
    amount_paise = int(amount * 100)  # Convert to paise

    razorpay_order = self.razorpay_client.order.create({
        "amount": amount_paise,
        "currency": "INR",
        "receipt": order.order_number,
        "notes": {
            "order_id": str(order_id),
            "order_number": order.order_number,
            "customer_name": order.shipping_name or "",
            "customer_phone": order.shipping_phone or "",
        },
    })
```

**Signature Verification (Lines 96-121):**
```python
def verify_payment_signature(
    self,
    razorpay_order_id: str,
    razorpay_payment_id: str,
    razorpay_signature: str,
) -> bool:
    try:
        self.razorpay_client.utility.verify_payment_signature({
            "razorpay_order_id": razorpay_order_id,
            "razorpay_payment_id": razorpay_payment_id,
            "razorpay_signature": razorpay_signature,
        })
        return True
    except razorpay.errors.SignatureVerificationError:
        return False
```

**Payment Link Generation (Lines 314-384):**
```python
async def generate_payment_link(
    self,
    order_id: UUID,
    amount: Decimal,
    expire_minutes: int = 60,
) -> Dict:
    payment_link = self.razorpay_client.payment_link.create({
        "amount": amount_paise,
        "currency": "INR",
        "accept_partial": False,
        "notify": {"sms": True, "email": False},
        "reminder_enable": True,
        "expire_by": expire_by,
        "reference_id": order.order_number,
    })
```

**Issue: WEBSITE PAYMENT SKIPS SIGNATURE** (Lines 221-312)
```python
async def record_website_payment(...):
    """
    Skips signature verification since it was already verified by the frontend.
    """
    # No verify_payment_signature call!
```

**Risk:** Frontend verification can be bypassed. Server should always verify.

---

## SECTION 6: WhatsApp Payment Service Audit

### File: `/backend/app/services/whatsapp_payment_service.py` (1307 lines)

**Note:** File flagged for refactoring (1,307 lines - should be split)

#### Product Catalog (Lines 41-72)

```python
PRODUCT_CATALOG = {
    "matte_black_metal": {
        "id": "MATTE_BLACK_001",
        "name": "Matte Black Metal Card",
        "base_price": 2999,
        "card_type": CardType.MATTE_BLACK,
    },
    "glossy_metal": {"base_price": 2999, ...},
    "gold_metal": {"base_price": 4999, ...},
    "rose_gold_metal": {"base_price": 4999, ...},
    "custom_design": {"base_price": 3999, ...},
}
```

#### WhatsApp Payment Flow

```
┌─────────────────────────────────────────────────────────────────┐
│                 1. DASHBOARD ORDER CREATION                     │
│                                                                 │
│  Agent creates order → send_whatsapp_payment = true             │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                2. BUILD PAYMENT MESSAGE                         │
│                                                                 │
│  _build_order_details_payload() creates interactive message:    │
│  - type: "order_details"                                        │
│  - action: "review_and_pay"                                     │
│  - payment_type: "payment_gateway:razorpay"                     │
│  - payment_configuration: config_name from settings             │
│  - total_amount in paise with offset 100                        │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│              3. SEND VIA WHATSAPP CLOUD API                     │
│                                                                 │
│  POST https://graph.facebook.com/v21.0/{phone_id}/messages      │
│  - Authorization: Bearer {whatsapp_token}                       │
│  - Interactive message with payment action                      │
│  - Expiry timestamp (minimum 6 minutes)                         │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│             4. CUSTOMER COMPLETES PAYMENT                       │
│                                                                 │
│  Customer clicks "Review and Pay" → Razorpay checkout           │
│  Pays via UPI/Card → WhatsApp callback                          │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│               5. WEBHOOK PROCESSES RESULT                       │
│                                                                 │
│  process_payment_webhook():                                     │
│  - Find payment by reference_id                                 │
│  - Update payment status (SUCCESS/FAILED)                       │
│  - Update order status (CONFIRMED if success)                   │
│  - Send confirmation message                                    │
└─────────────────────────────────────────────────────────────────┘
```

#### Key Methods

| Method | Lines | Purpose |
|--------|-------|---------|
| `create_payment_order()` | 394-536 | Create order + send WhatsApp payment |
| `send_payment_for_order()` | 916-1039 | Send payment for existing order |
| `send_advance_payment_request()` | 1041-1160 | Send advance payment request |
| `send_balance_payment_request()` | 1162-1289 | Send balance collection request |
| `process_payment_webhook()` | 721-844 | Handle WhatsApp payment callback |
| `resend_payment_message()` | 538-628 | Resend expired payment link |
| `cancel_payment_order()` | 630-719 | Cancel pending payment |

#### Expiry Handling (Lines 102-113)

```python
def get_expiry_timestamp(minutes: int) -> str:
    """WhatsApp requires minimum 300 seconds (5 minutes)."""
    # Ensure minimum 6 minutes even if user requests less
    effective_minutes = max(minutes, 6)
    expiry_seconds = int(time.time()) + (effective_minutes * 60)
    return str(expiry_seconds)
```

**Strengths:**
- Minimum expiry enforcement (6 minutes)
- Retry logic with tenacity (3 attempts, exponential backoff)
- Different message formats for advance/balance/full payments
- Order status message sent on completion

---

## SECTION 7: Order API Audit

### File: `/backend/app/api/admin/orders.py` (527 lines)

#### Endpoint Inventory

| Method | Path | Auth | Status | Issues |
|--------|------|------|--------|--------|
| GET | `/orders` | **NONE** | Active | CRITICAL: No auth |
| GET | `/orders/stats` | **NONE** | Active | CRITICAL: No auth |
| GET | `/orders/{id}` | **NONE** | Active | CRITICAL: No auth |
| GET | `/orders/number/{num}` | **NONE** | Active | CRITICAL: No auth |
| POST | `/orders` | **NONE** | Active | CRITICAL: No auth |
| PATCH | `/orders/{id}` | **NONE** | Active | CRITICAL: No auth |
| PATCH | `/orders/{id}/status` | **NONE** | Active | CRITICAL: No auth |
| PATCH | `/orders/{id}/tracking` | **NONE** | Active | CRITICAL: No auth |
| GET | `/orders/customer/{id}` | **NONE** | Active | CRITICAL: No auth |
| GET | `/orders/conversation/{id}` | **NONE** | Active | CRITICAL: No auth |

### Critical Security Finding

**ALL 10 ORDER ENDPOINTS LACK AUTHENTICATION**

```python
# Line 87-131 - NO AUTH
@router.get("", response_model=OrderListResponse)
async def list_orders(
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=20, ge=1, le=100),
    status: Optional[OrderStatus] = Query(default=None),
    db: AsyncSession = Depends(get_db),
):  # MISSING: current_agent: Agent = Depends(require_agent_or_admin)
```

**Impact:**
- Anyone can list all orders with customer details
- Anyone can create orders (potentially fraudulent)
- Anyone can modify order status
- Complete order data exposure including shipping addresses

### WhatsApp Integration on Order Creation (Lines 206-267)

```python
if data.send_whatsapp_payment and order.customer:
    try:
        whatsapp_service = WhatsAppPaymentService(db)
        await whatsapp_service.send_advance_payment_request(
            order_id=order.id,
            advance_amount=payment_amount,
            product_type=product_type,
            expiry_minutes=1440,  # 24 hours maximum
        )
    except WhatsAppPaymentError as e:
        # Log error but don't fail order creation
        logger.error(...)
```

**Good Practice:** WhatsApp failure doesn't block order creation

### Tracking Update with WhatsApp Notification (Lines 302-404)

```python
if data.status.value == "shipped" and data.tracking_number:
    order = await service.add_tracking(...)

    # Send WhatsApp tracking notification
    try:
        await whatsapp.send_tracking_notification(
            to=customer_phone,
            customer_name=customer_name,
            order_number=order.order_number,
            tracking_number=data.tracking_number,
        )
    except WhatsAppAPIError as template_error:
        if template_error.error_code == 132001:
            # Template not approved, send text message
            await whatsapp.send_text_message(...)
```

**Good Practice:** Fallback to text message if template not approved

---

## SECTION 8: Payment API Audit

### File: `/backend/app/api/admin/payments.py` (294 lines)

#### Endpoint Inventory

| Method | Path | Auth | Status | Issues |
|--------|------|------|--------|--------|
| GET | `/payments/stats` | **NONE** | Active | CRITICAL: No auth |
| GET | `/payments` | **NONE** | Active | CRITICAL: No auth |
| POST | `/payments/create-razorpay-order` | **NONE** | Active | CRITICAL: No auth |
| POST | `/payments/verify` | **NONE** | Active | CRITICAL: No auth |
| POST | `/payments/generate-link` | **NONE** | Active | CRITICAL: No auth |
| GET | `/payments/order/{id}` | **NONE** | Active | CRITICAL: No auth |
| GET | `/payments/{id}` | **NONE** | Active | CRITICAL: No auth |
| POST | `/payments/cod` | **NONE** | Active | CRITICAL: No auth |
| POST | `/payments/bank-transfer` | **NONE** | Active | CRITICAL: No auth |
| POST | `/payments/{id}/refund` | **NONE** | Active | CRITICAL: No auth |

### Critical Security Finding

**ALL 10 PAYMENT ENDPOINTS LACK AUTHENTICATION**

**Severity:** CRITICAL - Payment operations must be authenticated

### Payment Verification Endpoint (Lines 82-116)

```python
@router.post("/verify", response_model=PaymentResponse)
async def verify_and_record_payment(
    data: PaymentVerify,
    order_id: UUID = Query(...),
    amount: Decimal = Query(..., gt=Decimal("0")),
    payment_type: PaymentType = Query(default=PaymentType.ADVANCE),
    db: AsyncSession = Depends(get_db),
):
    """Verify Razorpay payment signature and record the payment."""
    payment = await service.record_payment(
        order_id=order_id,
        amount=amount,
        payment_type=payment_type,
        razorpay_payment_id=data.razorpay_payment_id,
        razorpay_order_id=data.razorpay_order_id,
        razorpay_signature=data.razorpay_signature,
    )
```

**Good:** Signature verification is performed in service layer

### Refund Endpoint (Lines 257-293)

```python
@router.post("/{payment_id}/refund", response_model=PaymentResponse)
async def process_refund(
    payment_id: UUID,
    amount: Optional[Decimal] = Query(default=None, gt=Decimal("0")),
    reason: str = Query(default="Customer request", max_length=500),
    db: AsyncSession = Depends(get_db),
):
    """Process a refund for a payment. Only works for Razorpay payments."""
```

**Issue:** No authentication - anyone could initiate refunds!

---

## SECTION 9: Frontend Orders Page Audit

### File: `/dashboard/src/pages/Orders.tsx` (476 lines)

#### Component Architecture

```
Orders.tsx (476 lines)
├── Stats Bar (5 cards)
│   ├── Total Orders (with revenue)
│   ├── Pending
│   ├── In Production
│   ├── Shipped
│   └── Delivered
├── Filters Bar
│   ├── Search Input
│   └── Status Filter Buttons
├── Orders Table
│   ├── Order (number + service type)
│   ├── Customer (name + phone)
│   ├── Product (card type)
│   ├── Amount
│   ├── Paid
│   ├── Balance
│   ├── Status (badge)
│   ├── Created (relative time)
│   └── Actions (menu)
├── Pagination
├── OrderDetails Sidebar
└── CreateOrderModal
```

#### Data Hooks

```typescript
const { data, isLoading, error } = useOrders(page, backendStatus);
const { data: orderStats } = useOrderStats();
```

**Issues:**

1. **CLIENT-SIDE SEARCH** (Lines 104-114)
   ```typescript
   // API doesn't support search parameter currently
   const filteredOrders = useMemo(() => {
     if (!searchQuery) return orders;
     return orders.filter((order) => ...);
   }, [orders, searchQuery]);
   ```
   - Search happens in browser, not server
   - Inefficient for large order counts

2. **HARDCODED PAGE SIZE** (Lines 425, 428)
   ```typescript
   {totalCount > 20 && (...)}
   Showing {(page - 1) * 20 + 1} to ...
   ```
   - Page size hardcoded to 20

---

## SECTION 10: Card Pricing Reference

### File: `/backend/app/schemas/order.py` (Lines 298-337)

```python
CARD_PRICING = [
    CardPricing(
        card_type=CardType.MATTE_BLACK,
        name="Matte Black Metal Card",
        base_price=Decimal("2999.00"),
    ),
    CardPricing(
        card_type=CardType.GLOSSY,
        name="Glossy Finish Metal Card",
        base_price=Decimal("3499.00"),
    ),
    CardPricing(
        card_type=CardType.GOLD,
        name="Gold Metal Card",
        base_price=Decimal("4999.00"),
    ),
    CardPricing(
        card_type=CardType.ROSE_GOLD,
        name="Rose Gold Metal Card",
        base_price=Decimal("5999.00"),
    ),
    CardPricing(
        card_type=CardType.CUSTOM,
        name="Custom Design Card",
        base_price=Decimal("2999.00"),
        description="+₹200-500 for complex designs",
    ),
]
```

**Note:** Pricing in WhatsApp service (Lines 41-72) differs slightly from schema. Should be centralized.

---

## Security Vulnerability Summary

### CRITICAL (P0)

| ID | Issue | Location | CVSS |
|----|-------|----------|------|
| CVE-P5-001 | Unauthenticated order list | orders.py:87 | 9.1 |
| CVE-P5-002 | Unauthenticated order creation | orders.py:177 | 9.1 |
| CVE-P5-003 | Unauthenticated order modification | orders.py:277 | 9.1 |
| CVE-P5-004 | Unauthenticated payment operations | payments.py:all | 9.5 |
| CVE-P5-005 | Unauthenticated refund initiation | payments.py:257 | 9.5 |

### HIGH (P1)

| ID | Issue | Location | CVSS |
|----|-------|----------|------|
| CVE-P5-006 | Order number race condition | order_service.py:40-47 | 6.5 |
| CVE-P5-007 | Website payment skips signature | payment_service.py:221 | 7.5 |
| CVE-P5-008 | Missing order indexes | order.py:178,183,313 | 5.5 |

### MEDIUM (P2)

| ID | Issue | Location | Impact |
|----|-------|----------|--------|
| CVE-P5-009 | Large service file | whatsapp_payment_service.py | Maintainability |
| CVE-P5-010 | Client-side search | Orders.tsx:104 | Performance |
| CVE-P5-011 | Pricing inconsistency | schema vs whatsapp_service | Data integrity |

### LOW (P3)

| ID | Issue | Location | Impact |
|----|-------|----------|--------|
| CVE-P5-012 | Hardcoded page size | Orders.tsx:425 | UX |
| CVE-P5-013 | No payment stats page | Frontend | Functionality |

---

## Payment Flow Documentation

### 1. Razorpay Checkout Flow

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│   Frontend  │────→│   Backend   │────→│  Razorpay   │
│             │     │             │     │             │
│ 1. Click    │     │ 2. Create   │     │ 3. Return   │
│    Pay      │     │    Order    │     │    Order ID │
└─────────────┘     └─────────────┘     └─────────────┘
       │                                       │
       │←──────────────────────────────────────┘
       │
       ▼
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│  Razorpay   │────→│   Backend   │────→│  Database   │
│  Checkout   │     │             │     │             │
│             │     │ 4. Verify   │     │ 5. Record   │
│  Payment    │     │    Sig      │     │    Payment  │
└─────────────┘     └─────────────┘     └─────────────┘
```

### 2. WhatsApp Payment Flow

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│  Dashboard  │────→│   Backend   │────→│  WhatsApp   │
│             │     │             │     │   Cloud     │
│ 1. Create   │     │ 2. Build    │     │ 3. Send     │
│    Order    │     │    Payload  │     │    Message  │
└─────────────┘     └─────────────┘     └─────────────┘
                                               │
                                               ▼
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│   Backend   │←────│  WhatsApp   │←────│  Customer   │
│             │     │   Webhook   │     │             │
│ 6. Update   │     │ 5. Payment  │     │ 4. Review   │
│    Order    │     │    Status   │     │    & Pay    │
└─────────────┘     └─────────────┘     └─────────────┘
```

### 3. Manual Payment Flow

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│  Customer   │────→│   Agent     │────→│  Dashboard  │
│             │     │             │     │             │
│ 1. Pays via │     │ 2. Verify   │     │ 3. Record   │
│    UPI/Bank │     │    Receipt  │     │    Payment  │
└─────────────┘     └─────────────┘     └─────────────┘
```

---

## Remediation Priority Matrix

### Immediate (This Week)

| Priority | Issue | Action |
|----------|-------|--------|
| P0-1 | Unauthenticated order endpoints | Add `Depends(require_agent_or_admin)` to all order endpoints |
| P0-2 | Unauthenticated payment endpoints | Add authentication to all payment endpoints |
| P0-3 | Unauthenticated refund endpoint | Require admin role for refunds |
| P1-1 | Website payment signature skip | Always verify signature server-side |

### Short-term (2 Weeks)

| Priority | Issue | Action |
|----------|-------|--------|
| P1-2 | Order number race condition | Use PostgreSQL sequence or `SELECT FOR UPDATE` |
| P1-3 | Missing indexes | Add indexes via Alembic migration |
| P2-1 | Client-side search | Implement server-side search in API |

### Medium-term (1 Month)

| Priority | Issue | Action |
|----------|-------|--------|
| P2-2 | Large WhatsApp service | Split into smaller modules |
| P2-3 | Pricing inconsistency | Centralize pricing configuration |
| P3-1 | Payments dashboard page | Create dedicated payments page |

---

## Conclusion

The Order & Payment System demonstrates **strong payment integration architecture** with Razorpay and WhatsApp Pay, proper currency handling (paise conversion), and comprehensive order lifecycle management. However, **critical security vulnerabilities** exist in all API endpoints which lack any form of authentication, exposing sensitive order and payment data.

### Key Strengths:
1. Proper Razorpay signature verification in service layer
2. Comprehensive order status tracking with timestamps
3. Multiple payment method support (UPI, Card, COD, Bank Transfer)
4. WhatsApp payment integration with retry logic
5. Lead score integration on order/payment events
6. Proper decimal handling for currency

### Critical Gaps:
1. **ALL 20 API endpoints lack authentication** - immediate fix required
2. **Refund endpoint has no authorization** - critical financial risk
3. **Order number generation has race condition**
4. **Website payments skip signature verification**
5. **WhatsApp payment service needs refactoring** (1,307 lines)

The system is **NOT PRODUCTION-READY** without addressing the P0 authentication vulnerabilities. Payment endpoints without authentication pose severe financial and compliance risks.

---

**Audit Completed:** December 8, 2025
**Next Phase:** Phase 6 - AI Services & Anthropic Integration
**Recommended Review:** Security team and finance must review P0 findings immediately

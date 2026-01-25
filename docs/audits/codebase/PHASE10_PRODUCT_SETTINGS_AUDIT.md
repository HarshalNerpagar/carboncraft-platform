# CarbonCraft CISS Phase 10: Product & Settings Management Audit

**Audit Date:** December 8, 2025
**Auditor:** Claude Opus 4.5
**Scope:** Product catalog management, Settings system (CRITICAL), Agent management

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Product Model](#2-product-model)
3. [Product Service](#3-product-service)
4. [Product API](#4-product-api)
5. [Settings System (CRITICAL)](#5-settings-system-critical)
6. [Frontend - Products Page](#6-frontend---products-page)
7. [Frontend - Settings Page](#7-frontend---settings-page)
8. [Frontend - Agents Page](#8-frontend---agents-page)
9. [Integration Points](#9-integration-points)
10. [Configuration Analysis](#10-configuration-analysis)
11. [Security Analysis](#11-security-analysis)
12. [Recommendations](#12-recommendations)

---

## 1. Executive Summary

### Key Findings

| Component | Status | Issues |
|-----------|--------|--------|
| Product Model | **WORKING** | Complete implementation |
| Product Service | **WORKING** | Full CRUD operations |
| Product API (Admin) | **WORKING** | All endpoints functional |
| Product API (Website) | **WORKING** | Laravel-compatible responses |
| **Settings API** | **MISSING** | No backend API exists |
| **Settings Page** | **HARDCODED** | Uses mock data, changes don't persist |
| Agents Page | **WORKING** | Full CRUD with auth API |

### Critical Issue: Settings System

**The Settings page displays hardcoded mock data.** There is:
- NO `/admin/settings` API endpoint
- NO Settings database model
- NO Settings service layer
- NO persistence of any changes made in the UI

**Impact:** All settings visible on the Settings page are non-functional:
- AI enable/disable toggle - does nothing
- Auto-reply toggle - does nothing
- AI model selection - does nothing
- "Save Changes" button - does nothing
- All API key displays - hardcoded values

---

## 2. Product Model

**File:** `/opt/carboncraft/backend/app/models/product.py` (245 lines)

### 2.1 Table Definition

```python
__tablename__ = "products"
```

### 2.2 Field Inventory

| Field | Type | Nullable | Default | Index | Description |
|-------|------|----------|---------|-------|-------------|
| `id` | UUID | No | uuid4() | PK | Primary key |
| `sku` | String(50) | No | - | Unique | Stock Keeping Unit |
| `name` | String(200) | No | - | - | Internal product name |
| `display_name` | String(200) | Yes | - | - | Customer-facing name |
| `base_price` | Numeric(10,2) | No | - | - | Price before discount |
| `discount_percentage` | Integer | No | 0 | - | 0-100 discount |
| `final_price` | Numeric(10,2) | No | - | - | Price after discount |
| `compare_at_price` | Numeric(10,2) | Yes | - | - | Original/MRP price |
| `description` | Text | Yes | - | - | Full description |
| `short_description` | String(500) | Yes | - | - | Brief description |
| `category` | String(50) | No | "metal_card" | - | Product category |
| `card_type` | String(50) | Yes | - | - | Card type identifier |
| `has_nfc` | Boolean | No | False | - | NFC capability |
| `features` | JSONB | Yes | [] | - | List of features |
| `specifications` | JSONB | Yes | {} | - | Technical specs |
| `main_image` | String(500) | Yes | - | - | Main image URL |
| `variant_images` | JSONB | Yes | [] | - | Additional images |
| `thumbnail` | String(500) | Yes | - | - | Thumbnail URL |
| `stock` | Integer | No | 100 | - | Current stock |
| `low_stock_threshold` | Integer | No | 10 | - | Alert threshold |
| `track_inventory` | Boolean | No | True | - | Enable tracking |
| `is_active` | Boolean | No | True | - | Available for sale |
| `is_featured` | Boolean | No | False | - | Homepage featured |
| `display_order` | Integer | No | 0 | - | Sort order |
| `slug` | String(200) | Yes | - | Unique | URL identifier |
| `meta_title` | String(200) | Yes | - | - | SEO title |
| `meta_description` | Text | Yes | - | - | SEO description |
| `created_at` | DateTime | No | now() | - | Creation timestamp |
| `updated_at` | DateTime | No | now() | - | Last update |

### 2.3 Product Category Enum

```python
class ProductCategory(str, enum.Enum):
    METAL_CARD = "metal_card"
    NFC_CARD = "nfc_card"
    CUSTOM_DESIGN = "custom_design"
    ACCESSORY = "accessory"
```

### 2.4 Card Type Enum (from Order model)

```python
class CardType(str, enum.Enum):
    # Original types
    MATTE_BLACK = "matte_black"
    GLOSSY = "glossy"
    GOLD = "gold"
    ROSE_GOLD = "rose_gold"
    CUSTOM = "custom"

    # Extended types
    AMERICAN_EXPRESS = "american_express"
    WEBSITE_DESIGN = "website_design"
    CUSTOM_DESIGN = "custom_design"
```

### 2.5 Service Type Enum (from Order model)

```python
class ServiceType(str, enum.Enum):
    DIY = "diy"           # Customer transfers chip
    FULL_SERVICE = "full_service"  # CarbonCraft handles all
```

### 2.6 Relationships

```python
orders: Mapped[List["Order"]] = relationship("Order", back_populates="product")
order_items: Mapped[List["OrderItem"]] = relationship("OrderItem", back_populates="product")
```

### 2.7 Computed Properties

```python
@property
def is_low_stock(self) -> bool:
    return self.stock <= self.low_stock_threshold

@property
def is_out_of_stock(self) -> bool:
    return self.stock <= 0
```

---

## 3. Product Service

**File:** `/opt/carboncraft/backend/app/services/product_service.py` (326 lines)

### 3.1 Service Methods

| Method | Purpose | Parameters |
|--------|---------|------------|
| `list_products()` | Get filtered list | category, has_nfc, is_active, search, is_featured |
| `get_product()` | Get by UUID | product_id |
| `get_product_by_sku()` | Get by SKU | sku |
| `get_product_by_slug()` | Get by URL slug | slug |
| `create_product()` | Create new | ProductCreate data |
| `update_product()` | Update existing | product_id, ProductUpdate data |
| `update_stock()` | Adjust stock | product_id, quantity_change (+/-) |
| `deactivate_product()` | Soft delete | product_id |
| `seed_default_products()` | Seed catalog | - |
| `get_low_stock_products()` | Alert query | - |

### 3.2 List Products Filtering

```python
async def list_products(
    self,
    category: Optional[str] = None,
    has_nfc: Optional[bool] = None,
    is_active: Optional[bool] = True,  # Default: active only
    search: Optional[str] = None,
    is_featured: Optional[bool] = None,
) -> List[Product]:
```

**Search Fields:**
- `name`
- `sku`
- `description`
- `display_name`

**Sort Order:** `display_order ASC, name ASC`

### 3.3 Slug Generation

```python
# Auto-generate slug from name if not provided
slug = data.name.lower().replace(" ", "-").replace("_", "-")
# Ensure uniqueness by appending UUID if exists
if existing:
    slug = f"{slug}-{uuid.uuid4().hex[:6]}"
```

### 3.4 Default Products Seeding

The service includes seed data for 5 default products:

| SKU | Name | Base Price | Final Price | Category |
|-----|------|------------|-------------|----------|
| CC-MATTE-BLK | Matte Black Metal | 3999 | 2999 | metal_card |
| CC-GLOSSY | Glossy Finish | 4499 | 3499 | metal_card |
| CC-GOLD | Gold Metal | 5999 | 4999 | metal_card |
| CC-ROSE-GOLD | Rose Gold Metal | 6999 | 5999 | metal_card |
| CC-NFC-TAP | NFC Tap-to-Pay | 8999 | 7999 | nfc_card |

---

## 4. Product API

### 4.1 Admin API Endpoints

**File:** `/opt/carboncraft/backend/app/api/admin/products.py` (402 lines)

| Method | Path | Purpose | Auth |
|--------|------|---------|------|
| GET | `/admin/products` | List products | Required |
| GET | `/admin/products/summary` | Simplified list | Required |
| GET | `/admin/products/low-stock` | Low stock alert | Required |
| GET | `/admin/products/{id}` | Get by ID | Required |
| POST | `/admin/products` | Create product | Required |
| PUT | `/admin/products/{id}` | Update product | Required |
| PATCH | `/admin/products/{id}/stock` | Update stock | Required |
| DELETE | `/admin/products/{id}` | Deactivate (soft) | Required |
| POST | `/admin/products/seed` | Seed defaults | Required |

### 4.2 Website API Endpoints

**File:** `/opt/carboncraft/backend/app/api/website/products.py` (187 lines)

**Purpose:** Maintain backwards compatibility with Laravel frontend.

| Method | Path | Purpose | Auth |
|--------|------|---------|------|
| GET | `/api/v1/products` | List active products | API Key |
| GET | `/api/v1/products/featured` | Featured products | API Key |
| GET | `/api/v1/products/{id}` | Get product | API Key |

**Laravel Response Format:**

```python
class WebsiteProductResponse(BaseModel):
    _id: Optional[str] = None  # MongoDB compatibility
    id: str
    sku: str
    name: str
    price: float  # base_price
    discount_p: int  # discount_percentage
    final_price: float
    images: ProductImageResponse
    # ... other fields
```

### 4.3 Authentication Status

| Endpoint Category | Authentication | Notes |
|-------------------|----------------|-------|
| Admin Products | JWT Required | Via `get_current_agent` |
| Website Products | API Key | Via `X-API-Key` header |

**Issue:** No explicit role check on admin product endpoints. Any authenticated agent can create/edit/delete products.

---

## 5. Settings System (CRITICAL)

### 5.1 Backend Investigation Results

**Settings API:** **DOES NOT EXIST**

Searched locations:
- `/backend/app/api/settings.py` - Not found
- `/backend/app/api/admin/settings.py` - Not found
- All router registrations in `__init__.py` - No settings router

**Settings Model:** **DOES NOT EXIST**
- No database table for settings
- No model class for settings

**Settings Service:** **DOES NOT EXIST**
- No service layer for settings management

### 5.2 Current Configuration Method

All configuration is done via environment variables in `/backend/app/core/config.py` (469 lines):

```python
class Settings(BaseSettings):
    # Environment
    environment: str = "development"

    # Database
    database_url: str = ""

    # WhatsApp
    whatsapp_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_verify_token: str = ""
    whatsapp_business_account_id: str = ""

    # AI APIs
    sarvam_api_key: str = ""
    claude_api_key: str = ""

    # Application
    secret_key: str = ""
    allowed_origins: str = ""

    # Razorpay
    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""

    # WhatsApp Payments
    whatsapp_payment_config_name: str = ""
    whatsapp_razorpay_account_id: str = ""
```

**Key Points:**
- Settings loaded from `.env` file at startup
- Validated using Pydantic
- Cannot be changed at runtime
- Requires application restart for changes

### 5.3 What Settings Should Be Manageable

| Category | Settings | Current State |
|----------|----------|---------------|
| **AI** | Enable/disable, model selection, temperature | Hardcoded in service |
| **WhatsApp** | Credentials, default messages | Env vars only |
| **Payments** | Gateway config, advance amount | Env vars only |
| **Orders** | Number prefix, processing time | Hardcoded |
| **Notifications** | Email/WhatsApp alerts | Not implemented |
| **Pricing** | Base prices, discounts | In Product model |

### 5.4 Gap Analysis

**Frontend expects:**
- AI enable/disable toggle
- Auto-reply mode toggle
- AI model selection
- API key management
- Notification preferences
- Save functionality

**Backend provides:**
- Nothing

**Impact:**
- Settings changes are not persisted
- "Save Changes" button does nothing
- Users may believe they've configured settings when they haven't

---

## 6. Frontend - Products Page

**File:** `/opt/carboncraft/dashboard/src/pages/Products/index.tsx` (316 lines)

### 6.1 Features

| Feature | Status | Notes |
|---------|--------|-------|
| Product grid view | Working | Responsive grid layout |
| Search | Working | Client-side filtering |
| Low stock alert | Working | Yellow banner for stock < 10 |
| Create product | Working | Modal form |
| Edit product | Working | Pre-filled modal |
| Delete product | Working | Soft delete (deactivate) |
| Stock adjustment | Working | +/- buttons |
| Featured badge | Working | Visual indicator |
| NFC badge | Working | Purple badge |
| Inactive state | Working | Grayed out appearance |

### 6.2 Product Card Display

```
┌──────────────────────────┐
│ [Product Image]          │
│ [Featured] [Inactive]    │
├──────────────────────────┤
│ Product Name        [NFC]│
│ Card Type                │
│                          │
│ ₹2,999 DIY / ₹3,499 Full │
│                          │
│ Stock: 100  [-] [+]      │
├──────────────────────────┤
│ [Edit]            [Del]  │
└──────────────────────────┘
```

### 6.3 ProductModal Form Fields

| Field | Type | Required | Notes |
|-------|------|----------|-------|
| Name | Text | Yes | Auto-generates slug |
| Slug | Text | Yes | URL identifier |
| Card Type | Select | Yes | 5 options |
| Base Price | Number | Yes | - |
| DIY Price | Number | Yes | - |
| Full Service Price | Number | Yes | - |
| Stock | Number | No | Default 100 |
| Display Order | Number | No | Default 0 |
| Active | Checkbox | No | Default true |
| Featured | Checkbox | No | Default false |
| Has NFC | Checkbox | No | Default false |
| Image URL | URL | No | - |
| Description | Textarea | No | - |
| Features | Textarea | No | One per line |

### 6.4 API Integration

```typescript
// hooks/useProducts.ts
export function useProducts(page = 1, activeOnly = true) {
  return useQuery({
    queryKey: ['products', page, activeOnly],
    queryFn: () => api.getProducts(page, activeOnly),
    staleTime: 60000, // 1 minute cache
  });
}
```

**API Endpoints Used:**
- `GET /admin/products` - List products
- `GET /admin/products/{id}` - Get single product
- `POST /admin/products` - Create product
- `PUT /admin/products/{id}` - Update product

---

## 7. Frontend - Settings Page

**File:** `/opt/carboncraft/dashboard/src/pages/Settings.tsx` (193 lines)

### 7.1 CRITICAL: All Data is Hardcoded

**No API calls are made.** The page uses local React state:

```typescript
const [aiEnabled, setAiEnabled] = useState(true);
const [autoReply, setAutoReply] = useState(true);
```

**These values are not loaded from any backend.**

### 7.2 Hardcoded Values Identified

| Setting | Hardcoded Value | Location |
|---------|-----------------|----------|
| Phone Number ID | `557483477449028` | Line 94-95 |
| Webhook URL | `https://your-domain.com/api/v1/webhooks/whatsapp` | Line 103-104 |
| Sarvam API Key | `sk_ijema2t4_****` | Line 127 |
| WhatsApp Token | `EAAIo0kyGbwM****` | Line 137 |
| Claude API Key | `Not configured` | Line 147 |
| AI Enabled | `true` (useState) | Line 7 |
| Auto Reply | `true` (useState) | Line 8 |

### 7.3 UI Sections (Non-Functional)

**1. AI Assistant Section:**
- Enable AI Responses toggle - **does nothing**
- Auto-Reply Mode toggle - **does nothing**
- AI Model dropdown - **does nothing**

**2. WhatsApp Integration Section:**
- Phone Number ID display - **hardcoded**
- Connected status badge - **hardcoded**
- Webhook URL display - **hardcoded**

**3. API Keys Section:**
- Sarvam API Key - **hardcoded, masked**
- WhatsApp Token - **hardcoded, masked**
- Claude API Key - **hardcoded as "Not configured"**
- "Add Key" button - **does nothing**

**4. Notifications Section:**
- New lead notifications checkbox - **does nothing**
- Order status updates checkbox - **does nothing**
- AI escalation alerts checkbox - **does nothing**

**5. Save Button:**
```typescript
<Button>Save Changes</Button>
```
**Has no onClick handler - does absolutely nothing.**

### 7.4 What Users Experience

1. User navigates to Settings page
2. Sees toggles, dropdowns, checkboxes
3. Makes changes (e.g., disables AI)
4. Clicks "Save Changes"
5. **Nothing happens** - no API call, no feedback
6. User refreshes page
7. **All changes are lost** - defaults restored
8. User believes settings are saved (they're not)

---

## 8. Frontend - Agents Page

**File:** `/opt/carboncraft/dashboard/src/pages/Agents.tsx` (566 lines)

### 8.1 Features - All Working

| Feature | Status | API Endpoint |
|---------|--------|--------------|
| List agents | Working | `GET /auth/agents` |
| Create agent | Working | `POST /auth/agents` |
| Edit agent | Working | `PATCH /auth/agents/{id}` |
| Activate/Deactivate | Working | `PATCH /auth/agents/{id}` |
| Reset password | Working | `POST /auth/agents/{id}/reset-password` |
| Online status | Working | Real-time indicator |
| Role management | Working | Admin, Agent, Viewer |
| Stats display | Working | Conversations, messages, response time |

### 8.2 Agent Table Columns

| Column | Content |
|--------|---------|
| Agent | Avatar, name, email |
| Role | Admin/Agent/Viewer badge |
| Status | Online/Offline/Inactive indicator |
| Stats | Conversations handled, messages sent, avg response time |
| Last Login | Formatted date/time |
| Actions | Edit, Reset Password, Toggle Active |

### 8.3 Role Colors

```typescript
const roleColors = {
  admin: 'bg-purple-100 text-purple-700',
  agent: 'bg-blue-100 text-blue-700',
  viewer: 'bg-gray-100 text-gray-700',
};
```

### 8.4 Agent Form Fields

**Create Agent:**
- Name (required)
- Email (required)
- Password (required, min 6 chars)
- Role (dropdown: Admin, Agent, Viewer)
- Phone (optional)

**Edit Agent:**
- Name
- Role
- Phone

**Reset Password:**
- New Password (min 6 chars)
- Confirm Password

---

## 9. Integration Points

### 9.1 Product-Order Integration

**Order Creation (orders.py:177-274):**
```python
@router.post("", response_model=OrderResponse)
async def create_order(data: OrderCreate, ...):
    # Order links to product via:
    # - card_type (enum)
    # - card_design (string - product name)
    # - product_id (optional FK)
```

**Price Flow:**
1. Frontend selects product
2. `card_type` and pricing sent in order creation
3. Order stores `subtotal`, `discount`, `amount`
4. Product prices are copied at order time (snapshot)

**WhatsApp Payment Service:**
```python
PRODUCT_CATALOG = {
    "matte_black_metal": {"base_price": 2999, ...},
    "gold_metal": {"base_price": 4999, ...},
}
```
**Issue:** This duplicates pricing from the Product model.

### 9.2 Settings Integration (Missing)

**Where Settings Would Be Used:**

| Service | Expected Setting | Current State |
|---------|------------------|---------------|
| `ai_service.py` | ai_enabled, model_selection | Hardcoded |
| `whatsapp_client.py` | token, phone_id | Env vars |
| `payment_service.py` | razorpay keys | Env vars |
| `order_service.py` | advance_amount | Hardcoded (1000) |

---

## 10. Configuration Analysis

### 10.1 Current Configuration Sources

| Source | Count | Runtime Changeable |
|--------|-------|-------------------|
| Environment Variables (.env) | ~25 | No (restart required) |
| Hardcoded Values | ~50+ | No (code change required) |
| Database (Products) | ~5 products | Yes |
| **Settings UI** | **0** | **N/A (not implemented)** |

### 10.2 Environment Variables List

```python
# Core
DATABASE_URL
SECRET_KEY
ENVIRONMENT
DEBUG
ALLOWED_ORIGINS
LOG_LEVEL

# WhatsApp
WHATSAPP_TOKEN
WHATSAPP_PHONE_NUMBER_ID
WHATSAPP_VERIFY_TOKEN
WHATSAPP_BUSINESS_ACCOUNT_ID

# AI
SARVAM_API_KEY
CLAUDE_API_KEY
ANTHROPIC_API_KEY

# Payments
RAZORPAY_KEY_ID
RAZORPAY_KEY_SECRET
WHATSAPP_PAYMENT_CONFIG_NAME
WHATSAPP_RAZORPAY_ACCOUNT_ID

# Other
REDIS_URL
WEBSITE_API_KEY
RATE_LIMIT_PER_MINUTE
```

### 10.3 Hardcoded Values Found

| Location | Value | Should Be Setting |
|----------|-------|-------------------|
| `order.py:213` | `advance_amount = 1000.00` | Yes |
| `order.py:264` | `courier = "Delhivery"` | Yes |
| `whatsapp_payment_service.py:77-113` | PRODUCT_CATALOG prices | Yes |
| `Settings.tsx:94` | Phone Number ID | Yes (display) |
| `ai_service.py` | Model configuration | Yes |

---

## 11. Security Analysis

### 11.1 Product API Security

| Check | Status | Notes |
|-------|--------|-------|
| Authentication | **PASS** | JWT required |
| Role-based access | **MISSING** | Any agent can CRUD products |
| Input validation | **PASS** | Pydantic schemas |
| SKU uniqueness | **PASS** | Checked on create |
| Price validation | **PASS** | Non-negative required |

### 11.2 Settings Security

**N/A - Settings API doesn't exist.**

If implemented, should have:
- Admin-only access
- Secrets never returned in API
- Audit logging for changes
- Encrypted storage for sensitive values

### 11.3 Agent API Security

| Check | Status | Notes |
|-------|--------|-------|
| Authentication | **PASS** | JWT required |
| Admin-only create | **PASS** | `require_admin` decorator |
| Admin-only update | **PASS** | `require_admin` decorator |
| Password hashing | **PASS** | bcrypt via auth_service |
| Self-modification | **PASS** | Agents can change own password |

---

## 12. Recommendations

### 12.1 Critical Priority (Settings System)

**1. Implement Settings Backend:**

Create:
- `models/settings.py` - Settings model (key-value or structured)
- `services/settings_service.py` - CRUD operations
- `api/admin/settings.py` - API endpoints
- `schemas/settings.py` - Pydantic schemas

**Suggested Settings Structure:**
```python
class Setting(Base):
    __tablename__ = "settings"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    value: Mapped[str] = mapped_column(Text)  # JSON encoded
    category: Mapped[str] = mapped_column(String(50))  # ai, whatsapp, orders
    is_secret: Mapped[bool] = mapped_column(default=False)
    updated_at: Mapped[datetime] = mapped_column()
    updated_by: Mapped[UUID] = mapped_column(ForeignKey("agents.id"))
```

**2. Update Settings Frontend:**
- Add API calls to load settings
- Implement save functionality
- Add loading states
- Add success/error feedback
- Remove hardcoded values

### 12.2 High Priority

**3. Add Role Check to Product API:**
```python
# Only admins should create/edit/delete products
@router.post("", ...)
async def create_product(
    data: ProductCreate,
    admin: Agent = Depends(require_admin),  # Add this
    db: AsyncSession = Depends(get_db),
):
```

**4. Unify Product Pricing:**
- Remove duplicate PRODUCT_CATALOG in whatsapp_payment_service.py
- Use database products for all pricing lookups
- Create pricing service for centralized logic

### 12.3 Medium Priority

**5. Add Settings Audit Log:**
```python
class SettingsAuditLog(Base):
    __tablename__ = "settings_audit_log"

    setting_key: Mapped[str]
    old_value: Mapped[str]
    new_value: Mapped[str]
    changed_by: Mapped[UUID]
    changed_at: Mapped[datetime]
```

**6. Implement Settings Categories:**
- General (company info)
- WhatsApp (connection, templates)
- AI (model, behavior)
- Payments (gateway, defaults)
- Orders (workflow, defaults)
- Notifications (channels, triggers)

**7. Add Product Images Upload:**
- Current implementation uses URL input only
- Add direct file upload capability
- Store in `/uploads/products/`

### 12.4 Low Priority

**8. Add Settings Import/Export:**
- Export settings to JSON
- Import settings from backup
- Useful for environment sync

**9. Add Product Categories Management:**
- Currently hardcoded enum
- Allow admin to add categories

**10. Add Settings Validation:**
- Validate WhatsApp token by making test API call
- Validate Razorpay keys
- Show connection status indicators

---

## Appendix A: API Endpoint Summary

### Product API (Admin)

| Method | Endpoint | Auth | Role |
|--------|----------|------|------|
| GET | `/admin/products` | JWT | Any |
| GET | `/admin/products/summary` | JWT | Any |
| GET | `/admin/products/low-stock` | JWT | Any |
| GET | `/admin/products/{id}` | JWT | Any |
| POST | `/admin/products` | JWT | Any (should be Admin) |
| PUT | `/admin/products/{id}` | JWT | Any (should be Admin) |
| PATCH | `/admin/products/{id}/stock` | JWT | Any |
| DELETE | `/admin/products/{id}` | JWT | Any (should be Admin) |
| POST | `/admin/products/seed` | JWT | Any |

### Product API (Website)

| Method | Endpoint | Auth | Role |
|--------|----------|------|------|
| GET | `/api/v1/products` | API Key | - |
| GET | `/api/v1/products/featured` | API Key | - |
| GET | `/api/v1/products/{id}` | API Key | - |

### Settings API (Missing)

| Method | Endpoint | Auth | Role | Status |
|--------|----------|------|------|--------|
| GET | `/admin/settings` | JWT | Admin | **NOT IMPLEMENTED** |
| GET | `/admin/settings/{key}` | JWT | Admin | **NOT IMPLEMENTED** |
| PUT | `/admin/settings/{key}` | JWT | Admin | **NOT IMPLEMENTED** |
| PUT | `/admin/settings/bulk` | JWT | Admin | **NOT IMPLEMENTED** |

### Agent API

| Method | Endpoint | Auth | Role |
|--------|----------|------|------|
| GET | `/admin/auth/agents` | JWT | Any (active filter) |
| POST | `/admin/auth/agents` | JWT | Admin |
| GET | `/admin/auth/agents/{id}` | JWT | Admin |
| PATCH | `/admin/auth/agents/{id}` | JWT | Admin |
| POST | `/admin/auth/agents/{id}/reset-password` | JWT | Admin |

---

## Appendix B: Frontend File Summary

| File | Lines | API Connected | Mock Data | Status |
|------|-------|---------------|-----------|--------|
| `Products/index.tsx` | 316 | Yes | No | Working |
| `Products/components/ProductModal.tsx` | 325 | Yes | No | Working |
| `Settings.tsx` | 193 | **No** | **Yes** | **Broken** |
| `Agents.tsx` | 566 | Yes | No | Working |

---

## Appendix C: Mock Data in Settings.tsx

**Lines 7-8 (State):**
```typescript
const [aiEnabled, setAiEnabled] = useState(true);
const [autoReply, setAutoReply] = useState(true);
```

**Lines 94-97 (WhatsApp Phone ID):**
```tsx
<code className="flex-1 px-3 py-2 bg-gray-100 rounded-lg text-sm font-mono">
  557483477449028
</code>
```

**Lines 103-105 (Webhook URL):**
```tsx
<code className="block px-3 py-2 bg-gray-100 rounded-lg text-sm font-mono break-all">
  https://your-domain.com/api/v1/webhooks/whatsapp
</code>
```

**Lines 127 (Sarvam Key):**
```tsx
<code className="text-xs text-gray-500">sk_ijema2t4_****</code>
```

**Lines 137 (WhatsApp Token):**
```tsx
<code className="text-xs text-gray-500">EAAIo0kyGbwM****</code>
```

---

## Appendix D: Issues Found

| # | Severity | Location | Description |
|---|----------|----------|-------------|
| 1 | **CRITICAL** | Backend | Settings API does not exist |
| 2 | **CRITICAL** | Settings.tsx | All settings are hardcoded mock data |
| 3 | **CRITICAL** | Settings.tsx | Save button has no functionality |
| 4 | **HIGH** | admin/products.py | No role check - any agent can CRUD |
| 5 | **MEDIUM** | whatsapp_payment_service.py | Duplicate product pricing |
| 6 | **MEDIUM** | order.py:213 | Hardcoded advance amount (1000) |
| 7 | **LOW** | Products Page | No image upload - URL only |
| 8 | **LOW** | Products Page | No pagination support |

---

**End of Phase 10 Audit Report**

*Generated by Claude Opus 4.5 on December 8, 2025*

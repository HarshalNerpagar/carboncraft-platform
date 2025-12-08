# CarbonCraft CISS - Phase 4: Customer Management (CRM) Audit

**Audit Date:** December 8, 2025
**Auditor:** Claude (AI Security Auditor)
**Scope:** Customer model, lead scoring, CRM functionality, customer lifecycle management
**Classification:** COMPREHENSIVE SECURITY & ARCHITECTURE AUDIT

---

## Executive Summary

The Customer Management system is a sophisticated CRM component with an advanced lead scoring engine. This audit reveals a **well-designed scoring algorithm** with comprehensive pattern matching, but identifies **critical authentication gaps** and **incomplete feature implementation** in the API layer.

### Overall Assessment: 74/100

| Category | Score | Status |
|----------|-------|--------|
| Data Model Design | 92/100 | Excellent |
| Lead Scoring Algorithm | 90/100 | Excellent |
| API Security | 55/100 | Critical Issues |
| API Completeness | 60/100 | Incomplete |
| Phone Normalization | 85/100 | Good |
| Frontend Implementation | 72/100 | Good |
| Score History & Alerts | 88/100 | Good |

---

## SECTION 1: Customer Model Audit

### File: `/backend/app/models/customer.py` (267 lines)

#### Table Schema: `customers`

| Field | Type | Nullable | Default | Index | Unique | Description |
|-------|------|----------|---------|-------|--------|-------------|
| `id` | UUID | No | uuid4() | PK | Yes | Primary identifier |
| `phone` | String(15) | No | - | Yes | Yes | Indian phone number |
| `name` | String(100) | Yes | None | No | No | Customer name |
| `email` | String(255) | Yes | None | No | No | Email address |
| `lead_status` | Enum | No | NEW_LEAD | No | No | Sales funnel stage |
| `lead_score` | Integer | No | 0 | Yes | No | Score 0-100 |
| `engagement_score` | Integer | No | 0 | No | No | Max 30 points |
| `intent_score` | Integer | No | 0 | No | No | Max 40 points |
| `profile_score` | Integer | No | 0 | No | No | Max 20 points |
| `negative_score` | Integer | No | 0 | No | No | Deductions total |
| `last_score_update` | DateTime | Yes | None | No | No | Last scoring timestamp |
| `score_version` | Integer | No | 1 | No | No | Algorithm version |
| `is_converted` | Boolean | No | False | Yes | No | Has placed order |
| `converted_at` | DateTime | Yes | None | No | No | Conversion timestamp |
| `conversion_value` | Float | Yes | None | No | No | Order amount |
| `source` | Enum | No | WHATSAPP | No | No | Acquisition channel |
| `city` | String(100) | Yes | None | No | No | City |
| `state` | String(100) | Yes | None | No | No | State |
| `preferred_language` | String(20) | Yes | "hinglish" | No | No | Language preference |
| `preferred_products` | JSONB | Yes | [] | No | No | Product interests |
| `budget_range` | String(50) | Yes | None | No | No | Budget bracket |
| `communication_style` | String(50) | Yes | "friendly" | No | No | Communication pref |
| `total_orders` | Integer | No | 0 | No | No | Order count |
| `total_spent` | Float | No | 0.0 | No | No | Lifetime value |
| `last_order_date` | DateTime | Yes | None | No | No | Last purchase |
| `favorite_card_type` | String(50) | Yes | None | No | No | Preferred product |
| `total_conversations` | Integer | No | 0 | No | No | Conversation count |
| `avg_sentiment` | Float | Yes | None | No | No | Sentiment 0.0-1.0 |
| `common_objections` | JSONB | Yes | [] | No | No | Objection patterns |
| `conversion_likelihood` | Float | Yes | None | No | No | Predicted probability |
| `profile_updated_at` | DateTime | Yes | None | No | No | Profile sync timestamp |
| `created_at` | DateTime | No | now() | No | No | Creation timestamp |
| `updated_at` | DateTime | No | now() | No | No | Update timestamp |

**Strengths:**
- Comprehensive Smart Context Management fields for AI personalization
- Score component breakdown cached for quick access
- Conversion tracking with value
- Algorithm versioning for score migrations

**Issues:**

1. **MISSING INDEX on lead_status** (Line 73-77)
   ```python
   lead_status: Mapped[LeadStatus] = mapped_column(
       Enum(LeadStatus, ...),
       default=LeadStatus.NEW_LEAD,
       # MISSING: index=True
   )
   ```
   - Frequently filtered but not indexed
   - Performance impact on status-based queries

2. **MISSING INDEX on source** (Line 143-147)
   - Channel filtering without index

3. **EAGER LOADING on relationships** (Lines 248-263)
   ```python
   conversations: Mapped[List["Conversation"]] = relationship(
       "Conversation",
       back_populates="customer",
       lazy="selectin",  # Can cause memory issues
   )
   ```
   - `selectin` loads ALL related records
   - Customer with 100+ conversations = memory spike

---

## SECTION 2: Lead Status Lifecycle

### LeadStatus Enum (Lines 25-35)

```python
class LeadStatus(str, enum.Enum):
    NEW_LEAD = "new_lead"       # Initial status
    WARM_LEAD = "warm_lead"     # Score 60-79
    HOT_LEAD = "hot_lead"       # Score 80+
    PAYMENT = "payment"         # Payment stage
    CUSTOMER = "customer"       # Converted
    CLOSED_WON = "closed_won"   # Deal completed
    CLOSED_LOST = "closed_lost" # Lost opportunity
```

### Status Transition Matrix

| From Status | Can Transition To | Trigger |
|-------------|------------------|---------|
| NEW_LEAD | WARM_LEAD, HOT_LEAD, CLOSED_LOST | Score change |
| WARM_LEAD | HOT_LEAD, NEW_LEAD, CLOSED_LOST | Score change |
| HOT_LEAD | PAYMENT, WARM_LEAD, CLOSED_LOST | Order/Score |
| PAYMENT | CUSTOMER, CLOSED_LOST | Payment received |
| CUSTOMER | CLOSED_WON | Order completed |
| CLOSED_WON | - | Terminal |
| CLOSED_LOST | NEW_LEAD | Re-engagement |

### Score-to-Status Mapping (LeadScoringService Lines 94-113)

| Score Range | Status |
|-------------|--------|
| 80-100 | HOT_LEAD |
| 60-79 | WARM_LEAD |
| 40-59 | NEW_LEAD (Interested) |
| 20-39 | NEW_LEAD (Cold) |
| 0-19 | NEW_LEAD (Inactive) |

**Issue:** Cold and Inactive leads map to same status as Interested leads - no granular differentiation in enum.

---

## SECTION 3: Lead Scoring Service Audit

### File: `/backend/app/services/lead_scoring_service.py` (743 lines)

#### Scoring Algorithm Architecture

```
Score = MIN(100, MAX(0,
    engagement_score (max 30) +
    intent_score (max 40) +
    profile_score (max 20) +
    conversion_bonus (30-50) -
    negative_score
))
```

#### Score Thresholds (Lines 49-56)

```python
MAX_SCORE = 100
MIN_SCORE = 0
HOT_THRESHOLD = 80
WARM_THRESHOLD = 60
INTERESTED_THRESHOLD = 40
COLD_THRESHOLD = 20
```

#### Pattern Categories & Max Points

| Category | Max Points | Purpose |
|----------|------------|---------|
| Engagement | 30 | Message patterns, photos, mockups |
| Intent | 40 | Payment, delivery, urgency signals |
| Profile | 20 | Returning customer, referral, bulk |
| Conversion | 50 | Order created, payment received |
| Negative | Unlimited | Deductions for objections, spam |

---

## SECTION 4: Scoring Patterns Configuration

### File: `/backend/app/services/scoring_patterns.py` (408 lines)

#### Complete Scoring Events Table

| Event Type | Category | Base Points | Max Occurrences | Cooldown (hrs) | Keywords Count |
|------------|----------|-------------|-----------------|----------------|----------------|
| SENT_CARD_PHOTO | engagement | +15 | 2 | 0 | Media-based |
| ASKED_SPECIFIC_DESIGN | engagement | +10 | 3 | 1 | 18 keywords |
| REQUESTED_MOCKUP | engagement | +12 | 2 | 2 | 12 keywords |
| SHARED_CUSTOM_DESIGN | engagement | +15 | 3 | 0 | 13 keywords |
| QUICK_RESPONSE | engagement | +5 | 5 | 0 | Time-based |
| MULTIPLE_MESSAGES | engagement | +3 | 3 | 1 | Count-based |
| ASKED_PAYMENT | intent | +15 | 2 | 2 | 17 keywords |
| ASKED_DELIVERY | intent | +10 | 2 | 2 | 16 keywords |
| DISCUSSED_SHIPPING | intent | +15 | 1 | 24 | 18 keywords |
| MENTIONED_URGENCY | intent | +10 | 2 | 4 | 20 keywords |
| ASKED_COD | intent | +8 | 1 | 24 | 9 keywords |
| COMPARING_PRODUCTS | intent | +5 | 2 | 2 | 14 keywords |
| RETURNING_CUSTOMER | profile | +15 | 1 | 0 | 12 keywords |
| REFERRAL | profile | +10 | 1 | 0 | 12 keywords |
| BULK_INQUIRY | profile | +12 | 1 | 0 | 15 keywords |
| PREMIUM_INTEREST | profile | +8 | 2 | 4 | 12 keywords |
| PRICE_OBJECTION | negative | -8 | 2 | 24 | 14 keywords |
| DELAYED_DECISION | negative | -5 | 2 | 12 | 12 keywords |
| SPAM_MESSAGE | negative | -15 | 1 | 0 | 13 keywords |
| ORDER_CREATED | conversion | +30 | 1 | 0 | System trigger |
| PAYMENT_RECEIVED | conversion | +20 | 2 | 0 | System trigger |

**Total Keywords in System: ~197 unique keywords/phrases**

#### Keyword Examples (Hinglish Support)

```python
# Payment Intent - Hindi/English mix
"paise", "kitne dene", "kaise pay", "bhugtan",
"upi", "gpay", "phonepe", "paytm"

# Urgency Signals
"jaldi", "kal tak", "birthday", "anniversary", "gift",
"asap", "jaldi chahiye", "time nahi hai"

# Price Objection
"mehenga", "budget nahi", "bahut jyada", "itna costly",
"kam karo", "discount do", "sasta"
```

---

## SECTION 5: Lead Score Models

### File: `/backend/app/models/lead_score.py` (382 lines)

#### LeadScoreHistory Table

| Field | Type | Index | Purpose |
|-------|------|-------|---------|
| id | UUID | PK | Primary key |
| customer_id | UUID | Yes | FK to customers |
| conversation_id | UUID | No | Optional FK |
| score_before | Integer | No | Previous score |
| score_after | Integer | No | New score |
| score_change | Integer | No | Delta (+/-) |
| event_type | String(50) | Yes | Event classification |
| event_reason | String(500) | No | Human-readable reason |
| event_data | JSONB | No | Additional context |
| triggered_by | String(50) | No | system/agent/automation |
| agent_id | UUID | No | Optional FK |
| created_at | DateTime | Yes | Timestamp |

**Indexes:**
- `idx_score_history_customer` (customer_id)
- `idx_score_history_created` (created_at)
- `idx_score_history_event_type` (event_type)

#### ScoringPattern Table

| Field | Type | Purpose |
|-------|------|---------|
| id | UUID | Primary key |
| name | String(100) | Pattern name (unique) |
| event_type | String(50) | Score event type |
| category | String(50) | engagement/intent/profile/negative |
| base_points | Integer | Points to add/subtract |
| max_occurrences | Integer | Limit per customer |
| cooldown_hours | Integer | Time before repeat |
| keywords | JSONB | List of trigger keywords |
| regex_pattern | String(500) | Complex matching |
| requires_media | Boolean | Media attachment required |
| min_message_length | Integer | Minimum content length |
| language_filter | JSONB | Language restrictions |
| is_active | Boolean | Pattern enabled |
| priority | Integer | Matching order |

#### LeadScoreAlert Table

| Field | Type | Purpose |
|-------|------|---------|
| id | UUID | Primary key |
| customer_id | UUID | FK to customers |
| conversation_id | UUID | Optional FK |
| alert_type | String(50) | hot_lead/going_cold/reengaged |
| message | String(500) | Alert text |
| priority | String(20) | high/medium/low |
| current_score | Integer | Current score |
| previous_score | Integer | Previous score |
| is_read | Boolean | Read status |
| is_actioned | Boolean | Action taken |
| actioned_by | UUID | Agent FK |
| actioned_at | DateTime | Action timestamp |
| created_at | DateTime | Creation time |
| expires_at | DateTime | Auto-dismiss time |

---

## SECTION 6: Customer API Audit

### File: `/backend/app/api/admin/customers.py` (265 lines)

#### Endpoint Inventory

| Method | Path | Auth | Status | Issues |
|--------|------|------|--------|--------|
| GET | `/customers` | **NONE** | Active | CRITICAL: No auth |
| GET | `/customers/{id}` | **NONE** | Active | CRITICAL: No auth |
| PATCH | `/customers/{id}` | **NONE** | Active | CRITICAL: No auth |
| GET | `/customers/{id}/conversations` | **NONE** | **TODO** | Returns empty array |
| GET | `/customers/{id}/orders` | **NONE** | **TODO** | Returns empty array |

### Critical Security Findings

#### FINDING 1: ALL ENDPOINTS UNAUTHENTICATED (CRITICAL)

```python
# Line 33-40 - NO AUTH
@router.get("", response_model=PaginatedResponse)
async def get_customers(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    lead_status: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
):  # MISSING: current_agent: Agent = Depends(require_agent_or_admin)
```

**Impact:** Complete customer PII exposure - phone numbers, names, emails accessible without authentication.

#### FINDING 2: INCOMPLETE IMPLEMENTATION (Lines 247-264)

```python
@router.get("/{customer_id}/conversations")
async def get_customer_conversations(customer_id: str):
    # TODO: Replace with actual database query
    return []  # RETURNS NOTHING

@router.get("/{customer_id}/orders")
async def get_customer_orders(customer_id: str):
    # TODO: Replace with actual database query
    return []  # RETURNS NOTHING
```

#### FINDING 3: HARDCODED VALUES IN RESPONSE (Lines 113-114)

```python
"total_orders": 0,  # TODO: Count actual orders
"total_spent": "₹0",  # TODO: Sum actual order totals
```

- Customer model HAS `total_orders` and `total_spent` fields
- API ignores them and returns hardcoded zeros

#### FINDING 4: PHONE FORMATTING INCONSISTENCY (Lines 107, 156, 234)

```python
"phone": f"+91 {cust.phone}" if not cust.phone.startswith("+") else cust.phone,
```

- Phone stored as 10-digit
- API adds +91 prefix for display
- Inconsistent formatting across system

---

## SECTION 7: Scoring API Audit

### File: `/backend/app/api/admin/scoring.py` (575 lines)

#### Endpoint Inventory

| Method | Path | Auth | Status |
|--------|------|------|--------|
| GET | `/scoring/customer/{id}` | **NONE** | Active |
| POST | `/scoring/customer/{id}/adjust` | **NONE** | Active |
| GET | `/scoring/history/{id}` | **NONE** | Active |
| GET | `/scoring/stats` | **NONE** | Active |
| GET | `/scoring/leaderboard` | **NONE** | Active |
| GET | `/scoring/alerts` | **NONE** | Active |
| PATCH | `/scoring/alerts/{id}/read` | **NONE** | Active |
| PATCH | `/scoring/alerts/read-all` | **NONE** | Active |
| GET | `/scoring/patterns` | **NONE** | Active |
| PATCH | `/scoring/patterns/{id}` | **NONE** | Active |
| POST | `/scoring/patterns/seed` | **NONE** | Active |
| POST | `/scoring/decay/run` | **NONE** | Active |

### Security Findings

#### FINDING 5: MANUAL SCORE ADJUSTMENT WITHOUT AUTH (Lines 195-227)

```python
@router.post("/customer/{customer_id}/adjust")
async def adjust_customer_score(
    customer_id: UUID,
    adjustment: ManualScoreAdjustment,
    db: AsyncSession = Depends(get_db),
):  # NO AUTH CHECK
    # TODO: Get current agent from auth
    agent_id = None  # ALWAYS NONE - NO AUDIT TRAIL
```

- Anyone can adjust any customer's score
- No audit trail (agent_id always None)
- Adjustment limited to -50 to +50 points per call

#### FINDING 6: PATTERN MODIFICATION WITHOUT AUTH (Lines 506-535)

```python
@router.patch("/patterns/{pattern_id}")
async def update_pattern(
    pattern_id: UUID,
    update_data: UpdatePatternRequest,
    db: AsyncSession = Depends(get_db),
):  # NO AUTH
```

- Scoring patterns can be modified by anyone
- Could manipulate lead scores system-wide

---

## SECTION 8: Phone Number Handling

### File: `/backend/app/services/whatsapp_service.py` (Lines 170-205)

#### Normalization Logic

```python
def _normalize_indian_phone(self, phone: str) -> str:
    """
    Handles:
    - +918149804558 -> 8149804558
    - 918149804558 -> 8149804558
    - 08149804558 -> 8149804558
    - 8149804558 -> 8149804558
    - +91 8149804558 -> 8149804558
    """
    digits = ''.join(c for c in phone if c.isdigit())

    if len(digits) == 12 and digits.startswith('91'):
        return digits[2:]
    elif len(digits) == 11 and digits.startswith('0'):
        return digits[1:]
    elif len(digits) == 10:
        return digits
    elif len(digits) > 10:
        return digits[-10:]  # FALLBACK: Last 10 digits
    else:
        return digits
```

**Strengths:**
- Handles multiple input formats
- Consistent 10-digit output
- Legacy data migration support

**Issues:**

1. **FALLBACK RISK** (Line 200-202)
   ```python
   elif len(digits) > 10:
       return digits[-10:]  # Takes last 10 digits
   ```
   - Could incorrectly parse non-Indian numbers
   - No validation that result starts with 6/7/8/9

2. **NO VALIDATION OF STARTING DIGIT**
   - Indian mobile numbers must start with 6, 7, 8, or 9
   - Normalization doesn't verify this

---

## SECTION 9: Customer Schema Validation

### File: `/backend/app/schemas/customer.py` (96 lines)

#### CustomerCreate Schema

```python
class CustomerCreate(CustomerBase):
    phone: str = Field(
        ...,
        min_length=10,
        max_length=15,
    )

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        cleaned = v.replace(" ", "").replace("-", "")
        if cleaned.startswith("+91"):
            cleaned = cleaned[3:]
        elif cleaned.startswith("91") and len(cleaned) > 10:
            cleaned = cleaned[2:]
        if len(cleaned) != 10:
            raise ValueError("Phone number must be 10 digits")
        if cleaned[0] not in "6789":
            raise ValueError("Phone number must start with 6, 7, 8, or 9")
        return cleaned
```

**Strengths:**
- Proper Indian phone validation
- Starting digit validation (6/7/8/9)
- Normalization in schema

**Issue:** Schema validation stricter than service normalization - potential mismatch.

---

## SECTION 10: Frontend Customers Page Audit

### File: `/dashboard/src/pages/Customers.tsx` (312 lines)

#### Component Architecture

```
Customers.tsx (312 lines)
├── Stats Bar (5 cards)
│   ├── Total Customers
│   ├── New Leads
│   ├── Engaged
│   ├── Qualified
│   └── Converted
├── Filters Bar
│   ├── Search Input (name/phone)
│   └── Status Filter Buttons
├── Customer Table
│   ├── Customer (name + avatar + location)
│   ├── Contact (phone + email)
│   ├── Status (badge)
│   ├── Lead Score (progress bar)
│   ├── Source (channel)
│   ├── Last Active
│   └── Actions (menu)
└── Pagination
```

#### State Management

```typescript
const [filterStatus, setFilterStatus] = useState<string>('all');
const [searchQuery, setSearchQuery] = useState('');
const [page, setPage] = useState(1);
```

#### Data Fetching

```typescript
const { data, isLoading, error } = useCustomers(page, backendStatus, searchQuery);
const { data: leadDistribution } = useLeadDistribution();
```

#### Status Mapping (Frontend to Backend)

```typescript
const filterToBackendStatus: Record<string, string | undefined> = {
  all: undefined,
  new: 'new_lead',
  engaged: 'warm_lead',
  qualified: 'hot_lead',
  converted: 'customer',
};

const statusDisplayMap: Record<string, string> = {
  new_lead: 'new',
  warm_lead: 'engaged',
  hot_lead: 'qualified',
  payment: 'qualified',
  customer: 'converted',
  closed_won: 'converted',
  closed_lost: 'lost',
};
```

**Issues:**

1. **NO CUSTOMER DETAIL VIEW**
   - Table has actions menu but no detail modal/drawer
   - Cannot view full customer profile

2. **NO EDIT CAPABILITY**
   - MoreVertical menu exists but no edit functionality
   - Cannot update customer info from UI

3. **EXPORT NOT IMPLEMENTED** (Line 108)
   ```typescript
   <Button>Export CSV</Button>  // No onClick handler
   ```

4. **HARDCODED PAGE SIZE** (Lines 283-300)
   ```typescript
   {totalCount > 20 && (
     // Pagination assumes 20 per page
   ```

---

## Security Vulnerability Summary

### CRITICAL (P0)

| ID | Issue | Location | CVSS |
|----|-------|----------|------|
| CVE-P4-001 | Unauthenticated customer list | customers.py:33 | 9.1 |
| CVE-P4-002 | Unauthenticated customer detail | customers.py:128 | 9.1 |
| CVE-P4-003 | Unauthenticated customer update | customers.py:178 | 9.1 |
| CVE-P4-004 | Unauthenticated score adjustment | scoring.py:195 | 8.8 |
| CVE-P4-005 | Unauthenticated pattern modification | scoring.py:506 | 8.5 |

### HIGH (P1)

| ID | Issue | Location | CVSS |
|----|-------|----------|------|
| CVE-P4-006 | Missing lead_status index | customer.py:73 | 6.5 |
| CVE-P4-007 | No audit trail on score adjustment | scoring.py:210 | 7.0 |
| CVE-P4-008 | Eager loading memory risk | customer.py:248 | 6.0 |

### MEDIUM (P2)

| ID | Issue | Location | Impact |
|----|-------|----------|--------|
| CVE-P4-009 | Incomplete API endpoints | customers.py:247-264 | Functionality |
| CVE-P4-010 | Hardcoded response values | customers.py:113-114 | Data accuracy |
| CVE-P4-011 | Phone fallback risk | whatsapp_service.py:200 | Data integrity |

### LOW (P3)

| ID | Issue | Location | Impact |
|----|-------|----------|--------|
| CVE-P4-012 | Frontend export not working | Customers.tsx:108 | UX |
| CVE-P4-013 | No customer detail view | Customers.tsx | UX |
| CVE-P4-014 | Validation mismatch | schema vs service | Edge cases |

---

## Lead Scoring Algorithm Documentation

### Score Calculation Flow

```
┌─────────────────────────────────────────────────────────────────┐
│                    MESSAGE RECEIVED                              │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│  1. PATTERN MATCHING (analyze_message)                          │
│     ├── Load active patterns from DB (5-min cache)              │
│     ├── Check media type requirements                           │
│     ├── Match keywords (case-insensitive)                       │
│     └── Match regex patterns                                    │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│  2. COOLDOWN & LIMIT CHECK                                      │
│     ├── Check cooldown_hours since last occurrence              │
│     └── Check max_occurrences lifetime limit                    │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│  3. APPLY SCORE EVENT                                           │
│     ├── score_before = customer.lead_score                      │
│     ├── new_score = CLAMP(0, 100, score_before + points)       │
│     ├── Update category scores (engagement/intent/profile)      │
│     ├── Update customer.lead_status based on threshold          │
│     └── Create LeadScoreHistory record                          │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│  4. QUICK RESPONSE BONUS                                        │
│     ├── Check response time to last agent/AI message            │
│     ├── If < 300 seconds, award +5 points                       │
│     └── 1-hour cooldown on quick response bonus                 │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│  5. ALERT GENERATION                                            │
│     ├── If crossed HOT_THRESHOLD (80): "hot_lead" alert         │
│     ├── If dropped below COLD (was WARM): "going_cold" alert    │
│     └── If re-engaged (was cold, now interested): alert         │
└─────────────────────────────────────────────────────────────────┘
```

### Score Decay Mechanism

```python
# Time decay applied after 48 hours of inactivity:
if score >= 80:  # Hot
    decay = -10
elif score >= 60:  # Warm
    decay = -7
elif score >= 40:  # Interested
    decay = -5
else:  # Cold/Inactive
    decay = -3
```

---

## TODO/FIXME Inventory

| File | Line | Content |
|------|------|---------|
| customers.py | 113 | `# TODO: Count actual orders` |
| customers.py | 114 | `# TODO: Sum actual order totals` |
| customers.py | 252 | `# TODO: Replace with actual database query` |
| customers.py | 262 | `# TODO: Replace with actual database query` |
| scoring.py | 208 | `# TODO: Get current agent from auth` |

---

## Customer Data Flow Diagram

```
┌─────────────────────────────────────────────────────────────────┐
│                  WHATSAPP MESSAGE RECEIVED                       │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│  WhatsAppService.get_or_create_customer()                       │
│  ├── Normalize phone: +918149804558 → 8149804558                │
│  ├── Query: SELECT * FROM customers WHERE phone = ?             │
│  ├── If not found, try with "91" prefix (legacy)                │
│  ├── If found with wrong format, update to normalized           │
│  └── Create new customer if not found                           │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│  LeadScoringService.process_message()                           │
│  ├── Analyze message content                                    │
│  ├── Match against 20+ scoring patterns                         │
│  ├── Apply points with cooldown/limit checks                    │
│  ├── Update customer.lead_score                                 │
│  ├── Update customer.lead_status                                │
│  └── Generate alerts if thresholds crossed                      │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│  Order Created → score_order_event()                            │
│  ├── +30 points for ORDER_CREATED                               │
│  ├── +20 points for PAYMENT_RECEIVED                            │
│  ├── Set customer.is_converted = True                           │
│  └── Set customer.conversion_value                              │
└─────────────────────────────────────────────────────────────────┘
```

---

## Performance Recommendations

### Database Optimizations

```sql
-- Add missing indexes
CREATE INDEX ix_customers_lead_status ON customers(lead_status);
CREATE INDEX ix_customers_source ON customers(source);
CREATE INDEX ix_customers_created_at ON customers(created_at);

-- Composite index for common query pattern
CREATE INDEX ix_customers_status_score ON customers(lead_status, lead_score DESC);
```

### Query Optimizations

```python
# Current: Eager loads ALL relationships
conversations: Mapped[List["Conversation"]] = relationship(
    "Conversation",
    back_populates="customer",
    lazy="selectin",  # PROBLEM
)

# Recommended: Lazy load by default
conversations: Mapped[List["Conversation"]] = relationship(
    "Conversation",
    back_populates="customer",
    lazy="dynamic",  # Returns query, not list
)
```

### Scoring Pattern Cache

```python
# Current: 5-minute cache per instance
cache_duration = timedelta(minutes=5)

# Risk: Multiple instances have separate caches
# Recommendation: Use Redis for shared cache
```

---

## Remediation Priority Matrix

### Immediate (This Week)

| Priority | Issue | Action |
|----------|-------|--------|
| P0-1 | Unauthenticated customer endpoints | Add `Depends(require_agent_or_admin)` |
| P0-2 | Unauthenticated scoring endpoints | Add authentication to all scoring routes |
| P0-3 | No audit trail | Require agent_id for manual adjustments |

### Short-term (2 Weeks)

| Priority | Issue | Action |
|----------|-------|--------|
| P1-1 | Missing DB indexes | Add via Alembic migration |
| P1-2 | Incomplete API endpoints | Implement conversations/orders endpoints |
| P1-3 | Hardcoded response values | Use actual customer field values |

### Medium-term (1 Month)

| Priority | Issue | Action |
|----------|-------|--------|
| P2-1 | Frontend customer detail | Add detail modal/drawer |
| P2-2 | Export functionality | Implement CSV export |
| P2-3 | Phone validation alignment | Sync schema and service validation |

---

## Conclusion

The Customer Management system demonstrates **excellent design** in the lead scoring algorithm with comprehensive pattern matching, Hinglish language support, and intelligent alert generation. However, **critical security vulnerabilities** exist across all customer and scoring API endpoints, which lack any form of authentication.

### Key Strengths:
1. Sophisticated 20+ pattern scoring algorithm
2. Score history with full audit trail capability
3. Alert system for lead temperature changes
4. Hinglish keyword support for Indian market
5. Smart Context Management fields for AI personalization

### Critical Gaps:
1. **ALL 17 endpoints lack authentication** - immediate fix required
2. **Manual score adjustment has no audit trail** - agent_id always None
3. **Customer API incomplete** - conversations/orders return empty
4. **Hardcoded response values** - ignore actual customer data

The lead scoring engine is **production-ready**, but the API layer is **not safe for production** without addressing authentication.

---

**Audit Completed:** December 8, 2025
**Next Phase:** Phase 5 - Order Management System
**Recommended Review:** Security team must address P0 findings before deployment

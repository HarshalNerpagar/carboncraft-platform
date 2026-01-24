# Temporal Credit Assignment System

## Overview

The Temporal Credit Assignment system implements **exponential decay attribution** to measure the value contribution of each message in a conversation leading to a conversion (order, payment, delivery).

This allows CarbonCraft to:
- Measure AI vs Agent contribution to revenue
- Identify high-value conversation patterns
- Optimize conversation stages
- Implement fair agent performance incentives
- A/B test conversation strategies

---

## Mathematical Model

### Exponential Decay Formula

```
credit(t) = V₀ × e^(-λt)
```

**Where:**
- `V₀` = Conversion value (order amount, ₹)
- `λ` = Decay constant (0.1 per day)
- `t` = Time difference between message and conversion (days)
- `e` = Euler's number (≈ 2.71828)

### Decay Constant (λ)

**Default:** `λ = 0.1 per day`

This gives a **half-life** of approximately **6.93 days**:

```
t₁/₂ = ln(2) / λ = 0.693 / 0.1 ≈ 6.93 days
```

**Interpretation:**
- A message sent 7 days before conversion receives ~50% credit
- A message sent 14 days before conversion receives ~25% credit
- A message sent on the day of conversion receives 100% credit

### Why Exponential Decay?

1. **Recency Bias**: Recent interactions matter more than old ones
2. **Gradual Fade**: Credit diminishes smoothly, not abruptly
3. **Multi-Touch Fair**: All touches receive proportional credit
4. **Mathematically Sound**: Well-established in reinforcement learning
5. **Tunable**: λ can be adjusted based on business needs

---

## Example Calculation

### Scenario
Customer places a **₹2999 order** after a 4-message conversation:

| Message | Sender | Days Before Conversion | Calculation | Credit |
|---------|--------|------------------------|-------------|--------|
| 1 | Customer | 10 | 2999 × e^(-0.1×10) | ₹1,103.63 |
| 2 | AI | 5 | 2999 × e^(-0.1×5) | ₹1,817.39 |
| 3 | Customer | 1 | 2999 × e^(-0.1×1) | ₹2,713.40 |
| 4 | AI | 0 | 2999 × e^(-0.1×0) | ₹2,999.00 |

**Total Attributed:** ₹8,633.42

**Important:** Total attribution can exceed conversion value. This is **expected** in multi-touch attribution as each message receives independent credit based on its proximity to conversion.

### Credit Distribution by Sender
- **AI Credit:** ₹1,817.39 + ₹2,999.00 = ₹4,816.39 (55.8%)
- **Customer Credit:** ₹1,103.63 + ₹2,713.40 = ₹3,817.03 (44.2%)

This shows AI contributed more to the conversion in this example.

---

## Database Schema

### ConversationValue Table

```sql
CREATE TABLE conversation_values (
    id UUID PRIMARY KEY,
    conversation_id UUID REFERENCES conversations(id),
    message_id UUID REFERENCES messages(id),
    order_id UUID REFERENCES orders(id),

    -- Attribution
    event_type VARCHAR(50),  -- 'order_created', 'payment_received', etc.
    conversion_value NUMERIC(10, 2),  -- Total conversion value
    attributed_credit NUMERIC(10, 4),  -- Calculated credit for this message

    -- Decay calculation
    time_delta_days NUMERIC(10, 4),  -- Days between message and conversion
    decay_lambda NUMERIC(5, 4),      -- λ used (default 0.1)
    decay_factor NUMERIC(10, 8),     -- e^(-λt)

    -- Multi-touch
    total_touches INTEGER,           -- Total messages in conversation
    touch_index INTEGER,             -- Position of this message (1-N)

    -- Metadata
    message_sender_type VARCHAR(20), -- 'customer', 'ai', 'agent'
    conversion_timestamp TIMESTAMP,
    created_at TIMESTAMP
);
```

### Indexes
```sql
CREATE INDEX idx_conversation_values_conversation ON conversation_values(conversation_id);
CREATE INDEX idx_conversation_values_message ON conversation_values(message_id);
CREATE INDEX idx_conversation_values_order ON conversation_values(order_id);
CREATE INDEX idx_conversation_values_created_at ON conversation_values(created_at);
```

---

## API Usage

### Import the Service

```python
from app.services.credit_assignment import CreditAssignmentService
from app.models.conversation_value import ValueEventType
from app.models.message import SenderType
```

### 1. Assign Credit to a Conversation

```python
async with get_db() as db:
    service = CreditAssignmentService(db)

    # When an order is created
    attribution_records = await service.assign_credit_to_conversation(
        conversation_id=conversation_id,
        order_id=order_id,
        event_type=ValueEventType.ORDER_CREATED,
    )

    print(f"Created {len(attribution_records)} attribution records")
```

**Parameters:**
- `conversation_id`: UUID of the conversation
- `order_id`: UUID of the order (conversion event)
- `event_type`: Type of value event (ORDER_CREATED, PAYMENT_RECEIVED, etc.)
- `conversion_value`: Optional, defaults to order amount
- `conversion_timestamp`: Optional, defaults to now
- `lambda_value`: Optional, defaults to 0.1

### 2. Get Total Credit for a Conversation

```python
total_credit = await service.get_conversation_total_credit(
    conversation_id=conversation_id,
    event_type=ValueEventType.ORDER_CREATED,  # Optional filter
)

print(f"Total attributed credit: ₹{total_credit}")
```

### 3. Get AI vs Agent Contribution

```python
from datetime import datetime, timedelta

end_date = datetime.now()
start_date = end_date - timedelta(days=30)

# AI contribution
ai_credit = await service.get_agent_total_credit(
    sender_type=SenderType.AI,
    start_date=start_date,
    end_date=end_date,
)

# Agent contribution
agent_credit = await service.get_agent_total_credit(
    sender_type=SenderType.AGENT,
    start_date=start_date,
    end_date=end_date,
)

total = ai_credit + agent_credit
print(f"AI: ₹{ai_credit} ({ai_credit/total*100:.1f}%)")
print(f"Agent: ₹{agent_credit} ({agent_credit/total*100:.1f}%)")
```

### 4. Get Detailed Breakdown

```python
breakdown = await service.get_message_credit_breakdown(
    conversation_id=conversation_id,
    order_id=order_id,
)

for msg in breakdown:
    print(f"Message {msg['touch_index']}: "
          f"{msg['sender_type']} - "
          f"₹{msg['attributed_credit']} "
          f"({msg['credit_percentage']:.1f}%)")
```

**Returns:**
```python
[
    {
        'message_id': 'uuid',
        'sender_type': 'ai',
        'touch_index': 1,
        'time_delta_days': 10.5,
        'decay_factor': 0.3499,
        'attributed_credit': 1049.70,
        'credit_percentage': 15.2,
        'conversion_value': 2999.00,
    },
    ...
]
```

### 5. Analyze Conversion Patterns

```python
analysis = await service.analyze_conversion_pattern(
    start_date=start_date,
    end_date=end_date,
)

print(f"Total Conversions: {analysis['total_conversions']}")
print(f"Total Value: ₹{analysis['total_value']}")
print(f"Avg Time to Conversion: {analysis['avg_time_to_conversion_days']} days")
print(f"AI Contribution: {analysis['ai_percentage']}%")
print(f"Agent Contribution: {analysis['agent_percentage']}%")
```

**Returns:**
```python
{
    'total_conversions': 45,
    'total_value': 134955.00,
    'avg_time_to_conversion_days': 5.2,
    'ai_credit': 98234.50,
    'agent_credit': 36720.50,
    'customer_credit': 0.00,
    'ai_percentage': 72.8,
    'agent_percentage': 27.2,
}
```

---

## Integration Points

### When to Assign Credit

Credit should be assigned when a conversion event occurs:

1. **Order Created** (`ValueEventType.ORDER_CREATED`)
   ```python
   # In order_service.py or whatsapp_payment_service.py
   await credit_service.assign_credit_to_conversation(
       conversation_id=order.conversation_id,
       order_id=order.id,
       event_type=ValueEventType.ORDER_CREATED,
   )
   ```

2. **Payment Received** (`ValueEventType.PAYMENT_RECEIVED`)
   ```python
   # In payment_service.py
   await credit_service.assign_credit_to_conversation(
       conversation_id=payment.order.conversation_id,
       order_id=payment.order_id,
       event_type=ValueEventType.PAYMENT_RECEIVED,
       conversion_value=payment.amount,
   )
   ```

3. **Order Delivered** (`ValueEventType.ORDER_DELIVERED`)
   ```python
   # When order status changes to DELIVERED
   await credit_service.assign_credit_to_conversation(
       conversation_id=order.conversation_id,
       order_id=order.id,
       event_type=ValueEventType.ORDER_DELIVERED,
   )
   ```

### Example Integration in Order Service

```python
# backend/app/services/order_service.py

from app.services.credit_assignment import CreditAssignmentService
from app.models.conversation_value import ValueEventType

async def create_order(
    db: AsyncSession,
    order_data: OrderCreate,
    conversation_id: Optional[UUID] = None,
) -> Order:
    # Create order
    order = Order(**order_data.dict())
    if conversation_id:
        order.conversation_id = conversation_id

    db.add(order)
    await db.commit()

    # Assign credit
    if conversation_id:
        credit_service = CreditAssignmentService(db)
        await credit_service.assign_credit_to_conversation(
            conversation_id=conversation_id,
            order_id=order.id,
            event_type=ValueEventType.ORDER_CREATED,
        )

    return order
```

---

## Dashboard Analytics

### Revenue Attribution Report

Create a dashboard page showing:

1. **Total Attributed Revenue**
   - By time period (daily, weekly, monthly)
   - By sender type (AI vs Agent)

2. **Conversion Funnel**
   - Average time to conversion
   - Credit distribution by conversation stage

3. **Top Contributing Patterns**
   - Highest-value message types
   - Most effective conversation flows

4. **Agent Performance**
   - Individual agent credit scores
   - AI effectiveness vs human agents

### Example Dashboard Query

```python
# Get monthly AI vs Agent contribution
async def get_monthly_attribution(db: AsyncSession, month: int, year: int):
    service = CreditAssignmentService(db)

    start_date = datetime(year, month, 1)
    end_date = (start_date + timedelta(days=32)).replace(day=1)

    ai_credit = await service.get_agent_total_credit(
        sender_type=SenderType.AI,
        start_date=start_date,
        end_date=end_date,
    )

    agent_credit = await service.get_agent_total_credit(
        sender_type=SenderType.AGENT,
        start_date=start_date,
        end_date=end_date,
    )

    return {
        "month": f"{year}-{month:02d}",
        "ai_credit": float(ai_credit),
        "agent_credit": float(agent_credit),
        "total": float(ai_credit + agent_credit),
    }
```

---

## Decay Parameter Tuning

### Adjusting Lambda (λ)

The default λ = 0.1 gives a half-life of ~7 days. You can adjust based on business needs:

| Lambda | Half-life | Use Case |
|--------|-----------|----------|
| 0.05 | ~14 days | Long sales cycles, B2B |
| 0.1 | ~7 days | **Default** - typical e-commerce |
| 0.2 | ~3.5 days | Fast-moving products, impulse buys |
| 0.5 | ~1.4 days | Same-day conversions, urgent needs |

### Testing Different Lambda Values

```python
# Fast decay (recent messages matter more)
attribution_fast = await service.assign_credit_to_conversation(
    conversation_id=conversation_id,
    order_id=order_id,
    lambda_value=Decimal("0.2"),  # 3.5 day half-life
)

# Slow decay (all messages equally important)
attribution_slow = await service.assign_credit_to_conversation(
    conversation_id=conversation_id,
    order_id=order_id,
    lambda_value=Decimal("0.05"),  # 14 day half-life
)
```

---

## Performance Considerations

### Database Optimization

1. **Batch Inserts**: Service uses batch inserts for attribution records
2. **Indexes**: Ensure indexes on `conversation_id`, `order_id`, `created_at`
3. **Archival**: Consider archiving old attribution data (>1 year)

### Calculation Performance

The service is **pure Python** - no external API calls:
- Decay calculations use native `math.exp()`
- Decimal precision for financial accuracy
- Typical conversation (10 messages): ~10ms to attribute

### Scaling

For high-volume scenarios:
- Consider async background jobs for attribution
- Cache analysis results (conversion patterns)
- Use read replicas for analytics queries

---

## Testing

### Unit Tests

Run the comprehensive test suite:

```bash
docker exec -it carboncraft_backend pytest tests/test_credit_assignment.py -v
```

Tests cover:
- Mathematical correctness of decay formula
- Precision of Decimal calculations
- Edge cases (negative time, zero credit)
- Half-life verification
- Different lambda values

### Example Script

Run the demonstration script:

```bash
docker exec -it carboncraft_backend python scripts/example_credit_assignment.py
```

This shows:
1. Exponential decay mathematics
2. Basic credit assignment
3. Detailed breakdown
4. AI vs Agent contribution
5. Conversion pattern analysis

---

## Best Practices

### 1. Assign Credit Once per Event

Don't duplicate attribution for the same event:

```python
# ✓ GOOD: Check if already assigned
existing = await db.execute(
    select(ConversationValue).where(
        and_(
            ConversationValue.order_id == order_id,
            ConversationValue.event_type == ValueEventType.ORDER_CREATED,
        )
    )
)
if existing.scalar_one_or_none() is None:
    await service.assign_credit_to_conversation(...)

# ✗ BAD: Assigning multiple times
await service.assign_credit_to_conversation(...)  # Creates duplicates
```

### 2. Use Appropriate Event Types

Different events may have different values:

```python
# Order created - full order amount
await service.assign_credit_to_conversation(
    event_type=ValueEventType.ORDER_CREATED,
)

# Advance payment received - only advance amount
await service.assign_credit_to_conversation(
    event_type=ValueEventType.PAYMENT_RECEIVED,
    conversion_value=order.advance_paid,
)

# Final delivery - remaining balance
await service.assign_credit_to_conversation(
    event_type=ValueEventType.ORDER_DELIVERED,
    conversion_value=order.balance_due,
)
```

### 3. Handle Missing Conversations Gracefully

```python
if order.conversation_id:
    await service.assign_credit_to_conversation(...)
else:
    logger.warning("Order has no conversation, skipping attribution",
                   order_id=str(order.id))
```

### 4. Log Attribution Results

```python
attribution = await service.assign_credit_to_conversation(...)

logger.info(
    "Credit assignment complete",
    order_id=str(order_id),
    records_created=len(attribution),
    total_credit=str(sum(r.attributed_credit for r in attribution)),
)
```

---

## Troubleshooting

### Issue: Total attributed credit seems too high

**Explanation:** This is **expected**. In multi-touch attribution, total credit can exceed conversion value because each message receives independent credit. Think of it as "total influence" rather than "distributed value."

**Example:** A ₹3000 order with 10 messages might have ₹15,000 total attributed credit.

### Issue: Some messages have zero credit

**Check:**
1. Is `time_delta_days` very large (>50 days)?
2. Is credit below `MIN_CREDIT_THRESHOLD` (₹0.01)?

**Solution:** Adjust lambda for longer sales cycles or lower threshold.

### Issue: No attribution records created

**Check:**
1. Does conversation have messages before conversion?
2. Is `conversation_id` correctly linked to order?
3. Check database logs for errors

### Issue: Negative decay factors

**This should never happen.** If it does:
1. Check `time_delta_days` calculation
2. Verify timestamps are correct
3. Report as bug

---

## Future Enhancements

### 1. Multi-Model Attribution

Support different attribution models:
- **Linear**: Equal credit to all touches
- **U-Shaped**: More credit to first and last touches
- **Time Decay**: Current exponential model
- **Position-Based**: Weight by conversation stage

### 2. Channel Attribution

Attribute across multiple channels:
- WhatsApp conversation → Website order
- Instagram DM → WhatsApp conversion

### 3. A/B Testing

Compare different lambda values:
```python
# Run parallel attribution with different parameters
await service.assign_credit_to_conversation(..., lambda_value=0.1)  # Control
await service.assign_credit_to_conversation(..., lambda_value=0.2)  # Test
```

### 4. Real-Time Dashboard

WebSocket-based live attribution updates:
- Real-time AI vs Agent contribution
- Live conversion funnel
- Instant credit notifications

---

## References

### Academic Research

1. **Temporal Credit Assignment in Reinforcement Learning**
   - Sutton & Barto (2018), "Reinforcement Learning: An Introduction"
   - Chapter 13: Policy Gradient Methods

2. **Multi-Touch Attribution in Marketing**
   - Anderl et al. (2016), "Mapping the Customer Journey"
   - Exponential decay for digital marketing attribution

3. **Decay Functions in Time Series**
   - Box & Jenkins (1970), "Time Series Analysis"
   - Exponential smoothing and decay

### Industry Applications

- **Google Analytics**: Time Decay attribution model
- **Facebook Attribution**: Multi-touch with decay
- **Salesforce**: Campaign influence with time decay

---

## Migration Guide

### Adding to Existing System

1. **Create Migration**
   ```bash
   docker exec -it carboncraft_backend alembic revision --autogenerate -m "add_conversation_value_table"
   ```

2. **Run Migration**
   ```bash
   docker exec -it carboncraft_backend alembic upgrade head
   ```

3. **Backfill Historical Data**
   ```python
   # Script to attribute existing orders
   orders = await db.execute(
       select(Order).where(Order.conversation_id.isnot(None))
   )

   for order in orders.scalars().all():
       await service.assign_credit_to_conversation(
           conversation_id=order.conversation_id,
           order_id=order.id,
           conversion_timestamp=order.created_at,
       )
   ```

4. **Add to Order Creation Flow**
   - See "Integration Points" section above

---

## Support

For questions or issues:
- Check unit tests: `tests/test_credit_assignment.py`
- Run examples: `scripts/example_credit_assignment.py`
- Review logs: `docker logs carboncraft_backend`

---

**Version:** 1.0
**Last Updated:** 2026-01-20
**Author:** CarbonCraft AI Team

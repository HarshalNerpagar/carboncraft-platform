#!/usr/bin/env python3
"""
Example script demonstrating temporal credit assignment.

This script shows how to use the CreditAssignmentService to:
1. Assign credit to conversations when orders are created
2. Analyze credit breakdown by message
3. Calculate AI vs Agent contribution
4. Analyze conversion patterns

Run this inside the Docker container:
docker exec -it carboncraft_backend python scripts/example_credit_assignment.py
"""

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_session_maker
from app.models.conversation import Conversation
from app.models.conversation_value import ValueEventType
from app.models.message import SenderType
from app.models.order import Order
from app.services.credit_assignment import CreditAssignmentService


async def example_basic_attribution():
    """
    Example 1: Basic credit assignment to a conversation.

    Scenario: Customer places a ₹2999 order after 3-day conversation.
    """
    print("\n" + "="*80)
    print("EXAMPLE 1: Basic Credit Assignment")
    print("="*80)

    async with async_session_maker() as db:
        service = CreditAssignmentService(db)

        # Find a recent order with a conversation
        result = await db.execute(
            select(Order)
            .where(Order.conversation_id.isnot(None))
            .order_by(Order.created_at.desc())
            .limit(1)
        )
        order = result.scalar_one_or_none()

        if not order:
            print("No orders with conversations found. Create an order first.")
            return

        print(f"\nOrder Details:")
        print(f"  Order ID: {order.id}")
        print(f"  Order Number: {order.order_number}")
        print(f"  Amount: ₹{order.amount}")
        print(f"  Conversation ID: {order.conversation_id}")

        # Assign credit
        print(f"\nAssigning credit using exponential decay (λ = 0.1)...")

        try:
            attribution_records = await service.assign_credit_to_conversation(
                conversation_id=order.conversation_id,
                order_id=order.id,
                event_type=ValueEventType.ORDER_CREATED,
            )

            print(f"\n✓ Created {len(attribution_records)} attribution records")

            # Show breakdown
            for i, record in enumerate(attribution_records[:5], 1):  # Show first 5
                print(f"\n  Message {i}:")
                print(f"    Sender: {record.message_sender_type}")
                print(f"    Time before conversion: {record.time_delta_days} days")
                print(f"    Decay factor: {record.decay_factor}")
                print(f"    Attributed credit: ₹{record.attributed_credit}")

            if len(attribution_records) > 5:
                print(f"\n  ... and {len(attribution_records) - 5} more messages")

            # Total attribution
            total_credit = await service.get_conversation_total_credit(
                order.conversation_id
            )
            print(f"\nTotal attributed credit: ₹{total_credit}")
            print(f"Original order value: ₹{order.amount}")
            print(f"Attribution ratio: {float(total_credit / order.amount):.2f}x")

        except Exception as e:
            print(f"\n✗ Error: {e}")


async def example_credit_breakdown():
    """
    Example 2: Detailed credit breakdown for a conversation.

    Shows how credit is distributed across messages with percentages.
    """
    print("\n" + "="*80)
    print("EXAMPLE 2: Detailed Credit Breakdown")
    print("="*80)

    async with async_session_maker() as db:
        service = CreditAssignmentService(db)

        # Find a conversation with attribution
        result = await db.execute(
            select(Order)
            .where(Order.conversation_id.isnot(None))
            .order_by(Order.created_at.desc())
            .limit(1)
        )
        order = result.scalar_one_or_none()

        if not order:
            print("No orders with conversations found.")
            return

        print(f"\nAnalyzing conversation: {order.conversation_id}")
        print(f"Order: {order.order_number} (₹{order.amount})")

        # Get breakdown
        breakdown = await service.get_message_credit_breakdown(
            conversation_id=order.conversation_id,
            order_id=order.id,
        )

        if not breakdown:
            print("\nNo attribution records found. Run Example 1 first.")
            return

        print(f"\nCredit Breakdown ({len(breakdown)} messages):")
        print("\n{:<6} {:<12} {:<15} {:<12} {:<15} {:<8}".format(
            "Touch", "Sender", "Days Before", "Decay", "Credit", "% Share"
        ))
        print("-" * 80)

        for msg in breakdown:
            print("{:<6} {:<12} {:<15.2f} {:<12.4f} ₹{:<13.2f} {:<7.1f}%".format(
                msg['touch_index'] or 0,
                msg['sender_type'] or 'unknown',
                msg['time_delta_days'],
                msg['decay_factor'],
                msg['attributed_credit'],
                msg['credit_percentage'],
            ))

        # Summary by sender type
        print("\n" + "-" * 80)
        ai_credit = sum(m['attributed_credit'] for m in breakdown if m['sender_type'] == 'ai')
        agent_credit = sum(m['attributed_credit'] for m in breakdown if m['sender_type'] == 'agent')
        customer_credit = sum(m['attributed_credit'] for m in breakdown if m['sender_type'] == 'customer')
        total = ai_credit + agent_credit + customer_credit

        print(f"\nCredit by Sender Type:")
        if ai_credit > 0:
            print(f"  AI:       ₹{ai_credit:>10.2f}  ({ai_credit/total*100:>5.1f}%)")
        if agent_credit > 0:
            print(f"  Agent:    ₹{agent_credit:>10.2f}  ({agent_credit/total*100:>5.1f}%)")
        if customer_credit > 0:
            print(f"  Customer: ₹{customer_credit:>10.2f}  ({customer_credit/total*100:>5.1f}%)")
        print(f"  {'─' * 40}")
        print(f"  Total:    ₹{total:>10.2f}  (100.0%)")


async def example_ai_vs_agent_contribution():
    """
    Example 3: Calculate AI vs Agent contribution to revenue.

    Measures total attributed credit for AI and human agents over time.
    """
    print("\n" + "="*80)
    print("EXAMPLE 3: AI vs Agent Revenue Contribution")
    print("="*80)

    async with async_session_maker() as db:
        service = CreditAssignmentService(db)

        # Calculate for last 30 days
        end_date = datetime.now(timezone.utc)
        start_date = end_date - timedelta(days=30)

        print(f"\nAnalyzing period: {start_date.date()} to {end_date.date()}")

        # Get AI contribution
        ai_credit = await service.get_agent_total_credit(
            sender_type=SenderType.AI,
            start_date=start_date,
            end_date=end_date,
        )

        # Get Agent contribution
        agent_credit = await service.get_agent_total_credit(
            sender_type=SenderType.AGENT,
            start_date=start_date,
            end_date=end_date,
        )

        total_credit = ai_credit + agent_credit

        print(f"\nAttributed Revenue (Last 30 Days):")
        print(f"  AI Credit:    ₹{ai_credit:>12.2f}")
        print(f"  Agent Credit: ₹{agent_credit:>12.2f}")
        print(f"  {'─' * 40}")
        print(f"  Total:        ₹{total_credit:>12.2f}")

        if total_credit > 0:
            print(f"\nContribution Percentages:")
            print(f"  AI:    {float(ai_credit / total_credit * 100):>5.1f}%")
            print(f"  Agent: {float(agent_credit / total_credit * 100):>5.1f}%")


async def example_conversion_pattern_analysis():
    """
    Example 4: Analyze conversion patterns across all conversations.

    Provides insights into average time to conversion, credit distribution, etc.
    """
    print("\n" + "="*80)
    print("EXAMPLE 4: Conversion Pattern Analysis")
    print("="*80)

    async with async_session_maker() as db:
        service = CreditAssignmentService(db)

        # Analyze last 30 days
        end_date = datetime.now(timezone.utc)
        start_date = end_date - timedelta(days=30)

        print(f"\nAnalyzing conversions: {start_date.date()} to {end_date.date()}")

        analysis = await service.analyze_conversion_pattern(
            start_date=start_date,
            end_date=end_date,
        )

        print(f"\nConversion Metrics:")
        print(f"  Total Conversions: {analysis['total_conversions']}")
        print(f"  Total Value: ₹{analysis['total_value']:,.2f}")
        print(f"  Avg Time to Conversion: {analysis['avg_time_to_conversion_days']:.1f} days")

        print(f"\nCredit Attribution:")
        print(f"  AI Credit:       ₹{analysis['ai_credit']:>12,.2f}  ({analysis['ai_percentage']:>5.1f}%)")
        print(f"  Agent Credit:    ₹{analysis['agent_credit']:>12,.2f}  ({analysis['agent_percentage']:>5.1f}%)")
        print(f"  Customer Credit: ₹{analysis['customer_credit']:>12,.2f}")


async def example_decay_math_demonstration():
    """
    Example 5: Demonstrate exponential decay mathematics.

    Shows how credit decays over time with λ = 0.1.
    """
    print("\n" + "="*80)
    print("EXAMPLE 5: Exponential Decay Mathematics")
    print("="*80)

    async with async_session_maker() as db:
        service = CreditAssignmentService(db)

        conversion_value = Decimal("2999.00")  # Typical order value
        lambda_value = Decimal("0.1")

        print(f"\nFormula: credit(t) = {conversion_value} × e^(-{lambda_value} × t)")
        print(f"\nHalf-life: ln(2) / λ = 0.693 / 0.1 ≈ 6.93 days")

        print(f"\nCredit Decay Over Time:")
        print(f"\n{'Days Ago':<12} {'Decay Factor':<15} {'Attributed Credit':<20} {'% of Original':<15}")
        print("-" * 70)

        test_days = [0, 1, 3, 5, 7, 10, 14, 21, 30]

        for days in test_days:
            time_delta = Decimal(str(days))
            credit, decay_factor = service.calculate_attributed_credit(
                conversion_value=conversion_value,
                time_delta_days=time_delta,
                lambda_value=lambda_value,
            )
            percentage = (credit / conversion_value * 100)

            print(f"{days:<12} {float(decay_factor):<15.6f} ₹{float(credit):<18.2f} {float(percentage):<14.1f}%")

        print("\nKey Observations:")
        print("  • Day 0 (conversion day): 100% credit")
        print("  • Day 7 (≈ half-life): ~50% credit")
        print("  • Day 14 (2× half-life): ~25% credit")
        print("  • Day 30: ~5% credit (still measurable)")


async def main():
    """Run all examples."""
    print("\n" + "="*80)
    print("TEMPORAL CREDIT ASSIGNMENT - DEMONSTRATION EXAMPLES")
    print("="*80)
    print("\nThis script demonstrates the exponential decay credit assignment system.")
    print("It attributes conversion value to all messages in a conversation based on")
    print("when they occurred relative to the conversion.")

    try:
        # Example 5: Show the math first
        await example_decay_math_demonstration()

        # Example 1: Basic attribution
        await example_basic_attribution()

        # Example 2: Detailed breakdown
        await example_credit_breakdown()

        # Example 3: AI vs Agent
        await example_ai_vs_agent_contribution()

        # Example 4: Pattern analysis
        await example_conversion_pattern_analysis()

        print("\n" + "="*80)
        print("All examples completed!")
        print("="*80 + "\n")

    except Exception as e:
        print(f"\n✗ Error running examples: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(main())

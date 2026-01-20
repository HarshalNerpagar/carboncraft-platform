#!/usr/bin/env python3
"""
CarbonCraft Conversation Intelligence System
Phase 2: Pattern Extraction from Converted and Lost Conversations

This script extracts:
- Winning patterns from converted conversations (opening messages, objection handling, closing techniques)
- Losing patterns from lost conversations (drop-off points, failed objection handling)
- Saves patterns to winning_patterns_summary table

Usage:
    docker exec carboncraft_backend python /opt/carboncraft/scripts/extract_patterns.py

Prerequisites:
    Run analyze_conversations.py first
"""

import asyncio
import re
import os
import sys
import json
from datetime import datetime
from collections import defaultdict
from typing import Dict, List, Optional, Tuple, Any

sys.path.insert(0, '/opt/carboncraft/backend')

import asyncpg


class PatternExtractor:
    def __init__(self, db_url: str):
        self.db_url = db_url
        self.pool: Optional[asyncpg.Pool] = None
        self.patterns = {
            'winning_openings': defaultdict(int),
            'winning_closings': defaultdict(int),
            'objection_handlers': defaultdict(list),
            'drop_off_points': defaultdict(list),
            'failed_objection_handlers': defaultdict(list),
        }

    async def connect(self):
        """Establish database connection pool"""
        self.pool = await asyncpg.create_pool(self.db_url, min_size=2, max_size=10)
        print(f"[OK] Connected to database")

    async def close(self):
        """Close database connection pool"""
        if self.pool:
            await self.pool.close()

    async def extract_all(self):
        """Main extraction pipeline"""
        print("\n" + "="*60)
        print("CARBONCRAFT PATTERN EXTRACTION")
        print("Phase 2: Extracting Winning and Losing Patterns")
        print("="*60 + "\n")

        # Clear previous patterns
        await self.clear_previous_patterns()

        # Extract winning patterns from converted conversations
        await self.extract_winning_patterns()

        # Extract losing patterns from lost conversations
        await self.extract_losing_patterns()

        # Save consolidated patterns
        await self.save_patterns()

        # Generate report
        await self.generate_pattern_report()

        print("\n[OK] Pattern extraction complete!")

    async def clear_previous_patterns(self):
        """Clear previous pattern data"""
        async with self.pool.acquire() as conn:
            await conn.execute("DELETE FROM winning_patterns_summary")
        print("[OK] Cleared previous pattern data")

    async def extract_winning_patterns(self):
        """Extract patterns from converted conversations"""
        print("\n[INFO] Extracting winning patterns from converted conversations...")

        query = """
        SELECT
            c.id as conversation_id,
            lca.objections_detected,
            lca.buying_signals_detected,
            lca.primary_language,
            lca.order_amount,
            (
                SELECT json_agg(
                    json_build_object(
                        'id', m.id,
                        'content', m.content,
                        'sender_type', m.sender_type::text,
                        'created_at', m.created_at
                    ) ORDER BY m.created_at
                )
                FROM messages m
                WHERE m.conversation_id = c.id
            ) as messages
        FROM conversations c
        JOIN live_conversation_analysis lca ON lca.conversation_id = c.id
        WHERE lca.outcome = 'CONVERTED'
        """

        async with self.pool.acquire() as conn:
            rows = await conn.fetch(query)

        converted_count = len(rows)
        print(f"[INFO] Found {converted_count} converted conversations")

        for row in rows:
            conv = dict(row)
            messages = conv['messages'] or []
            if not messages:
                continue

            if isinstance(messages, str):
                messages = json.loads(messages)

            # Extract opening patterns (first agent/AI message)
            for msg in messages[:5]:  # Check first 5 messages
                if msg['sender_type'] in ('agent', 'ai') and msg['content']:
                    content = msg['content'].strip()
                    if len(content) > 20:  # Skip very short messages
                        # Normalize and store
                        normalized = self._normalize_message(content)
                        self.patterns['winning_openings'][normalized] += 1
                        break

            # Extract closing patterns (messages near order confirmation)
            # Look for messages containing order/payment keywords
            for i, msg in enumerate(messages):
                if msg['sender_type'] in ('agent', 'ai') and msg['content']:
                    content = msg['content'].lower()
                    if re.search(r'\b(payment|order|confirm|advance|proceed|razorpay|link)\b', content):
                        # Get the previous agent message as the "setup"
                        prev_agent_msgs = [m for m in messages[:i]
                                          if m['sender_type'] in ('agent', 'ai')
                                          and m['content']]
                        if prev_agent_msgs:
                            setup_msg = prev_agent_msgs[-1]['content'].strip()
                            if len(setup_msg) > 20:
                                normalized = self._normalize_message(setup_msg)
                                self.patterns['winning_closings'][normalized] += 1
                        break

            # Extract objection handling patterns
            objections = conv['objections_detected'] or []
            for objection in objections:
                # Find where the objection was raised and how it was handled
                handler = self._find_objection_handler(messages, objection)
                if handler:
                    self.patterns['objection_handlers'][objection].append({
                        'customer_objection': handler['customer_msg'],
                        'agent_response': handler['agent_response'],
                        'language': conv['primary_language'],
                        'converted': True,
                    })

        print(f"[OK] Extracted {len(self.patterns['winning_openings'])} unique opening patterns")
        print(f"[OK] Extracted {len(self.patterns['winning_closings'])} unique closing patterns")

    async def extract_losing_patterns(self):
        """Extract patterns from lost conversations"""
        print("\n[INFO] Extracting losing patterns...")

        query = """
        SELECT
            c.id as conversation_id,
            lca.outcome,
            lca.objections_detected,
            lca.final_stage,
            lca.primary_language,
            (
                SELECT json_agg(
                    json_build_object(
                        'id', m.id,
                        'content', m.content,
                        'sender_type', m.sender_type::text,
                        'created_at', m.created_at
                    ) ORDER BY m.created_at
                )
                FROM messages m
                WHERE m.conversation_id = c.id
            ) as messages
        FROM conversations c
        JOIN live_conversation_analysis lca ON lca.conversation_id = c.id
        WHERE lca.outcome != 'CONVERTED'
        AND lca.total_messages >= 3
        """

        async with self.pool.acquire() as conn:
            rows = await conn.fetch(query)

        lost_count = len(rows)
        print(f"[INFO] Found {lost_count} lost conversations with 3+ messages")

        for row in rows:
            conv = dict(row)
            messages = conv['messages'] or []
            if not messages:
                continue

            if isinstance(messages, str):
                messages = json.loads(messages)

            # Find drop-off point (last customer message)
            customer_msgs = [m for m in messages if m['sender_type'] == 'customer' and m['content']]
            if customer_msgs:
                last_customer_msg = customer_msgs[-1]['content']
                stage = conv['final_stage']
                self.patterns['drop_off_points'][stage].append({
                    'message': last_customer_msg[:200],
                    'objections': conv['objections_detected'] or [],
                    'outcome': conv['outcome'],
                })

            # Extract failed objection handling
            objections = conv['objections_detected'] or []
            for objection in objections:
                handler = self._find_objection_handler(messages, objection)
                if handler:
                    self.patterns['failed_objection_handlers'][objection].append({
                        'customer_objection': handler['customer_msg'],
                        'agent_response': handler['agent_response'],
                        'language': conv['primary_language'],
                        'converted': False,
                    })

        print(f"[OK] Found {sum(len(v) for v in self.patterns['drop_off_points'].values())} drop-off points")
        print(f"[OK] Found {sum(len(v) for v in self.patterns['failed_objection_handlers'].values())} failed objection handlers")

    def _normalize_message(self, msg: str) -> str:
        """Normalize message for pattern matching"""
        # Truncate long messages
        msg = msg[:300]
        # Remove extra whitespace
        msg = re.sub(r'\s+', ' ', msg).strip()
        return msg

    def _find_objection_handler(self, messages: List[Dict], objection_type: str) -> Optional[Dict]:
        """Find how an objection was handled in a conversation"""
        objection_patterns = {
            'PRICE': r'\b(expensive|mehnga|price|cost|budget|afford|kitna|rate)\b',
            'TRUST': r'\b(scam|fraud|fake|trust|bharosa|safe|real)\b',
            'NFC': r'\b(tap|nfc|contactless|swipe|chip)\b',
            'TIMING': r'\b(later|baad|soch|think|busy|time)\b',
            'AUTHORITY': r'\b(wife|husband|family|papa|mummy|ghar)\b',
            'COMPETITION': r'\b(amazon|flipkart|other|doosra)\b',
            'PAYMENT': r'\b(cod|cash|upi|emi|installment)\b',
            'DELIVERY': r'\b(delivery|shipping|kitne\s*din|kab)\b',
            'WARRANTY': r'\b(warranty|guarantee|damage|return)\b',
        }

        pattern = objection_patterns.get(objection_type, '')
        if not pattern:
            return None

        # Find customer message with objection
        for i, msg in enumerate(messages):
            if msg['sender_type'] == 'customer' and msg['content']:
                if re.search(pattern, msg['content'].lower(), re.I):
                    # Look for next agent response
                    for j in range(i + 1, min(i + 4, len(messages))):
                        if messages[j]['sender_type'] in ('agent', 'ai') and messages[j]['content']:
                            return {
                                'customer_msg': msg['content'][:200],
                                'agent_response': messages[j]['content'][:300],
                            }
        return None

    async def save_patterns(self):
        """Save extracted patterns to database"""
        print("\n[INFO] Saving patterns to database...")

        async with self.pool.acquire() as conn:
            # Save winning openings
            for msg, count in sorted(self.patterns['winning_openings'].items(), key=lambda x: -x[1])[:50]:
                await conn.execute("""
                    INSERT INTO winning_patterns_summary
                    (pattern_type, pattern_name, winning_message, sample_count, success_rate)
                    VALUES ($1, $2, $3, $4, $5)
                """, 'OPENING', 'Winning Opening', msg, count, 1.0)

            # Save winning closings
            for msg, count in sorted(self.patterns['winning_closings'].items(), key=lambda x: -x[1])[:50]:
                await conn.execute("""
                    INSERT INTO winning_patterns_summary
                    (pattern_type, pattern_name, winning_message, sample_count, success_rate)
                    VALUES ($1, $2, $3, $4, $5)
                """, 'CLOSING', 'Winning Closing', msg, count, 1.0)

            # Save objection handlers with success rates
            for objection_type, handlers in self.patterns['objection_handlers'].items():
                # Group by response and calculate success rate
                response_counts = defaultdict(lambda: {'converted': 0, 'total': 0})

                for h in handlers:
                    normalized = self._normalize_message(h['agent_response'])
                    response_counts[normalized]['converted'] += 1
                    response_counts[normalized]['total'] += 1

                # Also count failures for same objection type
                for h in self.patterns['failed_objection_handlers'].get(objection_type, []):
                    normalized = self._normalize_message(h['agent_response'])
                    response_counts[normalized]['total'] += 1

                # Save top handlers
                for response, counts in sorted(response_counts.items(),
                                              key=lambda x: x[1]['converted'],
                                              reverse=True)[:10]:
                    success_rate = counts['converted'] / max(counts['total'], 1)
                    await conn.execute("""
                        INSERT INTO winning_patterns_summary
                        (pattern_type, pattern_name, trigger_context, winning_message, sample_count, success_rate)
                        VALUES ($1, $2, $3, $4, $5, $6)
                    """, 'OBJECTION_HANDLER', f'{objection_type} Handler', objection_type, response,
                        counts['total'], success_rate)

        print(f"[OK] Saved patterns to database")

    async def generate_pattern_report(self):
        """Generate pattern report as markdown"""
        report = f"""# CARBONCRAFT PATTERN EXTRACTION REPORT
Generated: {datetime.now().isoformat()}

## 1. WINNING OPENING MESSAGES

These openings led to conversions (sorted by frequency):

"""
        for msg, count in sorted(self.patterns['winning_openings'].items(), key=lambda x: -x[1])[:10]:
            report += f"### Used {count} times\n```\n{msg}\n```\n\n"

        report += "\n## 2. WINNING CLOSING TECHNIQUES\n\nMessages that preceded successful order confirmations:\n\n"
        for msg, count in sorted(self.patterns['winning_closings'].items(), key=lambda x: -x[1])[:10]:
            report += f"### Used {count} times\n```\n{msg}\n```\n\n"

        report += "\n## 3. OBJECTION HANDLING SUCCESS\n\n"
        for objection_type, handlers in self.patterns['objection_handlers'].items():
            report += f"### {objection_type} Objection\n\n"
            report += f"Total successful handlers: {len(handlers)}\n\n"

            # Show top 3 examples
            for i, h in enumerate(handlers[:3], 1):
                report += f"**Example {i}:**\n"
                report += f"- Customer: _{h['customer_objection'][:100]}..._\n"
                report += f"- Response: `{h['agent_response'][:150]}...`\n\n"

        report += "\n## 4. DROP-OFF ANALYSIS\n\n"
        for stage, dropoffs in self.patterns['drop_off_points'].items():
            report += f"### Stage: {stage} ({len(dropoffs)} conversations)\n\n"
            for d in dropoffs[:5]:
                report += f"- Last message: _{d['message'][:80]}..._\n"
                report += f"  - Objections: {d['objections']}\n"
                report += f"  - Outcome: {d['outcome']}\n\n"

        report += "\n## 5. FAILED OBJECTION HANDLING\n\n"
        for objection_type, handlers in self.patterns['failed_objection_handlers'].items():
            report += f"### {objection_type} (Failed {len(handlers)} times)\n\n"
            for i, h in enumerate(handlers[:3], 1):
                report += f"**Failed Example {i}:**\n"
                report += f"- Customer: _{h['customer_objection'][:100]}..._\n"
                report += f"- Response: `{h['agent_response'][:150]}...`\n\n"

        # Save report - use /tmp for container execution
        report_path = '/tmp/PATTERN_EXTRACTION_REPORT.md'
        with open(report_path, 'w') as f:
            f.write(report)

        print(f"[OK] Pattern report saved to {report_path}")


async def main():
    # Get database URL from environment
    db_url = os.environ.get('DATABASE_URL', '')

    if 'postgresql+asyncpg://' in db_url:
        db_url = db_url.replace('postgresql+asyncpg://', 'postgresql://')

    if not db_url or db_url == 'postgresql://':
        user = os.environ.get('POSTGRES_USER', 'carboncraft')
        password = os.environ.get('POSTGRES_PASSWORD', '')
        host = os.environ.get('POSTGRES_HOST', 'postgres')
        port = os.environ.get('POSTGRES_PORT', '5432')
        db = os.environ.get('POSTGRES_DB', 'carboncraft_db')
        db_url = f'postgresql://{user}:{password}@{host}:{port}/{db}'

    print(f"[INFO] Connecting to database...")

    extractor = PatternExtractor(db_url)

    try:
        await extractor.connect()
        await extractor.extract_all()
    except Exception as e:
        print(f"[ERROR] Pattern extraction failed: {e}")
        import traceback
        traceback.print_exc()
        raise
    finally:
        await extractor.close()


if __name__ == "__main__":
    asyncio.run(main())

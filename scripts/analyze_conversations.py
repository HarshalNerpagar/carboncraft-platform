#!/usr/bin/env python3
"""
CarbonCraft Conversation Intelligence System
Phase 1: Deep Analysis of 4,000+ Customer Conversations

This script analyzes all live WhatsApp conversations to extract:
- Conversion outcomes (CONVERTED, LOST_PRICE, LOST_TRUST, etc.)
- Objection detection and resolution status
- Buying signals
- Response time metrics
- Agent mistakes
- Conversation stages

Usage:
    docker exec carboncraft_backend python /opt/carboncraft/scripts/analyze_conversations.py
"""

import asyncio
import re
import os
import sys
import json
from datetime import datetime, timedelta
from collections import defaultdict
from typing import Dict, List, Optional, Tuple, Any
from uuid import UUID

# Add the app directory to path for imports
sys.path.insert(0, '/opt/carboncraft/backend')

import asyncpg


# =============================================================================
# DETECTION PATTERNS
# =============================================================================

OBJECTION_PATTERNS = {
    'PRICE': [
        r'\b(expensive|mehnga|mehenga|price\s*zyada|costly|budget\s*nahi|afford\s*nahi)\b',
        r'\b(itna\s*mahanga|paisa\s*nahi|kharcha|sasta|cheap\s*option|discount|offer)\b',
        r'\b(kitna\s*price|price\s*kam|price\s*karo|bahut\s*zyada|too\s*much)\b',
    ],
    'TRUST': [
        r'\b(scam|fraud|fake|real\s*hai|original|trust|bharosa|genuine|pakka)\b',
        r'\b(safe\s*hai|security|data|hack|risk|dhoka|thug)\b',
        r'\b(legit|legitimate|company|registered|verify)\b',
    ],
    'NFC': [
        r'\b(tap\s*to\s*pay|contactless|nfc|tap\s*nahi|touch\s*to\s*pay)\b',
        r'\b(swipe\s*karna|insert\s*karna|chip\s*work|tap\s*chalega)\b',
    ],
    'TIMING': [
        r'\b(sochke\s*batata|sochta\s*hoon|baad\s*mein|later|abhi\s*nahi|time\s*nahi|busy)\b',
        r'\b(next\s*month|next\s*week|diwali|holi|kal|parso|phir\s*batata)\b',
    ],
    'AUTHORITY': [
        r'\b(wife\s*se|husband\s*se|family\s*se|ghar\s*pe|papa\s*se|mummy\s*se|spouse)\b',
        r'\b(permission|allow|ghar\s*wale|puch\s*ke|consult)\b',
    ],
    'COMPETITION': [
        r'\b(amazon|flipkart|other\s*site|kahin\s*aur|cheaper\s*option|competitor)\b',
        r'\b(doosri\s*jagah|comparison|alternative|dusra\s*option)\b',
    ],
    'PAYMENT': [
        r'\b(cod|cash\s*on\s*delivery|upi\s*nahi|card\s*nahi|payment\s*method)\b',
        r'\b(emi|installment|finance|loan|monthly)\b',
    ],
    'DELIVERY': [
        r'\b(kitne\s*din|delivery\s*time|kab\s*aayega|shipping|dispatch)\b',
        r'\b(location|city|pincode|deliver\s*nahi|remote\s*area)\b',
    ],
    'WARRANTY': [
        r'\b(warranty|guarantee|damage|break|kharab|return\s*policy)\b',
        r'\b(chip\s*damage|bank\s*warranty|void|replacement)\b',
    ],
    'QUALITY': [
        r'\b(quality|material|metal|plastic|cheap\s*look|durability)\b',
        r'\b(rust|scratch|weight|heavy|light|finish)\b',
    ],
}

BUYING_SIGNALS = {
    'VERY_HOT': [
        r'\b(how\s*much|price\s*kya|kitna\s*hai|cost|rate\s*kya)\b',
        r'\b(how\s*to\s*order|order\s*kaise|buy\s*kaise|payment\s*link|pay\s*karna)\b',
        r'\b(kab\s*milega|delivery\s*kab|kitne\s*din|advance\s*kitna)\b',
        r'\b(order\s*confirm|book\s*karo|proceed|done|final|pakka)\b',
    ],
    'HOT': [
        r'\b(customize|naam|name\s*engrave|design|personalize)\b',
        r'\b(emi\s*available|installment|finance\s*option)\b',
        r'\b(color|colour|finish|material|matte|glossy|gold)\b',
        r'\b(sample|photo|image|dekho|dikhao|example)\b',
    ],
    'WARM': [
        r'\b(review|feedback|customer|testimonial|rating)\b',
        r'\b(warranty|guarantee|return|exchange)\b',
        r'\b(process\s*kya|kaise\s*hota|steps|procedure)\b',
        r'\b(more\s*info|details|batao|explain)\b',
    ],
}

STAGE_INDICATORS = {
    'INQUIRY': r'\b(hi|hello|info|details|batao|janana|kya\s*hai)\b',
    'INTEREST': r'\b(achha|interesting|looks\s*good|nice|badiya|wah|mast)\b',
    'CONSIDERATION': r'\b(price|cost|compare|options|color|design|soch)\b',
    'INTENT': r'\b(want|chahiye|lena\s*hai|order|buy|kharidna)\b',
    'EVALUATION': r'\b(sochta|think|family|compare|decide)\b',
}

LANGUAGE_PATTERNS = {
    'HINDI': r'[अ-ह]',
    'HINGLISH': r'\b(kya|hai|ho|nahi|aur|bhai|sir|ji|achha|theek|haan|mujhe|aapka|kaise|kaisa|batao|chahiye)\b',
}

MISTAKE_PATTERNS = {
    'NO_GREETING': r'^(price|cost|rate|kitna)',  # First message jumps to price without greeting
    'INFO_OVERLOAD': r'.{500,}',  # Very long messages that overwhelm
    'NO_QUESTION': r'^[^?]*$',  # Response without asking engaging question
}


# =============================================================================
# ANALYZER CLASS
# =============================================================================

class ConversationAnalyzer:
    def __init__(self, db_url: str):
        self.db_url = db_url
        self.pool: Optional[asyncpg.Pool] = None
        self.stats = {
            'total': 0,
            'converted': 0,
            'lost': 0,
            'objections': defaultdict(int),
            'buying_signals': defaultdict(int),
            'stages': defaultdict(int),
            'languages': defaultdict(int),
            'mistakes': defaultdict(int),
        }

    async def connect(self):
        """Establish database connection pool"""
        self.pool = await asyncpg.create_pool(self.db_url, min_size=2, max_size=10)
        print(f"[OK] Connected to database")

    async def close(self):
        """Close database connection pool"""
        if self.pool:
            await self.pool.close()

    async def analyze_all(self):
        """Main analysis pipeline"""
        print("\n" + "="*60)
        print("CARBONCRAFT CONVERSATION INTELLIGENCE SYSTEM")
        print("Phase 1: Deep Mining of Customer Conversations")
        print("="*60 + "\n")

        # Clear previous analysis
        await self.clear_previous_analysis()

        # Fetch all conversations
        conversations = await self.fetch_all_conversations()
        self.stats['total'] = len(conversations)
        print(f"[INFO] Loaded {len(conversations)} conversations for analysis\n")

        # Analyze in batches
        batch_size = 100
        for i in range(0, len(conversations), batch_size):
            batch = conversations[i:i + batch_size]
            await self.analyze_batch(batch)
            print(f"[PROGRESS] Analyzed {min(i + batch_size, len(conversations))}/{len(conversations)} conversations")

        # Generate summary
        await self.generate_summary()

        return self.stats

    async def clear_previous_analysis(self):
        """Clear previous analysis data"""
        async with self.pool.acquire() as conn:
            await conn.execute("DELETE FROM agent_mistakes")
            await conn.execute("DELETE FROM detected_objections")
            await conn.execute("DELETE FROM live_conversation_analysis")
            await conn.execute("DELETE FROM winning_patterns_summary")
        print("[OK] Cleared previous analysis data")

    async def fetch_all_conversations(self) -> List[Dict]:
        """Fetch all conversations with their messages and order status"""
        query = """
        SELECT
            c.id as conversation_id,
            c.customer_id,
            c.status as conv_status,
            c.started_at,
            c.ended_at,
            c.ai_handled,
            c.needs_attention,
            c.tags,
            cust.name as customer_name,
            cust.phone as customer_phone,
            cust.is_converted,
            (
                SELECT o.id FROM orders o
                WHERE o.customer_id = c.customer_id
                AND o.status NOT IN ('cancelled')
                ORDER BY o.created_at DESC
                LIMIT 1
            ) as order_id,
            (
                SELECT o.amount FROM orders o
                WHERE o.customer_id = c.customer_id
                AND o.status NOT IN ('cancelled')
                ORDER BY o.created_at DESC
                LIMIT 1
            ) as order_amount,
            (
                SELECT json_agg(
                    json_build_object(
                        'id', m.id,
                        'content', m.content,
                        'sender_type', m.sender_type::text,
                        'created_at', m.created_at,
                        'message_type', m.message_type::text
                    ) ORDER BY m.created_at
                )
                FROM messages m
                WHERE m.conversation_id = c.id
            ) as messages
        FROM conversations c
        JOIN customers cust ON cust.id = c.customer_id
        WHERE EXISTS (SELECT 1 FROM messages m WHERE m.conversation_id = c.id)
        ORDER BY c.started_at DESC
        """

        async with self.pool.acquire() as conn:
            rows = await conn.fetch(query)

        return [dict(row) for row in rows]

    async def analyze_batch(self, conversations: List[Dict]):
        """Analyze a batch of conversations"""
        for conv in conversations:
            analysis = await self.analyze_single_conversation(conv)
            await self.save_analysis(analysis)

    async def analyze_single_conversation(self, conv: Dict) -> Dict:
        """Deep analysis of a single conversation"""
        import json

        messages_raw = conv['messages']
        if isinstance(messages_raw, str):
            messages = json.loads(messages_raw)
        else:
            messages = messages_raw or []

        if not messages:
            return self._empty_analysis(conv)

        # Separate by sender type
        customer_msgs = [m for m in messages if m['sender_type'] == 'customer']
        agent_msgs = [m for m in messages if m['sender_type'] == 'agent']
        ai_msgs = [m for m in messages if m['sender_type'] == 'ai']

        # Get all text for analysis
        customer_text = ' '.join([m['content'] or '' for m in customer_msgs]).lower()
        agent_text = ' '.join([m['content'] or '' for m in agent_msgs + ai_msgs]).lower()
        all_text = customer_text + ' ' + agent_text

        # Detect objections
        objections = self._detect_objections(customer_text)

        # Detect buying signals
        signals = self._detect_buying_signals(customer_text)

        # Calculate response times
        response_metrics = self._calculate_response_times(messages)

        # Detect language
        language = self._detect_language(customer_text)

        # Determine conversation stage
        final_stage = self._determine_stage(all_text, conv.get('order_id') is not None)

        # Identify mistakes
        mistakes = self._identify_mistakes(messages, response_metrics, conv.get('order_id') is not None)

        # Determine outcome
        if conv.get('order_id'):
            outcome = 'CONVERTED'
            self.stats['converted'] += 1
        elif objections:
            # Determine primary reason for loss
            if 'PRICE' in objections:
                outcome = 'LOST_PRICE'
            elif 'TRUST' in objections:
                outcome = 'LOST_TRUST'
            elif 'TIMING' in objections or 'AUTHORITY' in objections:
                outcome = 'LOST_TIMING'
            elif 'COMPETITION' in objections:
                outcome = 'LOST_COMPETITION'
            else:
                outcome = 'LOST_OBJECTION'
            self.stats['lost'] += 1
        elif len(customer_msgs) < 3:
            outcome = 'GHOSTED_EARLY'
            self.stats['lost'] += 1
        else:
            outcome = 'GHOSTED'
            self.stats['lost'] += 1

        # Update stats
        for obj in objections:
            self.stats['objections'][obj] += 1
        for sig in signals:
            self.stats['buying_signals'][sig] += 1
        self.stats['stages'][final_stage] += 1
        self.stats['languages'][language] += 1
        for m in mistakes:
            self.stats['mistakes'][m['type']] += 1

        # Check for price discussion and payment link
        reached_price = bool(re.search(r'\b(price|₹|rs\.?|inr|2999|3999|4999|5999)\b', all_text, re.I))
        payment_link_sent = bool(re.search(r'\b(payment\s*link|razorpay|pay\.google|phonepe|paytm)\b', agent_text, re.I))

        # Calculate duration
        first_msg_time = messages[0]['created_at']
        last_msg_time = messages[-1]['created_at']
        if isinstance(first_msg_time, str):
            first_msg_time = datetime.fromisoformat(first_msg_time.replace('Z', '+00:00'))
        if isinstance(last_msg_time, str):
            last_msg_time = datetime.fromisoformat(last_msg_time.replace('Z', '+00:00'))

        duration_hours = (last_msg_time - first_msg_time).total_seconds() / 3600

        return {
            'conversation_id': str(conv['conversation_id']),
            'customer_id': str(conv['customer_id']),
            'outcome': outcome,
            'order_id': str(conv['order_id']) if conv.get('order_id') else None,
            'order_amount': float(conv['order_amount']) if conv.get('order_amount') else None,
            'total_messages': len(messages),
            'customer_messages': len(customer_msgs),
            'agent_messages': len(agent_msgs),
            'ai_messages': len(ai_msgs),
            'first_message_at': first_msg_time,
            'last_message_at': last_msg_time,
            'conversation_duration_hours': duration_hours,
            'avg_response_time_seconds': response_metrics['avg_seconds'],
            'max_response_gap_hours': response_metrics['max_gap_hours'],
            'customer_initiated': messages[0]['sender_type'] == 'customer',
            'reached_price_discussion': reached_price,
            'payment_link_sent': payment_link_sent,
            'primary_language': language,
            'objections_detected': objections,
            'buying_signals_detected': signals,
            'objections_resolved': outcome == 'CONVERTED' and len(objections) > 0,
            'final_stage': final_stage,
            'is_hot_lead': 'VERY_HOT' in signals or 'HOT' in signals,
            'needs_followup': outcome.startswith('GHOSTED') and len(signals) > 0,
            'human_escalated': conv.get('needs_attention', False),
            'mistakes': mistakes,
        }

    def _detect_objections(self, text: str) -> List[str]:
        """Detect objection types from text"""
        detected = []
        for objection_type, patterns in OBJECTION_PATTERNS.items():
            for pattern in patterns:
                if re.search(pattern, text, re.IGNORECASE):
                    detected.append(objection_type)
                    break
        return detected

    def _detect_buying_signals(self, text: str) -> List[str]:
        """Detect buying signal strength"""
        detected = []
        for signal_level, patterns in BUYING_SIGNALS.items():
            for pattern in patterns:
                if re.search(pattern, text, re.IGNORECASE):
                    detected.append(signal_level)
                    break
        return detected

    def _calculate_response_times(self, messages: List[Dict]) -> Dict:
        """Calculate response time metrics"""
        response_times = []
        max_gap = 0

        for i in range(1, len(messages)):
            prev = messages[i-1]
            curr = messages[i]

            prev_time = prev['created_at']
            curr_time = curr['created_at']

            if isinstance(prev_time, str):
                prev_time = datetime.fromisoformat(prev_time.replace('Z', '+00:00'))
            if isinstance(curr_time, str):
                curr_time = datetime.fromisoformat(curr_time.replace('Z', '+00:00'))

            gap = (curr_time - prev_time).total_seconds()

            # If customer sent, then agent responded
            if prev['sender_type'] == 'customer' and curr['sender_type'] in ('agent', 'ai'):
                response_times.append(gap)

            max_gap = max(max_gap, gap)

        return {
            'avg_seconds': sum(response_times) / len(response_times) if response_times else 0,
            'max_gap_hours': max_gap / 3600,
            'response_count': len(response_times),
        }

    def _detect_language(self, text: str) -> str:
        """Detect primary language used"""
        # Check for Hindi script
        if re.search(LANGUAGE_PATTERNS['HINDI'], text):
            return 'HINDI'

        # Check for Hinglish patterns
        hinglish_matches = len(re.findall(LANGUAGE_PATTERNS['HINGLISH'], text, re.I))
        if hinglish_matches >= 3:
            return 'HINGLISH'

        return 'ENGLISH'

    def _determine_stage(self, text: str, has_order: bool) -> str:
        """Determine the final stage of conversation"""
        if has_order:
            return 'PURCHASED'

        # Check stages in reverse order (most advanced first)
        stage_order = ['INTENT', 'EVALUATION', 'CONSIDERATION', 'INTEREST', 'INQUIRY']

        for stage in stage_order:
            pattern = STAGE_INDICATORS.get(stage)
            if pattern and re.search(pattern, text, re.I):
                return stage

        return 'INQUIRY'

    def _identify_mistakes(self, messages: List[Dict], response_metrics: Dict, converted: bool) -> List[Dict]:
        """Identify agent mistakes in the conversation"""
        mistakes = []

        # Slow response (> 5 minutes average)
        if response_metrics['avg_seconds'] > 300:
            mistakes.append({
                'type': 'SLOW_RESPONSE',
                'description': f"Average response time was {response_metrics['avg_seconds']/60:.1f} minutes (target: <5 min)",
                'impact': 'HIGH',
            })

        # Very slow response (> 1 hour average)
        if response_metrics['avg_seconds'] > 3600:
            mistakes.append({
                'type': 'VERY_SLOW_RESPONSE',
                'description': f"Average response time was {response_metrics['avg_seconds']/3600:.1f} hours",
                'impact': 'CRITICAL',
            })

        # Long gaps (> 24 hours)
        if response_metrics['max_gap_hours'] > 24:
            mistakes.append({
                'type': 'NO_FOLLOWUP',
                'description': f"Gap of {response_metrics['max_gap_hours']:.1f} hours without follow-up",
                'impact': 'HIGH',
            })

        # Check for missed buying signals (if not converted)
        if not converted:
            customer_msgs = [m for m in messages if m['sender_type'] == 'customer']
            for i, msg in enumerate(customer_msgs):
                content = (msg['content'] or '').lower()

                # Price question not followed by close
                if re.search(r'\b(price|kitna|cost|rate|how\s*much)\b', content):
                    # Check subsequent messages
                    subsequent_agent = [m for m in messages
                                       if m['sender_type'] in ('agent', 'ai')
                                       and m['created_at'] > msg['created_at']]

                    has_close = any(
                        re.search(r'\b(payment|order|confirm|advance|proceed)\b',
                                 (m['content'] or '').lower())
                        for m in subsequent_agent
                    )

                    if not has_close:
                        mistakes.append({
                            'type': 'MISSED_BUYING_SIGNAL',
                            'description': 'Price inquiry not followed by close attempt',
                            'impact': 'HIGH',
                        })
                        break

        return mistakes

    def _empty_analysis(self, conv: Dict) -> Dict:
        """Return empty analysis for conversations with no messages"""
        return {
            'conversation_id': str(conv['conversation_id']),
            'customer_id': str(conv['customer_id']),
            'outcome': 'NO_MESSAGES',
            'order_id': None,
            'order_amount': None,
            'total_messages': 0,
            'customer_messages': 0,
            'agent_messages': 0,
            'ai_messages': 0,
            'first_message_at': None,
            'last_message_at': None,
            'conversation_duration_hours': 0,
            'avg_response_time_seconds': 0,
            'max_response_gap_hours': 0,
            'customer_initiated': False,
            'reached_price_discussion': False,
            'payment_link_sent': False,
            'primary_language': 'UNKNOWN',
            'objections_detected': [],
            'buying_signals_detected': [],
            'objections_resolved': False,
            'final_stage': 'UNKNOWN',
            'is_hot_lead': False,
            'needs_followup': False,
            'human_escalated': False,
            'mistakes': [],
        }

    async def save_analysis(self, analysis: Dict):
        """Save analysis results to database"""
        async with self.pool.acquire() as conn:
            # Upsert main analysis
            await conn.execute("""
                INSERT INTO live_conversation_analysis (
                    conversation_id, customer_id, outcome, order_id, order_amount,
                    total_messages, customer_messages, agent_messages, ai_messages,
                    first_message_at, last_message_at, conversation_duration_hours,
                    avg_response_time_seconds, max_response_gap_hours,
                    customer_initiated, reached_price_discussion, payment_link_sent,
                    primary_language, objections_detected, buying_signals_detected,
                    objections_resolved, final_stage, is_hot_lead, needs_followup,
                    human_escalated, mistakes_detected, analyzed_at
                ) VALUES (
                    $1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14,
                    $15, $16, $17, $18, $19, $20, $21, $22, $23, $24, $25, $26, NOW()
                )
                ON CONFLICT (conversation_id) DO UPDATE SET
                    outcome = EXCLUDED.outcome,
                    order_id = EXCLUDED.order_id,
                    order_amount = EXCLUDED.order_amount,
                    total_messages = EXCLUDED.total_messages,
                    customer_messages = EXCLUDED.customer_messages,
                    agent_messages = EXCLUDED.agent_messages,
                    ai_messages = EXCLUDED.ai_messages,
                    avg_response_time_seconds = EXCLUDED.avg_response_time_seconds,
                    max_response_gap_hours = EXCLUDED.max_response_gap_hours,
                    objections_detected = EXCLUDED.objections_detected,
                    buying_signals_detected = EXCLUDED.buying_signals_detected,
                    final_stage = EXCLUDED.final_stage,
                    is_hot_lead = EXCLUDED.is_hot_lead,
                    mistakes_detected = EXCLUDED.mistakes_detected,
                    analyzed_at = NOW()
            """,
                analysis['conversation_id'],
                analysis['customer_id'],
                analysis['outcome'],
                analysis['order_id'],
                analysis['order_amount'],
                analysis['total_messages'],
                analysis['customer_messages'],
                analysis['agent_messages'],
                analysis['ai_messages'],
                analysis['first_message_at'],
                analysis['last_message_at'],
                analysis['conversation_duration_hours'],
                analysis['avg_response_time_seconds'],
                analysis['max_response_gap_hours'],
                analysis['customer_initiated'],
                analysis['reached_price_discussion'],
                analysis['payment_link_sent'],
                analysis['primary_language'],
                analysis['objections_detected'],
                analysis['buying_signals_detected'],
                analysis['objections_resolved'],
                analysis['final_stage'],
                analysis['is_hot_lead'],
                analysis['needs_followup'],
                analysis['human_escalated'],
                json.dumps(analysis['mistakes']),
            )

            # Save mistakes
            for mistake in analysis['mistakes']:
                await conn.execute("""
                    INSERT INTO agent_mistakes (conversation_id, mistake_type, description, impact)
                    VALUES ($1, $2, $3, $4)
                """,
                    analysis['conversation_id'],
                    mistake['type'],
                    mistake['description'],
                    mistake['impact']
                )

    async def generate_summary(self):
        """Generate and print analysis summary"""
        print("\n" + "="*60)
        print("ANALYSIS SUMMARY")
        print("="*60)

        print(f"\n## Conversation Outcomes")
        print(f"Total Analyzed: {self.stats['total']}")
        print(f"Converted: {self.stats['converted']} ({self.stats['converted']/max(self.stats['total'],1)*100:.2f}%)")
        print(f"Lost: {self.stats['lost']} ({self.stats['lost']/max(self.stats['total'],1)*100:.2f}%)")

        print(f"\n## Objection Frequency")
        for obj, count in sorted(self.stats['objections'].items(), key=lambda x: -x[1]):
            pct = count / max(self.stats['total'], 1) * 100
            print(f"  {obj}: {count} ({pct:.1f}%)")

        print(f"\n## Buying Signals Detected")
        for sig, count in sorted(self.stats['buying_signals'].items(), key=lambda x: -x[1]):
            pct = count / max(self.stats['total'], 1) * 100
            print(f"  {sig}: {count} ({pct:.1f}%)")

        print(f"\n## Conversation Stages (Final)")
        for stage, count in sorted(self.stats['stages'].items(), key=lambda x: -x[1]):
            pct = count / max(self.stats['total'], 1) * 100
            print(f"  {stage}: {count} ({pct:.1f}%)")

        print(f"\n## Language Distribution")
        for lang, count in sorted(self.stats['languages'].items(), key=lambda x: -x[1]):
            pct = count / max(self.stats['total'], 1) * 100
            print(f"  {lang}: {count} ({pct:.1f}%)")

        print(f"\n## Agent Mistakes")
        for mtype, count in sorted(self.stats['mistakes'].items(), key=lambda x: -x[1]):
            print(f"  {mtype}: {count}")

        print("\n" + "="*60)
        print("[OK] Analysis complete! Data saved to live_conversation_analysis table")
        print("="*60 + "\n")


# =============================================================================
# MAIN ENTRY POINT
# =============================================================================

async def main():
    # Get database URL from environment or construct it
    db_url = os.environ.get('DATABASE_URL', '')

    # Convert asyncpg format if needed
    if 'postgresql+asyncpg://' in db_url:
        db_url = db_url.replace('postgresql+asyncpg://', 'postgresql://')

    # Fallback: construct from individual vars
    if not db_url or db_url == 'postgresql://':
        user = os.environ.get('POSTGRES_USER', 'carboncraft')
        password = os.environ.get('POSTGRES_PASSWORD', '')
        host = os.environ.get('POSTGRES_HOST', 'postgres')
        port = os.environ.get('POSTGRES_PORT', '5432')
        db = os.environ.get('POSTGRES_DB', 'carboncraft_db')
        db_url = f'postgresql://{user}:{password}@{host}:{port}/{db}'

    print(f"[INFO] Connecting to database...")

    analyzer = ConversationAnalyzer(db_url)

    try:
        await analyzer.connect()
        stats = await analyzer.analyze_all()
        return stats
    except Exception as e:
        print(f"[ERROR] Analysis failed: {e}")
        import traceback
        traceback.print_exc()
        raise
    finally:
        await analyzer.close()


if __name__ == "__main__":
    asyncio.run(main())

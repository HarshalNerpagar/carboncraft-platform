"""
CLI-based Session Manager for Claude Agent.

Uses Claude Code CLI (free with Claude Max subscription) instead of claude-agent-sdk.
Manages sessions via Redis mapping phone numbers to CLI session UUIDs.

Enhanced with Reasoning-First Architecture:
- Extended thinking with scratchpad processing
- Query complexity analysis for token budget allocation
- Multi-agent cognitive roles
- ReAct framework integration
- Psychological reasoning with ethical guardrails
"""

import asyncio
import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import AsyncIterator, Dict, List, Optional, Any
from uuid import UUID, uuid4

import httpx
import redis.asyncio as redis
import structlog

from .config import settings
from .dynamic_prompt_builder import DynamicPromptBuilder

# Reasoning module imports
from .reasoning import (
    ScratchpadStreamProcessor,
    QueryComplexityAnalyzer,
    ComplexityLevel,
    CognitiveRoleManager,
    PsychologyEngine,
    EthicalGuardrails,
    ReasoningCache,
)
from .utils.sanitizer import sanitize_internal_tags, sanitize_message

logger = structlog.get_logger(__name__)


@dataclass
class CLISessionInfo:
    """Session information for CLI-based conversations."""
    phone: str
    session_id: str  # CLI session UUID
    customer_id: Optional[UUID] = None
    conversation_id: Optional[UUID] = None
    customer_name: Optional[str] = None
    created_at: datetime = None
    last_activity: datetime = None
    turn_count: int = 0
    is_responding: bool = False

    # Reasoning state (preserved across turns)
    rejection_count: int = 0
    last_complexity_level: Optional[str] = None
    last_emotional_state: Optional[str] = None
    conversation_history: List[Dict] = field(default_factory=list)

    def __post_init__(self):
        if self.created_at is None:
            self.created_at = datetime.now(timezone.utc)
        if self.last_activity is None:
            self.last_activity = datetime.now(timezone.utc)

    def add_to_history(self, sender: str, content: str):
        """Add message to conversation history (for reasoning context)."""
        self.conversation_history.append({
            "sender": sender,
            "content": content[:500],  # Limit stored content
            "timestamp": datetime.now(timezone.utc).isoformat()
        })
        # Keep only last 10 messages for memory efficiency
        if len(self.conversation_history) > 10:
            self.conversation_history = self.conversation_history[-10:]


class CLISessionManager:
    """
    Manages Claude CLI sessions for WhatsApp conversations.

    Enhanced with Reasoning-First Architecture:
    - Uses subprocess calls to `claude` CLI instead of SDK client
    - Session state persisted via CLI's built-in session management
    - Redis maps phone numbers to CLI session UUIDs
    - Extended thinking with scratchpad processing
    - Query complexity analysis for token budget allocation
    - Psychological reasoning with ethical guardrails
    """

    def __init__(self, redis_client: redis.Redis):
        self.redis = redis_client
        self._sessions: Dict[str, CLISessionInfo] = {}
        self._cli_path = self._find_claude_cli()
        self._mcp_config_path = settings.mcp_config_path
        self._prompt_builder = DynamicPromptBuilder(
            backend_url=settings.backend_url,
            internal_api_key=settings.internal_api_key
        )

        # Initialize reasoning components
        self._scratchpad_processor = ScratchpadStreamProcessor()
        self._complexity_analyzer = QueryComplexityAnalyzer()
        self._role_manager = CognitiveRoleManager()
        self._psychology_engine = PsychologyEngine()
        self._ethical_guardrails = EthicalGuardrails()
        self._reasoning_cache: Optional[ReasoningCache] = None

        # Feature flag for reasoning pipeline (can be disabled via config)
        self._reasoning_enabled = getattr(settings, 'reasoning_enabled', True)

    def _find_claude_cli(self) -> str:
        """Find the Claude CLI executable."""
        search_paths = [
            "/usr/local/bin/claude",
            "/usr/bin/claude",
            "/app/node_modules/.bin/claude",
            os.path.expanduser("~/.npm-global/bin/claude"),
        ]

        for path in search_paths:
            if os.path.isfile(path) and os.access(path, os.X_OK):
                logger.info("Found Claude CLI", path=path)
                return path

        # Fall back to PATH
        logger.info("Using claude from PATH")
        return "claude"

    def _redis_session_key(self, phone: str) -> str:
        """Get Redis key for session mapping."""
        return f"claude:cli:session:{phone}"

    async def _load_session_from_redis(self, phone: str) -> Optional[CLISessionInfo]:
        """Load session info from Redis."""
        key = self._redis_session_key(phone)
        data = await self.redis.get(key)

        if not data:
            return None

        try:
            session_data = json.loads(data)
            return CLISessionInfo(
                phone=phone,
                session_id=session_data.get("session_id"),
                customer_id=UUID(session_data["customer_id"]) if session_data.get("customer_id") else None,
                conversation_id=UUID(session_data["conversation_id"]) if session_data.get("conversation_id") else None,
                customer_name=session_data.get("customer_name"),
                created_at=datetime.fromisoformat(session_data["created_at"]) if session_data.get("created_at") else None,
                last_activity=datetime.fromisoformat(session_data["last_activity"]) if session_data.get("last_activity") else None,
                turn_count=session_data.get("turn_count", 0),
            )
        except Exception as e:
            logger.error("Failed to load session from Redis", phone=phone[-4:], error=str(e))
            return None

    async def _save_session_to_redis(self, session: CLISessionInfo):
        """Save session info to Redis."""
        key = self._redis_session_key(session.phone)
        ttl = (settings.session_idle_timeout_minutes + 5) * 60  # Extra 5 min buffer

        session_data = {
            "session_id": session.session_id,
            "customer_id": str(session.customer_id) if session.customer_id else None,
            "conversation_id": str(session.conversation_id) if session.conversation_id else None,
            "customer_name": session.customer_name,
            "created_at": session.created_at.isoformat() if session.created_at else None,
            "last_activity": session.last_activity.isoformat() if session.last_activity else None,
            "turn_count": session.turn_count,
        }

        await self.redis.setex(key, ttl, json.dumps(session_data))

    # ===========================================
    # Reasoning-First Architecture Components
    # ===========================================

    async def _analyze_message_complexity(
        self,
        message: str,
        session: CLISessionInfo,
        customer_profile: Optional[Dict] = None
    ) -> Dict[str, Any]:
        """
        Analyze message complexity to determine token budget and reasoning approach.

        Returns:
            Dict with complexity analysis including:
            - level: simple/moderate/complex/critical
            - token_budget: recommended token limit
            - requires_extended_thinking: bool
            - suggested_roles: list of cognitive roles
        """
        if not self._reasoning_enabled:
            return {"level": "moderate", "token_budget": 4096, "requires_extended_thinking": False}

        result = self._complexity_analyzer.analyze(
            message=message,
            conversation_history=session.conversation_history,
            customer_profile=customer_profile
        )

        session.last_complexity_level = result.level.value

        logger.debug(
            "Complexity analyzed",
            phone=session.phone[-4:],
            level=result.level.value,
            token_budget=result.token_budget,
            signals=result.signals.total_signal_count
        )

        return {
            "level": result.level.value,
            "token_budget": result.token_budget,
            "requires_extended_thinking": result.requires_extended_thinking,
            "suggested_roles": result.suggested_roles,
            "confidence": result.confidence,
            "reasoning": result.reasoning
        }

    async def _analyze_psychology(
        self,
        message: str,
        session: CLISessionInfo,
        customer_profile: Optional[Dict] = None
    ) -> Dict[str, Any]:
        """
        Analyze customer psychology for influence strategy.

        Returns:
            Dict with psychology analysis including:
            - emotional_state: detected emotional state
            - decision_stage: where in buying journey
            - recommended_principles: Cialdini principles to use
            - approach: recommended communication approach
        """
        if not self._reasoning_enabled:
            return {"emotional_state": "neutral", "approach": "helpful"}

        analysis = self._psychology_engine.analyze(
            message=message,
            conversation_history=session.conversation_history,
            customer_profile=customer_profile
        )

        session.last_emotional_state = analysis.emotional_analysis.primary_state.value

        # Check for rejection signals
        if self._ethical_guardrails.detect_rejection(message):
            session.rejection_count += 1
            logger.info(
                "Rejection detected",
                phone=session.phone[-4:],
                rejection_count=session.rejection_count
            )

        return {
            "emotional_state": analysis.emotional_analysis.primary_state.value,
            "decision_stage": analysis.decision_stage.value,
            "recommended_principles": [p.value for p in analysis.recommended_principles],
            "blocked_principles": [p.value for p in analysis.blocked_principles],
            "approach": analysis.approach_recommendation,
            "tone": analysis.tone_recommendation,
            "engagement_level": analysis.emotional_analysis.engagement_level,
            "trust_level": analysis.emotional_analysis.trust_level,
            "region": analysis.detected_region.value if analysis.detected_region else None
        }

    def _build_reasoning_context(
        self,
        complexity: Dict[str, Any],
        psychology: Dict[str, Any],
        session: CLISessionInfo
    ) -> str:
        """
        Build reasoning context to inject into system prompt.

        This provides the AI with pre-analyzed context about the customer
        to enable better reasoning without re-analyzing.
        """
        context_parts = []

        # Turn-based discount authority (CRITICAL for pricing discipline)
        turn_count = session.turn_count
        if turn_count < 4:
            discount_authority = "NONE"
            discount_instruction = "⚠️ DISCOUNT GATING ACTIVE: Defend value first, NO discounts allowed yet!"
        elif turn_count == 4:
            discount_authority = "₹200 max"
            discount_instruction = "Authority scarcity phase - can offer up to ₹200 with price breakdown"
        else:
            discount_authority = "₹300 max"
            discount_instruction = "Final authority - can offer up to ₹300 with price breakdown"

        context_parts.append(
            f"## Discount Authority (Turn {turn_count})\n"
            f"Current Authority: {discount_authority}\n"
            f"{discount_instruction}"
        )

        # Complexity context
        if complexity.get("requires_extended_thinking"):
            context_parts.append(
                f"## Message Analysis\n"
                f"Complexity: {complexity.get('level', 'moderate').upper()}\n"
                f"Use extended thinking for this response.\n"
                f"Suggested approach: {complexity.get('reasoning', 'Standard response')}"
            )

        # Psychology context
        context_parts.append(
            f"## Customer Psychology\n"
            f"Emotional State: {psychology.get('emotional_state', 'neutral')}\n"
            f"Decision Stage: {psychology.get('decision_stage', 'unknown')}\n"
            f"Engagement Level: {psychology.get('engagement_level', 0.5):.1f}/1.0\n"
            f"Trust Level: {psychology.get('trust_level', 0.5):.1f}/1.0\n"
            f"Recommended Approach: {psychology.get('approach', 'Be helpful')}\n"
            f"Tone: {psychology.get('tone', 'professional')}"
        )

        # Influence principles
        recommended = psychology.get('recommended_principles', [])
        if recommended:
            context_parts.append(
                f"## Influence Principles (Use Ethically)\n"
                f"Recommended: {', '.join(recommended[:3])}"
            )

        blocked = psychology.get('blocked_principles', [])
        if blocked:
            context_parts.append(f"Blocked: {', '.join(blocked)}")

        # Regional adaptation
        region = psychology.get('region')
        if region:
            context_parts.append(f"Detected Region: {region}")

        # Rejection context
        if session.rejection_count > 0:
            context_parts.append(
                f"\n## ⚠️ Customer has rejected {session.rejection_count} time(s)\n"
                f"{'STOP SELLING - Use graceful exit' if session.rejection_count >= 2 else 'Be gentle, address underlying concern'}"
            )

        return "\n\n".join(context_parts)

    # ===========================================
    # Conversation Context Fetching (Database)
    # ===========================================

    async def _fetch_conversation_context(
        self,
        session: CLISessionInfo,
        message: str,
    ) -> Optional[Dict[str, Any]]:
        """
        Fetch conversation context from backend for returning users.

        Provides continuity across session timeouts by retrieving:
        - Rolling summary of previous conversation
        - Recent message history from database
        - Customer profile and order history

        This enables the AI to continue conversations naturally without
        re-greeting or asking information it already knows.

        Args:
            session: Current CLI session info
            message: Current customer message

        Returns:
            Dict with context if available, None otherwise
        """
        if not session.conversation_id:
            return None

        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.post(
                    f"{settings.backend_url}/api/internal/get-context",
                    json={
                        "conversation_id": str(session.conversation_id),
                        "customer_id": str(session.customer_id) if session.customer_id else None,
                        "phone": session.phone,
                        "current_message": message,
                        "max_messages": 10,
                        "include_orders": True,
                    },
                    headers={"X-API-Key": settings.internal_api_key},
                )

                if response.status_code == 200:
                    data = response.json()
                    if data.get("success") and data.get("context"):
                        logger.info(
                            "Conversation context fetched",
                            phone=session.phone[-4:],
                            is_returning=data["context"].get("is_returning_user", False),
                            message_count=data["context"].get("message_count", 0),
                            token_estimate=data.get("token_estimate", 0),
                        )
                        return data["context"]
                else:
                    logger.warning(
                        "Context fetch returned non-200",
                        phone=session.phone[-4:],
                        status_code=response.status_code,
                    )
        except httpx.TimeoutException:
            logger.warning(
                "Context fetch timeout - proceeding without context",
                phone=session.phone[-4:],
            )
        except Exception as e:
            logger.warning(
                "Failed to fetch conversation context",
                phone=session.phone[-4:],
                error=str(e),
            )
        return None

    def _format_context_for_prompt(self, context: Dict[str, Any]) -> str:
        """
        Format conversation context for system prompt injection.

        Transforms the structured context from the backend into a text
        format suitable for Claude's system prompt.

        Args:
            context: Context dict from _fetch_conversation_context

        Returns:
            Formatted string for prompt injection
        """
        if not context:
            return ""

        parts = []

        # Customer profile
        customer_formatted = context.get("customer_formatted", "")
        if customer_formatted and customer_formatted not in ("New customer", "New customer - no history"):
            parts.append(f"## Returning Customer Profile\n{customer_formatted}")

        # Conversation summary
        conv_formatted = context.get("conversation_formatted", "")
        if conv_formatted and conv_formatted not in ("New conversation - no history yet", "Ongoing conversation"):
            parts.append(f"## Previous Conversation Summary\n{conv_formatted}")

        # Recent messages (last 5 for context)
        recent_messages = context.get("recent_messages", [])
        if recent_messages:
            messages_text = []
            for msg in recent_messages[-5:]:  # Last 5 messages
                role = "Customer" if msg.get("role") == "user" else "You"
                content = msg.get("content", "")[:200]  # Truncate long messages
                messages_text.append(f"{role}: {content}")
            if messages_text:
                parts.append(f"## Recent Messages (for context)\n" + "\n".join(messages_text))

        # Order history
        order_formatted = context.get("order_history_formatted", "")
        if order_formatted and order_formatted != "No previous orders":
            parts.append(f"## Order History\n{order_formatted}")

        # Critical instruction for returning users
        if context.get("is_returning_user") and context.get("message_count", 0) > 0:
            parts.append(
                "\n## IMPORTANT: Returning Customer\n"
                "This customer has messaged before. Continue the conversation naturally "
                "without re-greeting or asking information you already know from above context. "
                "If they ask 'yaad hai?' or similar, acknowledge the previous conversation."
            )
        # Explicit signal for FIRST-TIME customers - MUST greet!
        else:
            parts.append(
                "\n## IMPORTANT: First-Time Customer\n"
                "This is a NEW customer's FIRST message. You MUST:\n"
                "1. GREET warmly as Arya from CarbonCraft (use friendly Hindi/Hinglish)\n"
                "2. Introduce yourself and the brand briefly\n"
                "3. THEN respond to their question/intent\n"
                "Do NOT skip the greeting and jump directly to business.\n"
                "Example opening: 'Hey! Main Arya hoon CarbonCraft se! 🔥'"
            )

        return "\n\n".join(parts) if parts else ""

    async def _check_guardrails(
        self,
        response: str,
        session: CLISessionInfo,
        customer_profile: Optional[Dict] = None
    ) -> Dict[str, Any]:
        """
        Check response against ethical guardrails.

        Returns:
            Dict with:
            - passed: bool
            - violations: list of violation details
            - modified_response: optional safer alternative
            - blocked: bool (if response should be blocked)
        """
        if not self._reasoning_enabled:
            return {"passed": True, "violations": [], "blocked": False}

        from .reasoning.ethical_guardrails import CustomerContext, CustomerVulnerability

        # Build customer context
        ctx = CustomerContext(
            rejection_count=session.rejection_count,
            order_count=customer_profile.get("order_count", 0) if customer_profile else 0,
            is_first_time=customer_profile.get("order_count", 0) == 0 if customer_profile else True,
        )

        # Detect vulnerabilities from last message
        if session.conversation_history:
            last_msg = session.conversation_history[-1].get("content", "")
            ctx.detected_vulnerabilities = self._ethical_guardrails.detect_vulnerability(
                last_msg, customer_profile
            )

        check = self._ethical_guardrails.check_response(
            proposed_response=response,
            customer_context=ctx,
            conversation_history=session.conversation_history
        )

        if check.violations:
            logger.warning(
                "Guardrail violations",
                phone=session.phone[-4:],
                count=len(check.violations),
                types=[v.violation_type.value for v in check.violations],
                blocked=check.blocked
            )

        return {
            "passed": check.passed,
            "violations": [v.to_dict() for v in check.violations],
            "modified_response": check.modified_response,
            "blocked": check.blocked,
            "block_reason": check.block_reason
        }

    # ===========================================
    # Distributed Session Lock (Redis-based)
    # ===========================================

    def _redis_responding_key(self, phone: str) -> str:
        """Get Redis key for distributed responding lock."""
        return f"claude:responding:{phone}"

    async def acquire_responding_lock(self, phone: str, ttl: int = 900) -> bool:
        """
        Acquire distributed responding lock for a session.

        Uses Redis SETNX for atomic lock acquisition. This prevents
        multiple workers from processing the same session concurrently.

        Args:
            phone: Customer phone number
            ttl: Lock TTL in seconds (default 15 minutes for long responses)

        Returns:
            True if lock acquired, False if session is already responding
        """
        key = self._redis_responding_key(phone)
        # SETNX - only sets if key doesn't exist (atomic lock)
        result = await self.redis.set(key, "1", ex=ttl, nx=True)
        if result:
            logger.debug("Acquired responding lock", phone=phone[-4:])
        else:
            logger.debug("Lock already held", phone=phone[-4:])
        return result is not None

    async def release_responding_lock(self, phone: str) -> bool:
        """
        Release distributed responding lock for a session.

        Args:
            phone: Customer phone number

        Returns:
            True if lock was released, False otherwise
        """
        key = self._redis_responding_key(phone)
        result = await self.redis.delete(key)
        if result:
            logger.debug("Released responding lock", phone=phone[-4:])
        return result > 0

    async def is_session_responding_distributed(self, phone: str) -> bool:
        """
        Check if session is responding using distributed Redis lock.

        This is the distributed version of is_session_responding() that
        works correctly across multiple workers/instances.

        Args:
            phone: Customer phone number

        Returns:
            True if session is currently responding (lock held)
        """
        key = self._redis_responding_key(phone)
        return await self.redis.exists(key) > 0

    def _redis_session_lock_key(self, phone: str) -> str:
        """Get Redis key for session creation lock."""
        return f"claude:cli:session:lock:{phone}"

    async def get_or_create_session(
        self,
        phone: str,
        customer_id: Optional[UUID] = None,
        conversation_id: Optional[UUID] = None,
        customer_name: Optional[str] = None,
    ) -> CLISessionInfo:
        """
        Get existing session or create new one.

        Uses Redis SETNX for atomic session creation to prevent race conditions
        when multiple messages arrive simultaneously for a new customer.
        """

        # Check memory cache first
        if phone in self._sessions:
            session = self._sessions[phone]
            # Update metadata if provided
            if customer_id:
                session.customer_id = customer_id
            if conversation_id:
                session.conversation_id = conversation_id
            if customer_name:
                session.customer_name = customer_name
            return session

        # Check Redis
        session = await self._load_session_from_redis(phone)
        if session:
            # Update metadata
            if customer_id:
                session.customer_id = customer_id
            if conversation_id:
                session.conversation_id = conversation_id
            if customer_name:
                session.customer_name = customer_name
            self._sessions[phone] = session
            logger.info(
                "Restored CLI session from Redis",
                phone=phone[-4:],
                session_id=session.session_id[:8],
                turn_count=session.turn_count,
            )
            return session

        # ATOMIC SESSION CREATION: Use Redis lock to prevent race conditions
        # when multiple messages arrive simultaneously for a new customer
        lock_key = self._redis_session_lock_key(phone)
        lock_ttl = 10  # 10 second lock timeout

        # Try to acquire lock atomically using SETNX
        lock_acquired = await self.redis.set(lock_key, "1", nx=True, ex=lock_ttl)

        if not lock_acquired:
            # Another process is creating session, wait and retry
            logger.info(
                "Session creation race detected, waiting",
                phone=phone[-4:],
            )
            await asyncio.sleep(0.5)  # Wait 500ms
            # Try loading from Redis again (other process should have created it)
            session = await self._load_session_from_redis(phone)
            if session:
                if customer_id:
                    session.customer_id = customer_id
                if conversation_id:
                    session.conversation_id = conversation_id
                if customer_name:
                    session.customer_name = customer_name
                self._sessions[phone] = session
                return session
            # If still not found, another attempt will retry

        try:
            # Double-check after acquiring lock (another process might have created it)
            session = await self._load_session_from_redis(phone)
            if session:
                if customer_id:
                    session.customer_id = customer_id
                if conversation_id:
                    session.conversation_id = conversation_id
                if customer_name:
                    session.customer_name = customer_name
                self._sessions[phone] = session
                return session

            # Create new session
            session_id = str(uuid4())
            session = CLISessionInfo(
                phone=phone,
                session_id=session_id,
                customer_id=customer_id,
                conversation_id=conversation_id,
                customer_name=customer_name,
            )
            self._sessions[phone] = session
            await self._save_session_to_redis(session)

            logger.info(
                "Created new CLI session",
                phone=phone[-4:],
                session_id=session_id[:8],
            )

            return session
        finally:
            # Release lock
            if lock_acquired:
                await self.redis.delete(lock_key)

    def _build_system_prompt(self, customer_name: Optional[str] = None, phone: Optional[str] = None) -> str:
        """Build system prompt for CarbonCraft sales agent from CLAUDE.md file."""

        # Path to CLAUDE.md (inside container: /app/app/claude_config/CLAUDE.md)
        claude_md_path = "/app/app/claude_config/CLAUDE.md"

        try:
            with open(claude_md_path, 'r', encoding='utf-8') as f:
                base_prompt = f.read()
            logger.debug("Loaded system prompt from CLAUDE.md", path=claude_md_path, size=len(base_prompt))
        except FileNotFoundError:
            logger.error("CLAUDE.md not found, using fallback", path=claude_md_path)
            base_prompt = """You are the AI Sales Assistant for CarbonCraft, a premium metal card customization company in India.
Help customers upgrade their plastic cards to premium metal cards. Be friendly and helpful.
Prices: Premade Rs.2,999 | Custom Rs.3,499 | Amex Rs.3,999 | NFC Rs.6,999
Process: Rs.1,000 advance → send card → 1-2 days production → photos approval → balance → free delivery
NEVER ask for CVV, PIN, OTP or bank passwords."""
        except Exception as e:
            logger.error("Error reading CLAUDE.md", error=str(e), path=claude_md_path)
            base_prompt = """You are the AI Sales Assistant for CarbonCraft, a premium metal card customization company in India.
Help customers upgrade their plastic cards to premium metal cards. Be friendly and helpful."""

        # Always add customer context section with phone for payment tools
        customer_context = "\n\n## Current Customer Context"
        if phone:
            customer_context += f"\nCustomer WhatsApp: {phone}"
        if customer_name:
            customer_context += f"\nCustomer Name: {customer_name}"
        customer_context += "\n\n**IMPORTANT**: When calling create_payment_order tool, use the Customer WhatsApp number above."
        base_prompt += customer_context

        return base_prompt

    async def send_message(
        self,
        phone: str,
        message: str,
        customer_name: Optional[str] = None,
        media_url: Optional[str] = None,
    ) -> AsyncIterator[str]:
        """
        Send message to Claude via CLI and stream response chunks.

        Uses CLI with:
        - --session-id for conversation continuity
        - --mcp-config for database tools
        - --output-format stream-json for streaming
        - Image files passed inline with message when media_url is provided
        """

        session = self._sessions.get(phone)
        if not session:
            logger.warning("No session found, creating new", phone=phone[-4:])
            session = await self.get_or_create_session(phone, customer_name=customer_name)

        # Acquire distributed responding lock (prevents race conditions across workers)
        lock_acquired = await self.acquire_responding_lock(phone)
        if not lock_acquired:
            logger.warning(
                "Session is already responding (distributed lock held)",
                phone=phone[-4:]
            )
            # Still yield a message so caller doesn't hang
            yield "[Session busy - message will be queued]"
            return

        # Mark local state as responding (for backward compatibility)
        session.is_responding = True

        # Store customer message in history for reasoning context
        session.add_to_history("customer", message)

        try:
            # ===========================================
            # Reasoning-First Analysis (Pre-processing)
            # ===========================================

            # Analyze message complexity for token budget allocation
            complexity_analysis = await self._analyze_message_complexity(
                message=message,
                session=session
            )

            # Analyze customer psychology for influence strategy
            psychology_analysis = await self._analyze_psychology(
                message=message,
                session=session
            )

            # Build reasoning context to inject into prompt
            reasoning_context = self._build_reasoning_context(
                complexity=complexity_analysis,
                psychology=psychology_analysis,
                session=session
            )

            logger.info(
                "Reasoning analysis complete",
                phone=phone[-4:],
                complexity=complexity_analysis.get("level"),
                emotion=psychology_analysis.get("emotional_state"),
                stage=psychology_analysis.get("decision_stage"),
                rejections=session.rejection_count
            )

            # ===========================================
            # Fetch Conversation Context from Database
            # ===========================================
            # This provides continuity for returning users by fetching
            # previous conversation history, customer profile, and order history

            conversation_context = await self._fetch_conversation_context(
                session=session,
                message=message,
            )

            if conversation_context and conversation_context.get("is_returning_user"):
                logger.info(
                    "Conversation context loaded for returning user",
                    phone=phone[-4:],
                    message_count=conversation_context.get("message_count", 0),
                )

            # ===========================================
            # Build Enhanced System Prompt
            # ===========================================

            # Build base system prompt from CLAUDE.md
            base_prompt = self._build_system_prompt(
                customer_name=customer_name or session.customer_name,
                phone=session.phone
            )

            # Inject conversation context from database (for returning users)
            # This goes BEFORE reasoning context so Claude has full history
            if conversation_context:
                context_text = self._format_context_for_prompt(conversation_context)
                if context_text:
                    base_prompt += f"\n\n---\n## Conversation Context (from database)\n{context_text}\n---"

            # Inject reasoning context into prompt
            if self._reasoning_enabled and reasoning_context:
                base_prompt += f"\n\n---\n{reasoning_context}\n---"

            # Enhance with dynamic few-shot examples via semantic search
            system_prompt = await self._prompt_builder.build_enhanced_prompt(
                base_prompt=base_prompt,
                customer_message=message,
                conversation_id=str(session.conversation_id) if session.conversation_id else str(session.session_id),
                customer_name=customer_name or session.customer_name,
                phone=session.phone
            )

            # Handle image files if media_url is provided
            # Format: "local:filename.jpg" -> "/app/uploads/filename.jpg"
            image_path = None
            if media_url and media_url.startswith("local:"):
                # SECURITY: Use basename to prevent path traversal attacks
                # e.g., "local:../../../etc/passwd" would be sanitized to just "passwd"
                raw_filename = media_url.replace("local:", "")
                filename = os.path.basename(raw_filename)
                if filename != raw_filename:
                    logger.warning(
                        "Path traversal attempt blocked",
                        phone=phone[-4:],
                        raw_path=raw_filename,
                        sanitized=filename,
                    )
                # Images are stored in /app/uploads/ inside the container
                image_path = f"/app/uploads/{filename}"
                if os.path.exists(image_path):
                    logger.info(
                        "Image file found for Claude",
                        phone=phone[-4:],
                        filename=filename,
                        size=os.path.getsize(image_path),
                    )
                else:
                    logger.warning(
                        "Image file not found",
                        phone=phone[-4:],
                        path=image_path,
                    )
                    image_path = None

            # Build CLI command
            # --allowedTools grants permission to use MCP tools without interactive prompts
            # This is essential for autonomous WhatsApp agent - no interactive permission dialogs
            # Note: --permission-mode bypassPermissions doesn't work as root
            # --verbose required for stream-json with --print
            mcp_tools = [
                "mcp__carboncraft_db__get_orders",
                "mcp__carboncraft_db__get_products",
                "mcp__carboncraft_db__get_customer_profile",
                "mcp__carboncraft_db__get_conversation_history",  # SECURITY: For verifying customer claims
                "mcp__carboncraft_db__create_payment_order",
                "mcp__carboncraft_db__create_advance_payment",  # For Rs.1000 advance payments
                "mcp__carboncraft_db__get_payment_catalog",
                "mcp__carboncraft_db__check_payment_status",
                "mcp__carboncraft_db__verify_customer_payment",  # SECURITY-CRITICAL: Verify payment before confirming
            ]

            # CRITICAL: Add built-in tools (especially Read for image analysis)
            # Read tool is REQUIRED for Claude to analyze images sent by customers
            builtin_tools = ["Read"]
            all_tools = builtin_tools + mcp_tools

            cmd = [
                self._cli_path,
                "--print",
                "--verbose",
                "--output-format", "stream-json",
                "--model", settings.claude_model,
                "--allowedTools", ",".join(all_tools),
            ]

            # For NEW sessions (turn_count == 0): use --session-id to start
            # For EXISTING sessions (turn_count > 0): use --resume to continue
            if session.turn_count == 0:
                cmd.extend(["--session-id", session.session_id])
                logger.info("Starting new CLI session", phone=phone[-4:], session_id=session.session_id[:8])
            else:
                cmd.extend(["--resume", session.session_id])
                logger.info("Resuming CLI session", phone=phone[-4:], session_id=session.session_id[:8], turn=session.turn_count)

            # Add MCP config if exists
            if os.path.exists(self._mcp_config_path):
                cmd.extend(["--mcp-config", self._mcp_config_path])

            # Use --system-prompt flag to override Claude Code's default persona
            # This makes Claude respond as CarbonCraft sales agent instead of "Claude Code"
            cmd.extend(["--system-prompt", system_prompt])

            logger.info(
                "Executing Claude CLI",
                phone=phone[-4:],
                session_id=session.session_id[:8],
                message_length=len(message),
                has_image=bool(image_path),
            )

            # Build the prompt with image context if present
            if image_path:
                # CRITICAL: Instruct Claude to use Read tool for image analysis
                # Claude Code requires explicit instruction to use Read tool on images
                # Output goes directly to WhatsApp customer
                #
                # SECURITY-CRITICAL: Payment screenshot verification
                # If image appears to be a payment screenshot/receipt, MUST verify in database
                full_prompt = f"""Customer sent an image with their message: '{message}'

Use the Read tool to analyze the image at {image_path}.

🚨 CRITICAL SECURITY CHECK:
If this image appears to be a PAYMENT screenshot/receipt/confirmation:
1. DO NOT immediately confirm payment
2. FIRST call verify_customer_payment(phone) to check database
3. Only say "Payment received" if database shows verified=true
4. If verified=false, say "System mein abhi reflect nahi hua, 2-3 min wait karo"

After analyzing, respond directly to the customer. Your output goes to WhatsApp."""
                cmd.extend(["-p", full_prompt])
            else:
                # Add only the customer message (not embedded system prompt)
                cmd.extend(["-p", message])

            # Create subprocess with larger buffer limit for long responses
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd="/app",
                env={
                    **os.environ,
                    "DATABASE_URL": settings.database_url,
                },
                limit=1024 * 1024,  # 1MB line limit for large JSON responses
            )

            # Stream response
            response_text = ""

            # Read lines with explicit limit handling
            while True:
                try:
                    line = await process.stdout.readline()
                    if not line:
                        break
                except ValueError as e:
                    # Line too long - read remaining data as raw
                    logger.warning("Long line detected, reading raw", error=str(e))
                    remaining = await process.stdout.read()
                    if remaining:
                        response_text += remaining.decode(errors='replace')
                    break
                try:
                    line_str = line.decode().strip()
                    if not line_str:
                        continue

                    # Parse stream-json output
                    chunk = json.loads(line_str)

                    if chunk.get("type") == "assistant":
                        # Format: {"type":"assistant","message":{"content":[...]}}
                        message = chunk.get("message", {})
                        content = message.get("content", [])
                        for block in content:
                            if block.get("type") == "text":
                                text = block.get("text", "")
                                response_text += text
                                # NOTE: Don't yield here - buffer first to filter scratchpad

                    elif chunk.get("type") == "result":
                        # Final message - extract metadata and result text
                        if chunk.get("session_id"):
                            session.session_id = chunk["session_id"]

                        # If we haven't captured text yet, get from result
                        if not response_text and chunk.get("result"):
                            response_text = chunk["result"]
                            # NOTE: Don't yield here - buffer first to filter scratchpad

                        logger.info(
                            "Claude CLI response complete",
                            phone=phone[-4:],
                            response_length=len(response_text),
                            cost_usd=chunk.get("total_cost_usd", 0),
                        )

                except json.JSONDecodeError:
                    # Not JSON - might be plain text output
                    text = line.decode().strip()
                    if text:
                        # CRITICAL: Filter API errors BEFORE adding to response
                        # These should NEVER be sent to customers
                        api_error_indicators = [
                            'API Error:',
                            'Error:',
                            '"type":"error"',
                            'invalid_request_error',
                            'tool_use` ids must be unique',
                        ]
                        is_api_error = any(indicator in text for indicator in api_error_indicators)
                        if is_api_error:
                            logger.error(
                                "BLOCKED: API error detected in output - NOT sending to customer",
                                phone=phone[-4:],
                                error_text=text[:200],
                            )
                            # Check for duplicate tool_use ID error - requires session reset
                            if 'tool_use` ids must be unique' in text:
                                logger.error(
                                    "CRITICAL: Duplicate tool_use ID error - session corrupted",
                                    phone=phone[-4:],
                                    session_id=session.session_id[:8],
                                )
                                # Mark session for reset (will be handled after loop)
                                session._needs_reset = True
                            continue  # Skip this line - don't send to customer

                        # CRITICAL: Check for thinking patterns BEFORE appending
                        # This is the earliest filter - catches thinking output before it
                        # gets concatenated with the actual response
                        thinking_indicators = [
                            'I need to', 'Let me', 'First,', 'Looking at',
                            'I see', "I'll analyze", "I'm going to", "I should",
                            'I will need', 'First I need', 'Let me analyze'
                        ]
                        is_thinking = any(text.startswith(indicator) for indicator in thinking_indicators)
                        if is_thinking:
                            logger.warning(
                                "BLOCKED: Non-JSON thinking output detected at source",
                                phone=phone[-4:],
                                text_preview=text[:100],
                            )
                            continue  # Skip this line - don't append
                        response_text += text
                        # NOTE: Don't yield here - buffer first to filter scratchpad
                except Exception as e:
                    logger.warning("Error parsing CLI output", error=str(e))

            # Wait for process to complete (with timeout to prevent hanging)
            try:
                await asyncio.wait_for(process.wait(), timeout=900)  # 15 minutes for ULTRATHINK
            except asyncio.TimeoutError:
                logger.error(
                    "Process timeout - killing subprocess",
                    phone=phone[-4:],
                    timeout_seconds=900
                )
                process.kill()
                try:
                    await asyncio.wait_for(process.wait(), timeout=5)
                except asyncio.TimeoutError:
                    logger.error("Failed to kill process within 5 seconds", phone=phone[-4:])

            # Check for errors
            if process.returncode != 0:
                stderr = await process.stderr.read()
                stderr_text = stderr.decode()[:500] if stderr else ""

                # Also capture stdout for API errors (they go to stdout, not stderr)
                stdout_remaining = await process.stdout.read()
                stdout_text = stdout_remaining.decode()[:500] if stdout_remaining else ""

                logger.error(
                    "Claude CLI error",
                    phone=phone[-4:],
                    returncode=process.returncode,
                    stderr=stderr_text,
                    stdout=stdout_text,  # Added for API error debugging
                )

                # Check for duplicate tool_use ID error in stderr/stdout
                if 'tool_use` ids must be unique' in stderr_text or 'tool_use` ids must be unique' in stdout_text:
                    session._needs_reset = True

                # If no response was generated, yield error message
                if not response_text:
                    yield "Kuch technical issue ho gaya. Please ek minute baad try karein."

            # ===========================================
            # Session Reset: Handle corrupted sessions
            # ===========================================
            # If session was marked for reset (duplicate tool_use ID error),
            # reset the session to start fresh on next message
            if getattr(session, '_needs_reset', False):
                logger.warning(
                    "Resetting corrupted session - will start fresh on next message",
                    phone=phone[-4:],
                    old_session_id=session.session_id[:8],
                )
                # Generate new session ID and reset turn count
                session.session_id = str(uuid4())
                session.turn_count = 0
                session._needs_reset = False
                await self._save_session_to_redis(session)

                # If we still have no response, provide a recovery message
                if not response_text:
                    yield "Ek second ruko, connection re-establish kar raha hoon... dobara bhejo please!"

            # ===========================================
            # Post-Processing: Scratchpad & Guardrails
            # ===========================================

            # CRITICAL: Filter scratchpad content BEFORE sending to customer
            # This removes <internal_analysis> blocks from the response
            visible_response = response_text

            # DEBUG: Log raw response to diagnose thinking leaks
            if response_text:
                logger.info(
                    "RAW_RESPONSE_DEBUG",
                    phone=phone[-4:],
                    response_preview=response_text[:200] if response_text else "",
                    response_length=len(response_text) if response_text else 0,
                    starts_with_thinking=any(
                        response_text.startswith(p) for p in
                        ['I need to', 'Let me', 'First,', 'Looking at', 'I see']
                    ),
                )

            if response_text:
                try:
                    processed = self._scratchpad_processor.process_complete_response(response_text)
                    visible_response = processed.visible_response

                    # Log scratchpad extraction for debugging/learning
                    if processed.scratchpad_contents:
                        logger.info(
                            "Scratchpad filtered from response",
                            phone=phone[-4:],
                            scratchpad_count=len(processed.scratchpad_contents),
                            raw_length=len(response_text),
                            visible_length=len(visible_response),
                            psych_signals=processed.psychological_summary
                        )

                except Exception as e:
                    logger.error(
                        "Scratchpad processing error - using sanitizer fallback",
                        phone=phone[-4:],
                        error=str(e)
                    )
                    # Fallback: use FULL sanitizer including meta-commentary detection
                    # (not just sanitize_internal_tags which only removes tags)
                    visible_response = sanitize_message(
                        response_text,
                        log_context=f"fallback:{phone[-4:]}",
                        has_image=bool(image_path)
                    )

            # FINAL SAFETY CHECK: Always sanitize before sending to customer
            # This is the last line of defense against:
            # 1. Internal tag leakage (tagged reasoning)
            # 2. Meta-commentary leakage (untagged reasoning)
            if visible_response:
                final_response = sanitize_message(
                    visible_response,
                    log_context=f"final:{phone[-4:]}",
                    has_image=bool(image_path)
                )

                # Check if message was blocked due to meta-commentary
                if not final_response:
                    logger.error(
                        "CRITICAL: Response blocked - meta-commentary detected",
                        phone=phone[-4:],
                        original_preview=visible_response[:100] if visible_response else "",
                    )
                    # Don't yield anything - the message is blocked
                    visible_response = ""
                elif final_response != visible_response:
                    logger.warning(
                        "Final safety check caught leaked internal content",
                        phone=phone[-4:],
                        original_length=len(visible_response),
                        sanitized_length=len(final_response),
                    )
                    visible_response = final_response

            # EMERGENCY CHECK: Catch any remaining thinking patterns before yield
            # This is the absolute last defense - catches patterns that slip through
            # the sanitizer (e.g., concatenated thinking + response)
            # Only apply strict emergency filter to text-only messages (not images)
            if visible_response and not image_path:
                emergency_thinking_patterns = [
                    r'^I need to',
                    r'^Let me',
                    r'^First,?\s+I',
                    r'^I see that',
                    r'^Looking at',
                    r'^I should',
                    r"^I'm going to",
                    r'^I will need',
                ]
                for pattern in emergency_thinking_patterns:
                    if re.match(pattern, visible_response, re.IGNORECASE):
                        logger.critical(
                            "EMERGENCY BLOCKED: Thinking pattern detected in final response",
                            phone=phone[-4:],
                            pattern=pattern,
                            preview=visible_response[:100],
                        )
                        visible_response = ""
                        break

            # ===========================================
            # PRE-SEND GUARDRAILS CHECK (Defense-in-Depth)
            # ===========================================
            # Check guardrails BEFORE sending to customer
            # This catches pronoun violations and policy fabrication

            if self._reasoning_enabled and visible_response:
                guardrail_result = await self._check_guardrails(
                    response=visible_response,
                    session=session
                )

                if guardrail_result.get("violations"):
                    violations = guardrail_result.get("violations", [])

                    # Log all violations
                    for v in violations:
                        logger.critical(
                            "BLOCKED: Ethical violation detected",
                            phone=phone[-4:],
                            violation_type=v.get("type"),
                            description=v.get("description"),
                            evidence=visible_response[:100],
                        )

                    # Check for critical violations (policy fabrication, data safety)
                    critical_types = {"policy_fabrication", "data_safety"}
                    has_critical = any(
                        v.get("type") in critical_types for v in violations
                    )

                    if has_critical:
                        # Block the message entirely for critical violations
                        logger.error(
                            "CRITICAL: Response blocked due to policy fabrication or data safety",
                            phone=phone[-4:],
                            violations=[v.get("type") for v in violations],
                        )
                        visible_response = ""
                    else:
                        # For pronoun violations, attempt auto-fix
                        pronoun_violations = [
                            v for v in violations if v.get("type") == "pronoun_violation"
                        ]
                        if pronoun_violations:
                            try:
                                from .utils.pronoun_fixer import auto_fix_pronouns
                                fixed_response = auto_fix_pronouns(visible_response)
                                if fixed_response != visible_response:
                                    logger.warning(
                                        "Auto-fixed pronoun violations before sending",
                                        phone=phone[-4:],
                                        original_preview=visible_response[:50],
                                        fixed_preview=fixed_response[:50],
                                    )
                                    visible_response = fixed_response
                            except ImportError:
                                logger.warning(
                                    "pronoun_fixer not available, sending as-is",
                                    phone=phone[-4:],
                                )

            # YIELD THE FILTERED & GUARDRAIL-CHECKED RESPONSE
            if visible_response:
                yield visible_response

            # Store VISIBLE response in history (not raw with scratchpad)
            if visible_response:
                session.add_to_history("ai", visible_response[:500])

            # Update session
            session.turn_count += 1
            session.last_activity = datetime.now(timezone.utc)
            await self._save_session_to_redis(session)

        finally:
            # Release local state
            session.is_responding = False

            # Release distributed lock (CRITICAL - prevents session starvation)
            try:
                await self.release_responding_lock(phone)
            except Exception as e:
                logger.error(
                    "Failed to release distributed lock",
                    phone=phone[-4:],
                    error=str(e)
                )

            # Ensure subprocess is properly terminated to prevent zombie processes
            if 'process' in locals() and process and process.returncode is None:
                try:
                    logger.warning(
                        "Killing orphaned subprocess in finally block",
                        phone=phone[-4:]
                    )
                    process.kill()
                    await asyncio.wait_for(process.wait(), timeout=2)
                except Exception as e:
                    logger.error(
                        "Failed to kill subprocess in finally",
                        phone=phone[-4:],
                        error=str(e)
                    )

    def is_session_responding(self, phone: str) -> bool:
        """Check if a session is currently generating a response."""
        session = self._sessions.get(phone)
        return session.is_responding if session else False

    async def cleanup_session(self, phone: str):
        """Clean up a session."""
        try:
            if phone in self._sessions:
                del self._sessions[phone]

            # Keep Redis entry for potential resume
            logger.info("Session cleaned up", phone=phone[-4:])

        except Exception as e:
            logger.warning("Error cleaning up session", phone=phone[-4:], error=str(e))

    def get_all_sessions(self) -> list[CLISessionInfo]:
        """Get all active sessions."""
        return list(self._sessions.values())

    async def get_active_session_count(self) -> int:
        """Get count of active sessions."""
        return len(self._sessions)


# Global instance (initialized in main.py)
cli_session_manager: Optional[CLISessionManager] = None


async def init_cli_session_manager(redis_client: redis.Redis) -> CLISessionManager:
    """Initialize the global CLI session manager."""
    global cli_session_manager
    cli_session_manager = CLISessionManager(redis_client)
    return cli_session_manager

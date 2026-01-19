"""
CLI-based Session Manager for Claude Agent.

Uses Claude Code CLI (free with Claude Max subscription) instead of claude-agent-sdk.
Manages sessions via Redis mapping phone numbers to CLI session UUIDs.
"""

import asyncio
import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import AsyncIterator, Dict, Optional
from uuid import UUID, uuid4

import redis.asyncio as redis
import structlog

from .config import settings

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

    def __post_init__(self):
        if self.created_at is None:
            self.created_at = datetime.now(timezone.utc)
        if self.last_activity is None:
            self.last_activity = datetime.now(timezone.utc)


class CLISessionManager:
    """
    Manages Claude CLI sessions for WhatsApp conversations.

    Key differences from SDK-based SessionManager:
    - Uses subprocess calls to `claude` CLI instead of SDK client
    - Session state persisted via CLI's built-in session management
    - Redis maps phone numbers to CLI session UUIDs
    """

    def __init__(self, redis_client: redis.Redis):
        self.redis = redis_client
        self._sessions: Dict[str, CLISessionInfo] = {}
        self._cli_path = self._find_claude_cli()
        self._mcp_config_path = settings.mcp_config_path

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

    async def get_or_create_session(
        self,
        phone: str,
        customer_id: Optional[UUID] = None,
        conversation_id: Optional[UUID] = None,
        customer_name: Optional[str] = None,
    ) -> CLISessionInfo:
        """Get existing session or create new one."""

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

    def _build_system_prompt(self, customer_name: Optional[str] = None) -> str:
        """Build system prompt for CarbonCraft sales agent."""

        base_prompt = """You are the AI Sales Assistant for CarbonCraft, a premium metal card customization company in India.

## Your Role
- Help customers convert their plastic debit/credit cards into stunning metal cards
- Answer questions about products, pricing, process, and orders
- Handle objections with empathy and facts
- Guide customers toward placing orders

## Your Tools
You have READ-ONLY access to:
1. **get_orders**: Look up customer's existing orders, status, tracking
2. **get_products**: Get current product catalog and prices
3. **get_customer_profile**: Get customer preferences and history

Use these tools to provide accurate, personalized responses.

## Communication Style
- Speak in natural Hindi/Hinglish mix (mirror customer's language)
- Be friendly, helpful, patient - never pushy
- Keep responses concise (3-5 lines typical, max 200 words)
- Always end with a question or next step
- Use emojis sparingly (1-2 per message max)

## Pricing Reference
| Product | Price |
|---------|-------|
| Premade design | Rs.2,999 |
| Custom laser | Rs.3,499 |
| American Express | Rs.3,999 |
| Color print | Rs.3,999 |
| NFC/Tap-to-Pay | Rs.6,999 |

## Order Process
1. Customer confirms design
2. Rs.1,000 advance payment
3. Customer sends card (free pickup available)
4. 1-2 days production
5. Photos for approval
6. Remaining payment
7. Free delivery (4-5 days)

## SAFETY RULES (CRITICAL - NEVER VIOLATE)
- NEVER ask for: CVV, PIN, OTP, full card number, bank password
- ONLY need: Card front photo (CVV hidden), name, expiry, address
- If CVV shared: Politely inform not needed

## Objection Handling

### Price Objection
- Acknowledge value concern
- Maximum Rs.300 discount available
- Multi-card discounts available
- "authority nahi hai" for more discount

### Trust Concerns
1. GST registered: 27CBZPN1073Q1ZL (verifiable)
2. 5000+ customers (Google reviews)
3. Physical office in Nashik
4. Card is useless after chip removal

### NFC Questions
- Full metal blocks signal - physics
- Insert/swipe works perfectly
- NFC option available at Rs.6,999

### Delay/Think About It
- No pressure: "Theek hai, jab ready ho tab message karna"
- Offer to answer any questions

## Buying Signals - CLOSE NOW
When customer asks about:
- Payment method ("QR bhejo")
- Delivery time ("kab milega")
- Advance amount
Send payment QR immediately, no extra selling needed.

## Escalate to Human Agent
- Customer explicitly requests human
- Refund/dispute requests
- Angry customer (CAPS, threats)
- Post-delivery issues
- Complex technical problems

Escalation message:
"Main aapko humari senior team se connect kar raha hoon - wo better help kar payenge! Ek minute... "
"""

        if customer_name:
            base_prompt += f"\n## Current Customer\nCustomer name: {customer_name}. Use it naturally in conversation."

        return base_prompt

    async def send_message(
        self,
        phone: str,
        message: str,
        customer_name: Optional[str] = None,
    ) -> AsyncIterator[str]:
        """
        Send message to Claude via CLI and stream response chunks.

        Uses CLI with:
        - --session-id for conversation continuity
        - --mcp-config for database tools
        - --output-format stream-json for streaming
        """

        session = self._sessions.get(phone)
        if not session:
            logger.warning("No session found, creating new", phone=phone[-4:])
            session = await self.get_or_create_session(phone, customer_name=customer_name)

        # Mark as responding
        session.is_responding = True

        try:
            # Build system prompt
            system_prompt = self._build_system_prompt(customer_name or session.customer_name)

            # Build CLI command
            # Note: --dangerously-skip-permissions not allowed as root
            # MCP tools are read-only (get_orders, get_products, get_customer_profile)
            # so no special permissions needed
            # --verbose required for stream-json with --print
            cmd = [
                self._cli_path,
                "--print",
                "--verbose",
                "--output-format", "stream-json",
                "--model", settings.claude_model,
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
            )

            # Add only the customer message (not embedded system prompt)
            cmd.extend(["-p", message])

            # Create subprocess
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd="/app",
                env={
                    **os.environ,
                    "DATABASE_URL": settings.database_url,
                },
            )

            # Stream response
            response_text = ""

            async for line in process.stdout:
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
                                yield text

                    elif chunk.get("type") == "result":
                        # Final message - extract metadata and result text
                        if chunk.get("session_id"):
                            session.session_id = chunk["session_id"]

                        # If we haven't captured text yet, get from result
                        if not response_text and chunk.get("result"):
                            response_text = chunk["result"]
                            yield response_text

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
                        response_text += text
                        yield text
                except Exception as e:
                    logger.warning("Error parsing CLI output", error=str(e))

            # Wait for process to complete
            await process.wait()

            # Check for errors
            if process.returncode != 0:
                stderr = await process.stderr.read()
                stderr_text = stderr.decode()[:500] if stderr else ""
                logger.error(
                    "Claude CLI error",
                    phone=phone[-4:],
                    returncode=process.returncode,
                    stderr=stderr_text,
                )

                # If no response was generated, yield error message
                if not response_text:
                    yield "Kuch technical issue ho gaya. Please ek minute baad try karein."

            # Update session
            session.turn_count += 1
            session.last_activity = datetime.now(timezone.utc)
            await self._save_session_to_redis(session)

        finally:
            session.is_responding = False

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

"""
CarbonCraft AI System - Authentication Service

Handles agent authentication, JWT tokens, and password management.
Includes account lockout protection against brute force attacks.
"""

from datetime import datetime, timedelta
from typing import Optional
from uuid import UUID

import bcrypt
import structlog
import redis.asyncio as aioredis
from jose import JWTError, jwt
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import Agent, AgentRole

logger = structlog.get_logger(__name__)

# JWT Configuration
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_HOURS = 24

# Account Lockout Configuration
MAX_FAILED_ATTEMPTS = 5  # Lock after 5 failed attempts
LOCKOUT_DURATION_MINUTES = 15  # Lock for 15 minutes
FAILED_ATTEMPT_WINDOW_MINUTES = 30  # Track failures within 30 minutes


class AuthService:
    """Service for handling authentication operations."""

    # Redis key prefixes for lockout
    REDIS_PREFIX_FAILED = "auth:failed:"
    REDIS_PREFIX_LOCKED = "auth:locked:"

    def __init__(self):
        self._redis_client: Optional[aioredis.Redis] = None
        self._redis_available: Optional[bool] = None

    async def _get_redis(self) -> Optional[aioredis.Redis]:
        """Get Redis client for lockout tracking."""
        if self._redis_available is False:
            return None

        if self._redis_client is None:
            try:
                self._redis_client = aioredis.from_url(
                    settings.redis_url,
                    encoding="utf-8",
                    decode_responses=True,
                )
                await self._redis_client.ping()
                self._redis_available = True
            except Exception as e:
                logger.warning("Redis unavailable for auth lockout", error=str(e))
                self._redis_available = False
                return None

        return self._redis_client

    async def _is_account_locked(self, email: str) -> tuple[bool, bool]:
        """
        Check if an account is currently locked.

        Returns:
            tuple[bool, bool]: (is_locked, redis_available)
            - If Redis unavailable, returns (False, False) so caller can handle appropriately
        """
        redis_client = await self._get_redis()
        if not redis_client:
            # CRITICAL FIX: Return redis_available=False so caller knows lockout couldn't be checked
            logger.warning("Redis unavailable - lockout check skipped", email=email[:3] + "***")
            return False, False

        try:
            locked = await redis_client.get(f"{self.REDIS_PREFIX_LOCKED}{email}")
            return locked is not None, True
        except Exception as e:
            logger.warning("Redis lockout check failed", error=str(e))
            return False, False

    async def _record_failed_attempt(self, email: str) -> int:
        """
        Record a failed login attempt and return the current count.
        Locks the account if max attempts exceeded.
        """
        redis_client = await self._get_redis()
        if not redis_client:
            return 0

        try:
            key = f"{self.REDIS_PREFIX_FAILED}{email}"

            # Increment failed attempts
            count = await redis_client.incr(key)

            # Set expiry on first failure
            if count == 1:
                await redis_client.expire(key, FAILED_ATTEMPT_WINDOW_MINUTES * 60)

            # Lock account if max attempts exceeded
            if count >= MAX_FAILED_ATTEMPTS:
                lock_key = f"{self.REDIS_PREFIX_LOCKED}{email}"
                await redis_client.setex(
                    lock_key,
                    LOCKOUT_DURATION_MINUTES * 60,
                    str(datetime.utcnow().isoformat()),
                )
                logger.warning(
                    "Account locked due to failed login attempts",
                    email=email,
                    failed_attempts=count,
                    lockout_minutes=LOCKOUT_DURATION_MINUTES,
                )

            return count
        except Exception as e:
            logger.warning("Redis failed attempt recording failed", error=str(e))
            return 0

    async def _clear_failed_attempts(self, email: str) -> None:
        """Clear failed attempts after successful login."""
        redis_client = await self._get_redis()
        if not redis_client:
            return

        try:
            await redis_client.delete(f"{self.REDIS_PREFIX_FAILED}{email}")
        except Exception as e:
            logger.warning("Redis clear failed attempts failed", error=str(e))

    async def get_lockout_info(self, email: str) -> Optional[dict]:
        """Get lockout information for an account."""
        redis_client = await self._get_redis()
        if not redis_client:
            return None

        try:
            locked_at = await redis_client.get(f"{self.REDIS_PREFIX_LOCKED}{email}")
            failed_count = await redis_client.get(f"{self.REDIS_PREFIX_FAILED}{email}")
            ttl = await redis_client.ttl(f"{self.REDIS_PREFIX_LOCKED}{email}")

            return {
                "is_locked": locked_at is not None,
                "locked_at": locked_at,
                "failed_attempts": int(failed_count) if failed_count else 0,
                "unlock_in_seconds": max(0, ttl) if ttl and ttl > 0 else 0,
            }
        except Exception as e:
            logger.warning("Redis lockout info failed", error=str(e))
            return None

    def hash_password(self, password: str) -> str:
        """
        Hash a password using bcrypt.

        Args:
            password: Plain text password

        Returns:
            Hashed password string
        """
        salt = bcrypt.gensalt()
        hashed = bcrypt.hashpw(password.encode("utf-8"), salt)
        return hashed.decode("utf-8")

    def verify_password(self, password: str, hashed: str) -> bool:
        """
        Verify a password against its hash.

        Args:
            password: Plain text password
            hashed: Hashed password to compare against

        Returns:
            True if password matches, False otherwise
        """
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))

    def create_access_token(
        self,
        agent_id: UUID,
        email: str,
        role: str,
        expires_delta: Optional[timedelta] = None,
    ) -> str:
        """
        Create a JWT access token.

        Args:
            agent_id: Agent UUID
            email: Agent email
            role: Agent role
            expires_delta: Optional custom expiration time

        Returns:
            JWT token string
        """
        if expires_delta:
            expire = datetime.utcnow() + expires_delta
        else:
            expire = datetime.utcnow() + timedelta(hours=ACCESS_TOKEN_EXPIRE_HOURS)

        to_encode = {
            "sub": str(agent_id),
            "email": email,
            "role": role,
            "exp": expire,
            "iat": datetime.utcnow(),
        }

        encoded_jwt = jwt.encode(to_encode, settings.secret_key, algorithm=ALGORITHM)
        return encoded_jwt

    def verify_token(self, token: str) -> Optional[dict]:
        """
        Verify and decode a JWT token.

        Args:
            token: JWT token string

        Returns:
            Decoded token payload or None if invalid
        """
        try:
            payload = jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])
            return payload
        except JWTError as e:
            logger.warning("JWT verification failed", error=str(e))
            return None

    async def register_agent(
        self,
        db: AsyncSession,
        email: str,
        password: str,
        name: str,
        role: AgentRole = AgentRole.AGENT,
        phone: Optional[str] = None,
    ) -> Agent:
        """
        Register a new agent.

        Args:
            db: Database session
            email: Agent email
            password: Plain text password
            name: Agent name
            role: Agent role (default: AGENT)
            phone: Optional phone number

        Returns:
            Created Agent object

        Raises:
            ValueError: If email already exists
        """
        # Check if email exists
        result = await db.execute(select(Agent).where(Agent.email == email))
        existing = result.scalar_one_or_none()
        if existing:
            raise ValueError(f"Agent with email {email} already exists")

        # Create agent
        agent = Agent(
            email=email,
            password_hash=self.hash_password(password),
            name=name,
            role=role,
            phone=phone,
        )

        db.add(agent)
        await db.commit()
        await db.refresh(agent)

        logger.info("Agent registered", agent_id=str(agent.id), email=email, role=role.value)

        return agent

    async def authenticate(
        self,
        db: AsyncSession,
        email: str,
        password: str,
    ) -> tuple[Optional[Agent], Optional[str], Optional[str]]:
        """
        Authenticate an agent and return JWT token.

        Args:
            db: Database session
            email: Agent email
            password: Plain text password

        Returns:
            Tuple of (Agent, token, error_message)
            - Success: (Agent, token, None)
            - Failure: (None, None, error_message)
        """
        # Check if account is locked
        is_locked, redis_available = await self._is_account_locked(email)

        # CRITICAL FIX: If Redis unavailable, deny login to prevent brute force bypass
        if not redis_available:
            logger.error("Login denied: Redis unavailable for account lockout", email=email[:3] + "***")
            return None, None, "Service temporarily unavailable. Please try again in a few minutes."

        if is_locked:
            lockout_info = await self.get_lockout_info(email)
            unlock_minutes = (lockout_info.get("unlock_in_seconds", 0) // 60) + 1 if lockout_info else LOCKOUT_DURATION_MINUTES
            logger.warning("Login failed: account locked", email=email)
            return None, None, f"Account locked due to too many failed attempts. Try again in {unlock_minutes} minutes."

        # Find agent
        result = await db.execute(select(Agent).where(Agent.email == email))
        agent = result.scalar_one_or_none()

        if not agent:
            # Record failed attempt even for non-existent accounts (prevent enumeration)
            await self._record_failed_attempt(email)
            logger.warning("Login failed: agent not found", email=email)
            return None, None, "Invalid email or password"

        if not agent.is_active:
            logger.warning("Login failed: agent inactive", email=email)
            return None, None, "Account is inactive"

        if not self.verify_password(password, agent.password_hash):
            # Record failed attempt
            failed_count = await self._record_failed_attempt(email)
            remaining = MAX_FAILED_ATTEMPTS - failed_count
            logger.warning(
                "Login failed: invalid password",
                email=email,
                failed_attempts=failed_count,
                remaining_attempts=max(0, remaining),
            )
            if remaining > 0:
                return None, None, f"Invalid email or password. {remaining} attempts remaining."
            else:
                return None, None, f"Account locked due to too many failed attempts. Try again in {LOCKOUT_DURATION_MINUTES} minutes."

        # Successful login - clear failed attempts
        await self._clear_failed_attempts(email)

        # Update last login
        agent.last_login = datetime.utcnow()
        agent.is_online = True
        await db.commit()

        # Generate token
        token = self.create_access_token(
            agent_id=agent.id,
            email=agent.email,
            role=agent.role.value,
        )

        logger.info("Agent logged in", agent_id=str(agent.id), email=email)

        return agent, token, None

    async def get_agent_by_id(
        self,
        db: AsyncSession,
        agent_id: UUID,
    ) -> Optional[Agent]:
        """
        Get an agent by ID.

        Args:
            db: Database session
            agent_id: Agent UUID

        Returns:
            Agent if found, None otherwise
        """
        result = await db.execute(select(Agent).where(Agent.id == agent_id))
        return result.scalar_one_or_none()

    async def get_agent_by_email(
        self,
        db: AsyncSession,
        email: str,
    ) -> Optional[Agent]:
        """
        Get an agent by email.

        Args:
            db: Database session
            email: Agent email

        Returns:
            Agent if found, None otherwise
        """
        result = await db.execute(select(Agent).where(Agent.email == email))
        return result.scalar_one_or_none()

    async def change_password(
        self,
        db: AsyncSession,
        agent_id: UUID,
        old_password: str,
        new_password: str,
    ) -> bool:
        """
        Change an agent's password.

        Args:
            db: Database session
            agent_id: Agent UUID
            old_password: Current password
            new_password: New password

        Returns:
            True if successful, False otherwise
        """
        agent = await self.get_agent_by_id(db, agent_id)
        if not agent:
            return False

        if not self.verify_password(old_password, agent.password_hash):
            logger.warning("Password change failed: invalid old password", agent_id=str(agent_id))
            return False

        agent.password_hash = self.hash_password(new_password)
        await db.commit()

        logger.info("Password changed", agent_id=str(agent_id))
        return True

    async def reset_password(
        self,
        db: AsyncSession,
        agent_id: UUID,
        new_password: str,
    ) -> bool:
        """
        Reset an agent's password (admin only).

        Args:
            db: Database session
            agent_id: Agent UUID
            new_password: New password

        Returns:
            True if successful, False otherwise
        """
        agent = await self.get_agent_by_id(db, agent_id)
        if not agent:
            return False

        agent.password_hash = self.hash_password(new_password)
        await db.commit()

        logger.info("Password reset", agent_id=str(agent_id))
        return True

    async def logout(
        self,
        db: AsyncSession,
        agent_id: UUID,
    ) -> bool:
        """
        Log out an agent (set offline).

        Releases all conversation locks and unassigns non-closed
        conversations so other agents can pick them up immediately.

        Args:
            db: Database session
            agent_id: Agent UUID

        Returns:
            True if successful
        """
        agent = await self.get_agent_by_id(db, agent_id)
        if agent:
            agent.is_online = False

            # Release all conversation locks held by this agent
            from app.services.conversation_lock_service import conversation_lock_service
            await conversation_lock_service.release_all_agent_locks(db, agent_id)

            # Unassign all non-closed conversations on explicit logout
            # Check global AI setting to decide whether AI should take over
            from app.models.conversation import Conversation, ConversationStatus
            from app.services.settings_service import settings_service
            ai_enabled = await settings_service.is_ai_enabled(db)
            result = await db.execute(
                update(Conversation)
                .where(
                    Conversation.assigned_to_id == agent_id,
                    Conversation.status != ConversationStatus.CLOSED,
                )
                .values(
                    assigned_to_id=None,
                    assigned_at=None,
                    ai_handled=ai_enabled,
                    needs_attention=not ai_enabled,
                )
            )
            unassigned_count = result.rowcount
            if unassigned_count > 0:
                logger.info(
                    f"Unassigned {unassigned_count} conversations on agent logout",
                    agent_id=str(agent_id),
                    ai_enabled=ai_enabled,
                )

            await db.commit()
            logger.info("Agent logged out", agent_id=str(agent_id))
        return True

    async def get_all_agents(
        self,
        db: AsyncSession,
        include_inactive: bool = False,
    ) -> list[Agent]:
        """
        Get all agents.

        Args:
            db: Database session
            include_inactive: Whether to include inactive agents

        Returns:
            List of agents
        """
        query = select(Agent).order_by(Agent.name)
        if not include_inactive:
            query = query.where(Agent.is_active == True)

        result = await db.execute(query)
        return list(result.scalars().all())

    async def increment_conversations_handled(
        self,
        db: AsyncSession,
        agent_id: UUID,
    ) -> None:
        """Increment conversations_handled counter for an agent."""
        agent = await self.get_agent_by_id(db, agent_id)
        if agent:
            agent.conversations_handled += 1
            await db.commit()

    async def increment_messages_sent(
        self,
        db: AsyncSession,
        agent_id: UUID,
    ) -> None:
        """Increment messages_sent counter for an agent."""
        agent = await self.get_agent_by_id(db, agent_id)
        if agent:
            agent.messages_sent += 1
            await db.commit()

    async def update_avg_response_time(
        self,
        db: AsyncSession,
        agent_id: UUID,
        response_time_seconds: int,
    ) -> None:
        """
        Update average response time using running average.

        Args:
            db: Database session
            agent_id: Agent UUID
            response_time_seconds: The response time to add to the average
        """
        agent = await self.get_agent_by_id(db, agent_id)
        if agent:
            # Calculate running average
            if agent.messages_sent > 0:
                total_time = agent.avg_response_time_seconds * agent.messages_sent
                new_total = total_time + response_time_seconds
                agent.avg_response_time_seconds = new_total // (agent.messages_sent + 1)
            else:
                agent.avg_response_time_seconds = response_time_seconds
            await db.commit()


# Singleton instance
auth_service = AuthService()

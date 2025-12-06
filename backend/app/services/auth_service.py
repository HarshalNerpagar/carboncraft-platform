"""
CarbonCraft AI System - Authentication Service

Handles agent authentication, JWT tokens, and password management.
"""

from datetime import datetime, timedelta
from typing import Optional
from uuid import UUID

import bcrypt
import structlog
from jose import JWTError, jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import Agent, AgentRole

logger = structlog.get_logger(__name__)

# JWT Configuration
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_HOURS = 24


class AuthService:
    """Service for handling authentication operations."""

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
    ) -> Optional[tuple[Agent, str]]:
        """
        Authenticate an agent and return JWT token.

        Args:
            db: Database session
            email: Agent email
            password: Plain text password

        Returns:
            Tuple of (Agent, token) if successful, None otherwise
        """
        # Find agent
        result = await db.execute(select(Agent).where(Agent.email == email))
        agent = result.scalar_one_or_none()

        if not agent:
            logger.warning("Login failed: agent not found", email=email)
            return None

        if not agent.is_active:
            logger.warning("Login failed: agent inactive", email=email)
            return None

        if not self.verify_password(password, agent.password_hash):
            logger.warning("Login failed: invalid password", email=email)
            return None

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

        return agent, token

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

        Args:
            db: Database session
            agent_id: Agent UUID

        Returns:
            True if successful
        """
        agent = await self.get_agent_by_id(db, agent_id)
        if agent:
            agent.is_online = False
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

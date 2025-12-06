"""
CarbonCraft AI System - API Dependencies

Provides dependency injection for authentication and authorization.
"""

from typing import Optional
from uuid import UUID

import structlog
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models import Agent, AgentRole
from app.services.auth_service import auth_service

logger = structlog.get_logger(__name__)

# Cookie name for HTTP-only token storage
COOKIE_NAME = "carboncraft_token"

# Security scheme for fallback to Authorization header
security = HTTPBearer(auto_error=False)


async def get_current_agent(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> Agent:
    """
    Get the current authenticated agent from JWT token.

    Reads token from HTTP-only cookie first, falls back to Authorization header
    for API clients that cannot use cookies.

    Args:
        request: FastAPI Request object for cookie access
        credentials: Bearer token from Authorization header (fallback)
        db: Database session

    Returns:
        Authenticated Agent

    Raises:
        HTTPException: If token is missing, invalid, or agent not found
    """
    # Try to get token from HTTP-only cookie first (more secure)
    token = request.cookies.get(COOKIE_NAME)

    # Fall back to Authorization header for API clients
    if not token and credentials:
        token = credentials.credentials

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = auth_service.verify_token(token)

    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    agent_id = payload.get("sub")
    if not agent_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token payload",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        agent = await auth_service.get_agent_by_id(db, UUID(agent_id))
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid agent ID in token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not agent:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Agent not found",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not agent.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Agent account is deactivated",
        )

    return agent


async def get_current_agent_optional(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> Optional[Agent]:
    """
    Get the current agent if authenticated, None otherwise.

    For endpoints that work with or without authentication.
    """
    # Check if there's a token in cookie or header
    token = request.cookies.get(COOKIE_NAME)
    if not token and not credentials:
        return None

    try:
        return await get_current_agent(request, credentials, db)
    except HTTPException:
        return None


def require_role(*roles: AgentRole):
    """
    Dependency factory that requires specific roles.

    Args:
        roles: Allowed roles for this endpoint

    Returns:
        Dependency function that validates role

    Example:
        @router.get("/admin-only")
        async def admin_endpoint(agent: Agent = Depends(require_role(AgentRole.ADMIN))):
            ...
    """
    async def role_checker(
        agent: Agent = Depends(get_current_agent),
    ) -> Agent:
        if agent.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires role: {', '.join(r.value for r in roles)}",
            )
        return agent

    return role_checker


# Convenience dependencies
require_admin = require_role(AgentRole.ADMIN)
require_agent_or_admin = require_role(AgentRole.ADMIN, AgentRole.AGENT)

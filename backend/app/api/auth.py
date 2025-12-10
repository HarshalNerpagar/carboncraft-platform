"""
CarbonCraft AI System - Authentication API Endpoints

Handles login, logout, and password management.
Uses HTTP-only cookies for secure token storage.
"""

from typing import Optional

import structlog
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.models import Agent, AgentRole
from app.api.deps import get_current_agent, require_admin
from app.services.auth_service import auth_service

# Cookie settings
COOKIE_NAME = "carboncraft_token"
COOKIE_MAX_AGE = 86400  # 24 hours in seconds

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/auth", tags=["Authentication"])


# ===========================================
# Request/Response Schemas
# ===========================================


class LoginRequest(BaseModel):
    """Login request body."""

    email: EmailStr
    password: str = Field(..., min_length=1)


class LoginResponse(BaseModel):
    """Login response with token and agent info."""

    token: str
    agent: dict


class AgentResponse(BaseModel):
    """Agent info response."""

    id: str
    email: str
    name: str
    phone: Optional[str]
    avatar_url: Optional[str]
    role: str
    is_active: bool
    is_online: bool
    conversations_handled: int
    messages_sent: int
    last_login: Optional[str]
    created_at: str


class ChangePasswordRequest(BaseModel):
    """Change password request body."""

    old_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=6)


class RegisterAgentRequest(BaseModel):
    """Register new agent request (admin only)."""

    email: EmailStr
    password: str = Field(..., min_length=6)
    name: str = Field(..., min_length=1, max_length=100)
    role: str = Field(default="agent")
    phone: Optional[str] = None


class UpdateAgentRequest(BaseModel):
    """Update agent request."""

    name: Optional[str] = Field(None, min_length=1, max_length=100)
    phone: Optional[str] = None
    avatar_url: Optional[str] = None
    role: Optional[str] = None
    is_active: Optional[bool] = None


class ResetPasswordRequest(BaseModel):
    """Reset password request (admin only)."""

    new_password: str = Field(..., min_length=6)


# ===========================================
# Helper Functions
# ===========================================


def agent_to_response(agent: Agent) -> dict:
    """Convert Agent model to response dict."""
    return {
        "id": str(agent.id),
        "email": agent.email,
        "name": agent.name,
        "phone": agent.phone,
        "avatar_url": agent.avatar_url,
        "role": agent.role.value,
        "is_active": agent.is_active,
        "is_online": agent.is_online,
        "conversations_handled": agent.conversations_handled,
        "messages_sent": agent.messages_sent,
        "avg_response_time_seconds": agent.avg_response_time_seconds,
        "last_login": agent.last_login.isoformat() if agent.last_login else None,
        "created_at": agent.created_at.isoformat(),
        "updated_at": agent.updated_at.isoformat(),
    }


# ===========================================
# Auth Endpoints
# ===========================================


@router.post("/login", response_model=LoginResponse)
async def login(
    request: LoginRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """
    Authenticate agent and return JWT token.

    Sets token as HTTP-only cookie for XSS protection.
    Also returns token in body for backwards compatibility.

    Account Lockout:
    - After 5 failed attempts, account is locked for 15 minutes
    - Error messages indicate remaining attempts
    """
    agent, token, error_message = await auth_service.authenticate(
        db, request.email, request.password
    )

    if error_message:
        # Determine if this is a lockout (403) or invalid credentials (401)
        if "locked" in error_message.lower():
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=error_message,
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=error_message,
        )

    # Refresh agent to load all attributes after session commit
    await db.refresh(agent)

    # Set HTTP-only cookie
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=COOKIE_MAX_AGE,
        httponly=True,  # Prevents JavaScript access - XSS protection
        samesite="lax",  # CSRF protection
        secure=settings.is_production,  # Only send over HTTPS in production
        path="/",
    )

    return LoginResponse(
        token=token,
        agent=agent_to_response(agent),
    )


@router.post("/logout")
async def logout(
    response: Response,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """
    Log out current agent.

    Sets agent status to offline and clears the auth cookie.
    """
    await auth_service.logout(db, agent.id)

    # Clear the HTTP-only cookie
    response.delete_cookie(
        key=COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.is_production,
    )

    return {"message": "Logged out successfully"}


@router.get("/me", response_model=AgentResponse)
async def get_current_user(
    agent: Agent = Depends(get_current_agent),
):
    """
    Get current authenticated agent info.
    """
    return agent_to_response(agent)


@router.put("/password")
async def change_password(
    request: ChangePasswordRequest,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """
    Change current agent's password.

    Requires old password for verification.
    """
    success = await auth_service.change_password(
        db,
        agent.id,
        request.old_password,
        request.new_password,
    )

    if not success:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid old password",
        )

    return {"message": "Password changed successfully"}


@router.post("/refresh")
async def refresh_token(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """
    Refresh the authentication token.

    Reads the current token from cookie and issues a new one if valid.
    """
    # Read token from cookie
    token = request.cookies.get(COOKIE_NAME)

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="No authentication token found",
        )

    # Verify existing token
    payload = auth_service.verify_token(token)

    if not payload:
        # Clear invalid cookie
        response.delete_cookie(
            key=COOKIE_NAME,
            path="/",
            httponly=True,
            samesite="lax",
            secure=settings.is_production,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        )

    agent_id = payload.get("sub")
    if not agent_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token payload",
        )

    from uuid import UUID
    try:
        agent = await auth_service.get_agent_by_id(db, UUID(agent_id))
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid agent ID in token",
        )

    if not agent or not agent.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Agent not found or inactive",
        )

    # Generate new token
    new_token = auth_service.create_access_token(
        agent_id=agent.id,
        email=agent.email,
        role=agent.role.value,
    )

    # Set new HTTP-only cookie
    response.set_cookie(
        key=COOKIE_NAME,
        value=new_token,
        max_age=COOKIE_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=settings.is_production,
        path="/",
    )

    return {
        "message": "Token refreshed successfully",
        "agent": agent_to_response(agent),
    }


# ===========================================
# Agent Management Endpoints (Admin Only)
# ===========================================


@router.get("/agents")
async def list_agents(
    include_inactive: bool = False,
    current_agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """
    List all agents.

    Any authenticated agent can view the list (needed for assignments/transfers).
    Only admins can see inactive agents.
    """
    # Non-admins can only see active agents
    if current_agent.role != AgentRole.ADMIN:
        include_inactive = False

    agents = await auth_service.get_all_agents(db, include_inactive)
    return {
        "agents": [agent_to_response(a) for a in agents],
        "total": len(agents),
    }


@router.post("/agents", status_code=status.HTTP_201_CREATED)
async def create_agent(
    request: RegisterAgentRequest,
    admin: Agent = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """
    Create a new agent (admin only).
    """
    try:
        role = AgentRole(request.role)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid role: {request.role}. Must be admin, agent, or viewer",
        )

    try:
        agent = await auth_service.register_agent(
            db,
            email=request.email,
            password=request.password,
            name=request.name,
            role=role,
            phone=request.phone,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )

    return agent_to_response(agent)


@router.get("/agents/{agent_id}")
async def get_agent(
    agent_id: str,
    admin: Agent = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """
    Get a specific agent by ID (admin only).
    """
    from uuid import UUID

    try:
        uuid = UUID(agent_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid agent ID format",
        )

    agent = await auth_service.get_agent_by_id(db, uuid)
    if not agent:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent not found",
        )

    return agent_to_response(agent)


@router.patch("/agents/{agent_id}")
async def update_agent(
    agent_id: str,
    request: UpdateAgentRequest,
    admin: Agent = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """
    Update an agent (admin only).
    """
    from uuid import UUID

    try:
        uuid = UUID(agent_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid agent ID format",
        )

    agent = await auth_service.get_agent_by_id(db, uuid)
    if not agent:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent not found",
        )

    # Update fields
    if request.name is not None:
        agent.name = request.name
    if request.phone is not None:
        agent.phone = request.phone
    if request.avatar_url is not None:
        agent.avatar_url = request.avatar_url
    if request.is_active is not None:
        agent.is_active = request.is_active
    if request.role is not None:
        try:
            agent.role = AgentRole(request.role)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid role: {request.role}",
            )

    await db.commit()
    await db.refresh(agent)

    return agent_to_response(agent)


@router.post("/agents/{agent_id}/reset-password")
async def reset_agent_password(
    agent_id: str,
    request: ResetPasswordRequest,
    admin: Agent = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """
    Reset an agent's password (admin only).
    """
    from uuid import UUID

    try:
        uuid = UUID(agent_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid agent ID format",
        )

    success = await auth_service.reset_password(db, uuid, request.new_password)

    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent not found",
        )

    return {"message": "Password reset successfully"}

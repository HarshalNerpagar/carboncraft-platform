"""
CarbonCraft Admin API - Settings Endpoints

Provides API endpoints for viewing and managing system settings.
"""

from typing import Optional

import structlog
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.agent import Agent
from app.api.deps import get_current_agent, require_admin
from app.services.settings_service import settings_service


logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/settings", tags=["Settings"])


# ===========================================
# Request/Response Schemas
# ===========================================


class AISettingsUpdate(BaseModel):
    """AI settings update request."""
    enabled: Optional[bool] = None
    model: Optional[str] = Field(None, max_length=100)
    temperature: Optional[float] = Field(None, ge=0.0, le=1.0)
    max_tokens: Optional[int] = Field(None, ge=100, le=4096)
    confidence_threshold: Optional[float] = Field(None, ge=0.0, le=1.0)
    escalation_keywords: Optional[list[str]] = None


class BusinessHoursUpdate(BaseModel):
    """Business hours settings update request."""
    enabled: Optional[bool] = None
    start: Optional[str] = Field(None, pattern=r"^\d{2}:\d{2}(:\d{2})?$")
    end: Optional[str] = Field(None, pattern=r"^\d{2}:\d{2}(:\d{2})?$")
    days: Optional[list[int]] = Field(None, description="1=Monday, 7=Sunday")
    after_hours_message: Optional[str] = Field(None, max_length=1000)


class GreetingsUpdate(BaseModel):
    """Greeting settings update request."""
    welcome_enabled: Optional[bool] = None
    welcome_message: Optional[str] = Field(None, max_length=1000)
    returning_message: Optional[str] = Field(None, max_length=1000)


class ResponseSettingsUpdate(BaseModel):
    """Response settings update request."""
    typing_indicator_enabled: Optional[bool] = None
    typing_delay_ms: Optional[int] = Field(None, ge=0, le=5000)
    response_delay_ms: Optional[int] = Field(None, ge=0, le=5000)


class LeadScoringUpdate(BaseModel):
    """Lead scoring settings update request."""
    enabled: Optional[bool] = None
    hot_threshold: Optional[int] = Field(None, ge=0, le=100)
    warm_threshold: Optional[int] = Field(None, ge=0, le=100)
    decay_enabled: Optional[bool] = None
    decay_hours: Optional[int] = Field(None, ge=1, le=168)


class NotificationsUpdate(BaseModel):
    """Notification settings update request."""
    email_enabled: Optional[bool] = None
    email: Optional[str] = Field(None, max_length=255)
    slack_enabled: Optional[bool] = None
    slack_webhook_url: Optional[str] = Field(None, max_length=500)


class SettingsUpdateRequest(BaseModel):
    """Combined settings update request."""
    ai: Optional[AISettingsUpdate] = None
    business_hours: Optional[BusinessHoursUpdate] = None
    greetings: Optional[GreetingsUpdate] = None
    response: Optional[ResponseSettingsUpdate] = None
    lead_scoring: Optional[LeadScoringUpdate] = None
    notifications: Optional[NotificationsUpdate] = None


# ===========================================
# Endpoints
# ===========================================


@router.get("")
async def get_settings(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Get all system settings.

    Any authenticated agent can view settings.
    """
    settings_dict = await settings_service.get_settings_dict(db)
    return settings_dict


@router.put("")
async def update_settings(
    request: SettingsUpdateRequest,
    db: AsyncSession = Depends(get_db),
    admin: Agent = Depends(require_admin),
):
    """
    Update system settings (admin only).

    Only include the sections you want to update.
    """
    updates = {}

    # Map request fields to database columns
    if request.ai:
        if request.ai.enabled is not None:
            updates["ai_enabled"] = request.ai.enabled
        if request.ai.model is not None:
            updates["ai_model"] = request.ai.model
        if request.ai.temperature is not None:
            updates["ai_temperature"] = request.ai.temperature
        if request.ai.max_tokens is not None:
            updates["ai_max_tokens"] = request.ai.max_tokens
        if request.ai.confidence_threshold is not None:
            updates["ai_confidence_threshold"] = request.ai.confidence_threshold
        if request.ai.escalation_keywords is not None:
            updates["ai_escalation_keywords"] = request.ai.escalation_keywords

    if request.business_hours:
        if request.business_hours.enabled is not None:
            updates["business_hours_enabled"] = request.business_hours.enabled
        if request.business_hours.start is not None:
            updates["business_hours_start"] = request.business_hours.start
        if request.business_hours.end is not None:
            updates["business_hours_end"] = request.business_hours.end
        if request.business_hours.days is not None:
            updates["business_days"] = request.business_hours.days
        if request.business_hours.after_hours_message is not None:
            updates["after_hours_message"] = request.business_hours.after_hours_message

    if request.greetings:
        if request.greetings.welcome_enabled is not None:
            updates["welcome_message_enabled"] = request.greetings.welcome_enabled
        if request.greetings.welcome_message is not None:
            updates["welcome_message"] = request.greetings.welcome_message
        if request.greetings.returning_message is not None:
            updates["returning_customer_message"] = request.greetings.returning_message

    if request.response:
        if request.response.typing_indicator_enabled is not None:
            updates["typing_indicator_enabled"] = request.response.typing_indicator_enabled
        if request.response.typing_delay_ms is not None:
            updates["typing_delay_ms"] = request.response.typing_delay_ms
        if request.response.response_delay_ms is not None:
            updates["response_delay_ms"] = request.response.response_delay_ms

    if request.lead_scoring:
        if request.lead_scoring.enabled is not None:
            updates["lead_scoring_enabled"] = request.lead_scoring.enabled
        if request.lead_scoring.hot_threshold is not None:
            updates["hot_lead_threshold"] = request.lead_scoring.hot_threshold
        if request.lead_scoring.warm_threshold is not None:
            updates["warm_lead_threshold"] = request.lead_scoring.warm_threshold
        if request.lead_scoring.decay_enabled is not None:
            updates["score_decay_enabled"] = request.lead_scoring.decay_enabled
        if request.lead_scoring.decay_hours is not None:
            updates["score_decay_hours"] = request.lead_scoring.decay_hours

    if request.notifications:
        if request.notifications.email_enabled is not None:
            updates["email_notifications_enabled"] = request.notifications.email_enabled
        if request.notifications.email is not None:
            updates["notification_email"] = request.notifications.email
        if request.notifications.slack_enabled is not None:
            updates["slack_notifications_enabled"] = request.notifications.slack_enabled
        if request.notifications.slack_webhook_url is not None:
            updates["slack_webhook_url"] = request.notifications.slack_webhook_url

    if not updates:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No settings to update",
        )

    logger.info(
        "Admin updating settings",
        admin_id=str(admin.id),
        admin_email=admin.email,
        updates=list(updates.keys()),
    )

    settings = await settings_service.update_settings(
        db=db,
        updates=updates,
        updated_by_id=admin.id,
    )

    return settings.to_dict()


@router.patch("/ai")
async def update_ai_settings(
    request: AISettingsUpdate,
    db: AsyncSession = Depends(get_db),
    admin: Agent = Depends(require_admin),
):
    """Update AI settings only (admin only)."""
    full_request = SettingsUpdateRequest(ai=request)
    return await update_settings(full_request, db, admin)


@router.patch("/business-hours")
async def update_business_hours(
    request: BusinessHoursUpdate,
    db: AsyncSession = Depends(get_db),
    admin: Agent = Depends(require_admin),
):
    """Update business hours settings only (admin only)."""
    full_request = SettingsUpdateRequest(business_hours=request)
    return await update_settings(full_request, db, admin)


@router.patch("/greetings")
async def update_greetings(
    request: GreetingsUpdate,
    db: AsyncSession = Depends(get_db),
    admin: Agent = Depends(require_admin),
):
    """Update greeting settings only (admin only)."""
    full_request = SettingsUpdateRequest(greetings=request)
    return await update_settings(full_request, db, admin)


@router.patch("/lead-scoring")
async def update_lead_scoring(
    request: LeadScoringUpdate,
    db: AsyncSession = Depends(get_db),
    admin: Agent = Depends(require_admin),
):
    """Update lead scoring settings only (admin only)."""
    full_request = SettingsUpdateRequest(lead_scoring=request)
    return await update_settings(full_request, db, admin)


@router.get("/ai/status")
async def get_ai_status(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Get current AI status.

    Returns whether AI is enabled and within business hours.
    """
    ai_config = await settings_service.get_ai_config(db)
    within_hours = await settings_service.is_within_business_hours(db)

    return {
        "ai_enabled": ai_config["enabled"],
        "within_business_hours": within_hours,
        "effective_status": ai_config["enabled"] and within_hours,
        "model": ai_config["model"],
    }


@router.post("/ai/toggle")
async def toggle_ai(
    db: AsyncSession = Depends(get_db),
    admin: Agent = Depends(require_admin),
):
    """
    Toggle AI on/off (admin only).

    Convenience endpoint for quickly enabling/disabling AI.
    """
    settings = await settings_service.get_settings(db)
    new_state = not settings.ai_enabled

    await settings_service.update_settings(
        db=db,
        updates={"ai_enabled": new_state},
        updated_by_id=admin.id,
    )

    logger.info(
        "AI toggled",
        admin_id=str(admin.id),
        new_state="enabled" if new_state else "disabled",
    )

    return {
        "ai_enabled": new_state,
        "message": f"AI has been {'enabled' if new_state else 'disabled'}",
    }

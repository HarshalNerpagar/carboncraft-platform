"""
Internal Context API for Claude Agent service.

This endpoint provides conversation context for returning users, enabling
the Claude Agent to continue conversations naturally without re-greeting
or asking information it already knows.

Uses the existing context_builder service which has optimized logic for
token-efficient context building.
"""

from typing import Optional
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.core.config import settings
from app.services.context_builder import context_builder

logger = structlog.get_logger(__name__)

router = APIRouter()


class ContextRequest(BaseModel):
    """Request for conversation context."""
    conversation_id: UUID
    customer_id: Optional[UUID] = None
    phone: str
    current_message: str
    max_messages: int = 10
    include_orders: bool = True


class ContextResponse(BaseModel):
    """Response with formatted conversation context."""
    success: bool = True
    context: Optional[dict] = None
    token_estimate: int = 0
    error: Optional[str] = None


def verify_internal_api_key(x_api_key: str = Header(..., alias="X-API-Key")) -> bool:
    """
    Verify internal API key for service-to-service communication.

    This ensures only authorized services (like claude-agent) can access this endpoint.
    """
    if x_api_key != settings.internal_api_key:
        logger.warning("Invalid internal API key attempt")
        raise HTTPException(status_code=403, detail="Invalid API key")
    return True


@router.post("/get-context", response_model=ContextResponse)
async def get_conversation_context(
    request: ContextRequest,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_internal_api_key)
):
    """
    Get formatted conversation context for Claude Agent.

    This endpoint leverages the existing context_builder service to return:
    - Customer profile (name, order count, lifetime value)
    - Conversation summary (stage, interests, objections)
    - Recent messages from database
    - Order history

    All formatted for system prompt injection with minimal tokens.

    Args:
        request: Contains conversation_id, customer_id, phone, current_message
        db: Database session
        _: Internal API key verification (via dependency)

    Returns:
        ContextResponse with formatted context for Claude's system prompt
    """
    try:
        phone_suffix = request.phone[-4:] if request.phone else "????"

        logger.info(
            "Fetching conversation context",
            phone=phone_suffix,
            conversation_id=str(request.conversation_id)[:8],
            has_customer_id=bool(request.customer_id),
        )

        # Get conversation to check if it exists and has history
        from app.models.conversation import Conversation
        from app.models.message import Message
        from sqlalchemy import select, func

        conversation = await db.get(Conversation, request.conversation_id)
        if not conversation:
            logger.info(
                "Conversation not found - new conversation",
                phone=phone_suffix,
                conversation_id=str(request.conversation_id)[:8],
            )
            return ContextResponse(
                success=True,
                context=None,
                token_estimate=0,
            )

        # Get message count to determine if this is a returning user
        message_count_result = await db.execute(
            select(func.count(Message.id))
            .where(Message.conversation_id == request.conversation_id)
        )
        message_count = message_count_result.scalar() or 0

        # If no previous messages, this is a new conversation
        if message_count == 0:
            logger.info(
                "No previous messages - new conversation",
                phone=phone_suffix,
            )
            return ContextResponse(
                success=True,
                context={"is_returning_user": False, "message_count": 0},
                token_estimate=0,
            )

        # Get customer_id from conversation if not provided
        customer_id = request.customer_id or conversation.customer_id

        if not customer_id:
            logger.warning(
                "No customer_id available",
                phone=phone_suffix,
                conversation_id=str(request.conversation_id)[:8],
            )
            return ContextResponse(
                success=True,
                context={"is_returning_user": True, "message_count": message_count},
                token_estimate=0,
            )

        # Use context_builder to get full context
        # This leverages the existing optimized logic
        context = await context_builder.build_extended_context(
            db=db,
            conversation_id=request.conversation_id,
            customer_id=customer_id,
            new_message=request.current_message,
            max_messages=request.max_messages,
        )

        # Format response for claude-agent consumption
        formatted_context = {
            # Customer profile
            "customer_formatted": context.get("customer_formatted", ""),

            # Conversation summary
            "conversation_formatted": context.get("conversation_formatted", ""),

            # Recent messages (last N for prompt)
            "recent_messages": context.get("recent_messages", []),

            # Order history
            "order_history_formatted": context.get("order_history_formatted", ""),

            # Meta information
            "is_returning_user": message_count > 0,
            "message_count": context.get("message_count", message_count),

            # Intent and stage for continuity
            "detected_intent": context.get("detected_intent"),
            "is_buying_signal": context.get("is_buying_signal", False),

            # Raw data for advanced use
            "customer": context.get("customer", {}),
            "conversation_summary": context.get("conversation_summary"),
        }

        # Estimate tokens (4 chars ~ 1 token)
        token_estimate = 0
        token_estimate += len(formatted_context.get("customer_formatted", "")) // 4
        token_estimate += len(formatted_context.get("conversation_formatted", "")) // 4
        token_estimate += len(formatted_context.get("order_history_formatted", "")) // 4
        for msg in formatted_context.get("recent_messages", []):
            token_estimate += len(msg.get("content", "")) // 4

        logger.info(
            "Conversation context retrieved",
            phone=phone_suffix,
            conversation_id=str(request.conversation_id)[:8],
            message_count=message_count,
            is_returning=True,
            token_estimate=token_estimate,
        )

        return ContextResponse(
            success=True,
            context=formatted_context,
            token_estimate=token_estimate,
        )

    except Exception as e:
        logger.error(
            "Error fetching conversation context",
            phone=request.phone[-4:] if request.phone else "????",
            conversation_id=str(request.conversation_id)[:8],
            error=str(e),
            error_type=type(e).__name__,
        )

        # Return empty response on error - claude-agent will proceed without context
        return ContextResponse(
            success=False,
            context=None,
            token_estimate=0,
            error=str(e),
        )

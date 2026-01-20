"""
Internal API for Dynamic Few-Shot Example Retrieval.

This endpoint is called by the claude-agent service to fetch semantically similar
successful conversations for use as few-shot examples in prompts.

Uses pgvector for semantic similarity search with sentence-transformers embeddings.
"""

from typing import Optional
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.core.config import settings
from app.services.example_selector import DynamicExampleSelector, get_example_selector

logger = structlog.get_logger(__name__)

router = APIRouter()


class ExamplesRequest(BaseModel):
    """Request for dynamic examples."""
    customer_message: str
    conversation_id: str
    k: int = 3  # Number of examples to retrieve


class ExamplesResponse(BaseModel):
    """Response with formatted examples."""
    examples_text: Optional[str] = None
    example_count: int = 0
    success: bool = True


def verify_internal_api_key(x_api_key: str = Header(..., alias="X-API-Key")) -> bool:
    """
    Verify internal API key for service-to-service communication.

    This ensures only authorized services (like claude-agent) can access this endpoint.
    """
    if x_api_key != settings.internal_api_key:
        logger.warning("Invalid internal API key attempt")
        raise HTTPException(status_code=403, detail="Invalid API key")
    return True


@router.post("/get-examples", response_model=ExamplesResponse)
async def get_dynamic_examples(
    request: ExamplesRequest,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_internal_api_key)
):
    """
    Get dynamic few-shot examples via semantic similarity search.

    This endpoint:
    1. Receives the customer's message and conversation context
    2. Generates an embedding for the query
    3. Performs pgvector cosine similarity search
    4. Returns top-K most similar successful conversations formatted as text

    Args:
        request: Contains customer_message, conversation_id, and k (number of examples)
        db: Database session
        _: Internal API key verification (via dependency)

    Returns:
        ExamplesResponse with formatted examples text
    """
    try:
        logger.info(
            "Fetching dynamic examples",
            conversation_id=request.conversation_id[:8],
            k=request.k,
            message_length=len(request.customer_message)
        )

        # Get conversation context (optional - can be empty string)
        conversation_context = ""
        try:
            from app.models.conversation import Conversation
            conversation = await db.get(Conversation, UUID(request.conversation_id))
            if conversation and conversation.rolling_summary:
                conversation_context = conversation.rolling_summary.summary_text or ""
        except Exception as e:
            logger.warning(
                "Could not load conversation context",
                conversation_id=request.conversation_id[:8],
                error=str(e)
            )

        # Get example selector instance
        selector = get_example_selector()

        # Select examples using semantic search
        examples = await selector.select_examples(
            customer_message=request.customer_message,
            conversation_context=conversation_context,
            k=request.k,
            db=db
        )

        if not examples:
            logger.info(
                "No examples found",
                conversation_id=request.conversation_id[:8]
            )
            return ExamplesResponse(
                examples_text=None,
                example_count=0,
                success=True
            )

        # Format examples as text for prompt injection
        examples_text = selector.format_examples_for_prompt(examples)

        logger.info(
            "Dynamic examples retrieved successfully",
            conversation_id=request.conversation_id[:8],
            example_count=len(examples),
            text_length=len(examples_text)
        )

        return ExamplesResponse(
            examples_text=examples_text,
            example_count=len(examples),
            success=True
        )

    except Exception as e:
        logger.error(
            "Error fetching dynamic examples",
            conversation_id=request.conversation_id[:8],
            error=str(e),
            error_type=type(e).__name__
        )

        # Return empty response on error - claude-agent will use base prompt
        return ExamplesResponse(
            examples_text=None,
            example_count=0,
            success=False
        )

"""
CarbonCraft AI System - AI Service (DEPRECATED - Use Claude Agent)

This module is deprecated. All AI operations now route through the Claude Agent service.
This stub exists only for backward compatibility during migration.

Active System:
- Claude Code CLI with Opus 4.5 (via Claude Agent service on port 8001)
- Dynamic few-shot learning with pgvector semantic search
- MCP tools for database access

DO NOT USE THIS SERVICE - All webhook traffic should route to USE_CLAUDE_AGENT=True
"""

from typing import Dict, List, Optional, Any
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)


class AIService:
    """
    DEPRECATED: AI Service stub for backward compatibility.

    All AI operations should use Claude Agent service (port 8001).
    This class exists only to prevent import errors during migration.
    """

    def __init__(self):
        """Initialize minimal stub."""
        logger.warning(
            "AIService initialized - DEPRECATED, use Claude Agent service instead",
            recommendation="Set USE_CLAUDE_AGENT=true in environment"
        )

    async def generate_response_with_smart_context(
        self,
        db: AsyncSession,
        user_message: str,
        customer_id: UUID,
        conversation_id: UUID,
        customer_name: Optional[str] = None,
        phone: Optional[str] = None,
    ) -> str:
        """
        DEPRECATED: This method should not be called.
        All traffic should route to Claude Agent service.
        """
        logger.error(
            "AIService.generate_response_with_smart_context called - THIS SHOULD NOT HAPPEN",
            customer_id=str(customer_id),
            conversation_id=str(conversation_id),
            error="AI service is deprecated, use Claude Agent"
        )
        raise RuntimeError(
            "AIService is deprecated. All traffic should route to Claude Agent service. "
            "Check USE_CLAUDE_AGENT environment variable and webhook routing logic."
        )

    async def generate_response_with_memory(
        self,
        db: AsyncSession,
        user_message: str,
        customer_id: UUID,
        conversation_id: UUID,
        customer_name: Optional[str] = None,
        phone: Optional[str] = None,
    ) -> str:
        """
        DEPRECATED: This method should not be called.
        All traffic should route to Claude Agent service.
        """
        logger.error(
            "AIService.generate_response_with_memory called - THIS SHOULD NOT HAPPEN",
            customer_id=str(customer_id),
            conversation_id=str(conversation_id),
            error="AI service is deprecated, use Claude Agent"
        )
        raise RuntimeError(
            "AIService is deprecated. All traffic should route to Claude Agent service. "
            "Check USE_CLAUDE_AGENT environment variable and webhook routing logic."
        )

    async def generate_response(
        self,
        db: AsyncSession,
        user_message: str,
        customer_id: UUID,
        conversation_id: UUID,
        customer_name: Optional[str] = None,
        phone: Optional[str] = None,
    ) -> str:
        """
        DEPRECATED: This method should not be called.
        All traffic should route to Claude Agent service.
        """
        logger.error(
            "AIService.generate_response called - THIS SHOULD NOT HAPPEN",
            customer_id=str(customer_id),
            conversation_id=str(conversation_id),
            error="AI service is deprecated, use Claude Agent"
        )
        raise RuntimeError(
            "AIService is deprecated. All traffic should route to Claude Agent service. "
            "Check USE_CLAUDE_AGENT environment variable and webhook routing logic."
        )


# Global instance for backward compatibility
ai_service = AIService()

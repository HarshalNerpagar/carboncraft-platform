"""
CarbonCraft AI System - Order Audit Service

Immutable audit logging for all order-related actions.
"""

from typing import Any, Dict, Optional
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.order_audit_log import OrderAuditAction, OrderAuditLog

logger = structlog.get_logger(__name__)


class OrderAuditService:
    """Service for creating immutable audit logs for orders."""

    async def log_action(
        self,
        db: AsyncSession,
        order_id: UUID,
        action: OrderAuditAction,
        agent_id: Optional[UUID] = None,
        description: Optional[str] = None,
        old_value: Optional[Dict[str, Any]] = None,
        new_value: Optional[Dict[str, Any]] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> OrderAuditLog:
        """
        Create an immutable audit log entry.

        Args:
            db: Database session
            order_id: Order being audited
            action: Type of action
            agent_id: Agent who performed the action (None for system)
            description: Human-readable description
            old_value: Previous state (for changes)
            new_value: New state (for changes)
            ip_address: Request IP address
            user_agent: Browser/client info

        Returns:
            Created audit log entry
        """
        audit_log = OrderAuditLog(
            order_id=order_id,
            action=action,
            agent_id=agent_id,
            description=description,
            old_value=old_value,
            new_value=new_value,
            ip_address=ip_address,
            user_agent=user_agent,
        )

        db.add(audit_log)
        await db.flush()

        logger.info(
            "Order audit log created",
            order_id=str(order_id),
            action=action.value,
            agent_id=str(agent_id) if agent_id else None,
        )

        return audit_log

    async def log_order_created(
        self,
        db: AsyncSession,
        order_id: UUID,
        agent_id: Optional[UUID],
        order_data: Dict[str, Any],
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> OrderAuditLog:
        """Log order creation."""
        return await self.log_action(
            db=db,
            order_id=order_id,
            action=OrderAuditAction.CREATED,
            agent_id=agent_id,
            description="Order created",
            new_value=order_data,
            ip_address=ip_address,
            user_agent=user_agent,
        )

    async def log_status_change(
        self,
        db: AsyncSession,
        order_id: UUID,
        agent_id: Optional[UUID],
        old_status: str,
        new_status: str,
        ip_address: Optional[str] = None,
    ) -> OrderAuditLog:
        """Log order status change."""
        return await self.log_action(
            db=db,
            order_id=order_id,
            action=OrderAuditAction.STATUS_CHANGED,
            agent_id=agent_id,
            description=f"Status changed: {old_status} → {new_status}",
            old_value={"status": old_status},
            new_value={"status": new_status},
            ip_address=ip_address,
        )

    async def log_payment_received(
        self,
        db: AsyncSession,
        order_id: UUID,
        agent_id: Optional[UUID],
        amount: float,
        payment_type: str,
        ip_address: Optional[str] = None,
    ) -> OrderAuditLog:
        """Log payment received."""
        return await self.log_action(
            db=db,
            order_id=order_id,
            action=OrderAuditAction.PAYMENT_RECEIVED,
            agent_id=agent_id,
            description=f"Payment received: ₹{amount:.2f} ({payment_type})",
            new_value={"amount": amount, "type": payment_type},
            ip_address=ip_address,
        )

    async def log_flagged_for_review(
        self,
        db: AsyncSession,
        order_id: UUID,
        agent_id: Optional[UUID],
        reason: str,
        ip_address: Optional[str] = None,
    ) -> OrderAuditLog:
        """Log order flagged for review."""
        return await self.log_action(
            db=db,
            order_id=order_id,
            action=OrderAuditAction.FLAGGED_FOR_REVIEW,
            agent_id=agent_id,
            description=reason,
            new_value={"flagged": True, "reason": reason},
            ip_address=ip_address,
        )


# Singleton instance
order_audit_service = OrderAuditService()

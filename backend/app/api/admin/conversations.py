"""
CarbonCraft AI System - Conversations API Endpoints

Endpoints for managing conversations in the admin dashboard.
"""

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional
from uuid import UUID, uuid4

import structlog
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select, or_, and_, case, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from enum import Enum

from app.core.database import get_db

# Directory for storing uploaded files
UPLOADS_DIR = Path(__file__).parent.parent.parent.parent / "uploads"
UPLOADS_DIR.mkdir(exist_ok=True)
from app.models import Agent, Brand, Channel, Conversation, Customer, MetaAdLabel, Message, SenderType, MessageType, ConversationStatus, ConversationChannel, Tag
from app.integrations.whatsapp_client import whatsapp_client, whatsapp_client_for, WhatsAppAPIError
from app.integrations.instagram_client import instagram_client_for, InstagramAPIError
from app.core.config import settings
from app.services.whatsapp_service import WhatsAppService
from app.services.memory_service import memory_service
from app.services.message_media import quoted_message
from app.services.catalogue import (
    build_metalexpress_elements,
    catalogue_summary_text,
    CATALOGUE_IMAGE_ASPECT_RATIO,
)
from app.services.media_security_service import (
    get_media_security_service,
    MediaAccessError,
    MediaTokenExpiredError,
    MediaTokenInvalidError,
    MediaAccessDeniedError,
    MediaNotFoundError,
)
from app.api.deps import get_current_agent, require_agent_or_admin
from app.schemas.conversation import AdSlugCount, ConversationAdInfo
from app.utils.phone import format_phone_display, to_wa_send_number
from app.websocket.manager import connection_manager
from app.websocket.events import NewMessageEvent, ConversationUpdateEvent, ConversationListUpdateEvent

logger = structlog.get_logger(__name__)

router = APIRouter(tags=["Conversations"])
whatsapp_service = WhatsAppService()


# ===========================================
# Server-Side Filtering Architecture (P1-1)
# ===========================================

class ConversationSortField(str, Enum):
    """Available fields for sorting conversations."""
    LAST_ACTIVITY = "last_activity"
    CREATED_AT = "created_at"
    LEAD_SCORE = "lead_score"
    MESSAGE_COUNT = "message_count"
    CUSTOMER_NAME = "customer_name"
    WAITING_TIME = "waiting_time"


class SortOrder(str, Enum):
    """Sort order direction."""
    ASC = "asc"
    DESC = "desc"


class ConversationFilterRequest(BaseModel):
    """Comprehensive filter request for conversations."""
    # Status filters (multiple allowed)
    statuses: Optional[List[str]] = None

    # Channel filters
    channels: Optional[List[str]] = None

    # Assignment filters
    assigned_to_me: Optional[bool] = None
    assigned_to_agent_id: Optional[str] = None
    unassigned_only: Optional[bool] = None

    # AI handling filters
    ai_enabled: Optional[bool] = None
    needs_attention: Optional[bool] = None
    ai_confidence_low: Optional[bool] = None

    # Tag filters (any match)
    tags: Optional[List[str]] = None
    tags_match_all: bool = False  # If True, must match ALL tags

    # Lead score range
    lead_score_min: Optional[int] = None
    lead_score_max: Optional[int] = None

    # Customer search
    customer_search: Optional[str] = None  # Search name/phone

    # Date range filters
    created_after: Optional[datetime] = None
    created_before: Optional[datetime] = None
    last_activity_after: Optional[datetime] = None
    last_activity_before: Optional[datetime] = None

    # Message content search (expensive, use sparingly)
    message_search: Optional[str] = None

    # Sorting
    sort_by: ConversationSortField = ConversationSortField.LAST_ACTIVITY
    sort_order: SortOrder = SortOrder.DESC


class ConversationFilterResponse(BaseModel):
    """Response with filter metadata."""
    items: list
    total: int
    page: int
    page_size: int
    total_pages: int
    filters_applied: dict
    available_filters: dict


class PaginatedResponse(BaseModel):
    """Paginated response wrapper."""
    items: list
    total: int
    page: int
    page_size: int
    total_pages: int


class ConversationWithCustomer(BaseModel):
    """Conversation with customer details."""
    id: str
    customer_id: str
    customer: dict
    status: str
    channel: str
    ai_enabled: bool
    message_count: int
    last_message: Optional[str]
    last_message_at: Optional[str]
    created_at: str
    updated_at: str


class ConversationCountsResponse(BaseModel):
    """Response for conversation counts endpoint - lightweight alternative to fetching all."""
    all: int
    my: int
    unassigned: int
    ai_handling: int
    human_handling: int
    needs_escalation: int
    window_active: int = 0
    window_expiring: int = 0
    replied_waiting: int = 0
    # Ad attribution (spec 2.3). `ads` uses the inbox predicate exactly:
    # conversations.first_ad_at IS NOT NULL.
    ads: int = 0
    ads_unassigned: int = 0
    ad_slugs: List[AdSlugCount] = Field(default_factory=list)


@router.get("/counts", response_model=ConversationCountsResponse)
async def get_conversation_counts(
    brand_id: Optional[str] = Query(default=None, description="Scope counts to a brand UUID"),
    channel: Optional[str] = Query(default=None, description="Scope counts to a channel"),
    current_agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """
    Get conversation counts by category.

    PERFORMANCE: This endpoint returns counts in a single database query,
    avoiding the need to fetch all conversations just to count them.
    Use this instead of fetching all conversations for sidebar badge counts.

    When brand_id is provided, all counts are scoped to that brand (used by the
    per-brand inbox views).
    """
    # Single query with conditional aggregation for all counts
    counts_query = select(
        func.count().label('all_count'),
        func.count().filter(
            Conversation.assigned_to_id == current_agent.id
        ).label('my_count'),
        func.count().filter(
            Conversation.assigned_to_id.is_(None),
            Conversation.status != ConversationStatus.CLOSED
        ).label('unassigned_count'),
        func.count().filter(
            Conversation.ai_handled == True,
            Conversation.status != ConversationStatus.CLOSED
        ).label('ai_handling_count'),
        # Human Handling: ai_handled = FALSE AND status != CLOSED
        func.count().filter(
            Conversation.ai_handled == False,
            Conversation.status != ConversationStatus.CLOSED
        ).label('human_handling_count'),
        # Needs Escalation: status = ESCALATED OR needs_attention = TRUE AND status != CLOSED
        func.count().filter(
            or_(
                Conversation.status == ConversationStatus.ESCALATED,
                Conversation.needs_attention == True
            ),
            Conversation.status != ConversationStatus.CLOSED
        ).label('needs_escalation_count'),
        # Window Active: customer messaged within 24h AND no reply sent after
        func.count().filter(
            Conversation.last_customer_message_at.isnot(None),
            Conversation.last_customer_message_at > func.now() - text("interval '24 hours'"),
            or_(
                Conversation.last_agent_reply_at.is_(None),
                Conversation.last_customer_message_at > Conversation.last_agent_reply_at
            ),
            or_(
                Conversation.last_ai_reply_at.is_(None),
                Conversation.last_customer_message_at > Conversation.last_ai_reply_at
            ),
            Conversation.status != ConversationStatus.CLOSED
        ).label('window_active_count'),
        # Window Expiring: customer messaged 22-24h ago AND no reply (< 2h left!)
        func.count().filter(
            Conversation.last_customer_message_at.isnot(None),
            Conversation.last_customer_message_at > func.now() - text("interval '24 hours'"),
            Conversation.last_customer_message_at < func.now() - text("interval '22 hours'"),
            or_(
                Conversation.last_agent_reply_at.is_(None),
                Conversation.last_customer_message_at > Conversation.last_agent_reply_at
            ),
            or_(
                Conversation.last_ai_reply_at.is_(None),
                Conversation.last_customer_message_at > Conversation.last_ai_reply_at
            ),
            Conversation.status != ConversationStatus.CLOSED
        ).label('window_expiring_count'),
        # Replied (agent replied, waiting for customer response)
        func.count().filter(
            Conversation.last_agent_reply_at.isnot(None),
            Conversation.last_customer_message_at.isnot(None),
            Conversation.last_agent_reply_at > Conversation.last_customer_message_at,
            Conversation.status != ConversationStatus.CLOSED
        ).label('replied_waiting_count'),
        # Ads: came from a Meta ad. The predicate is exactly first_ad_at IS NOT NULL
        # (first touch wins, so the column is set once and never cleared).
        func.count().filter(
            Conversation.first_ad_at.isnot(None)
        ).label('ads_count'),
        # Ad conversations nobody has picked up yet — same "unassigned" definition as
        # the sidebar count above (open only), narrowed to ad-attributed rows.
        func.count().filter(
            Conversation.first_ad_at.isnot(None),
            Conversation.assigned_to_id.is_(None),
            Conversation.status != ConversationStatus.CLOSED
        ).label('ads_unassigned_count'),
    ).select_from(Conversation)

    # The per-slug breakdown cannot be a conditional aggregate (one row per slug), so
    # it gets its own small grouped query — scoped by the SAME brand/channel filters as
    # the aggregate above. Parse the scope once so the two can never drift apart.
    scope_conditions = []

    # Scope every count to a single brand for the per-brand inbox views.
    if brand_id:
        try:
            scope_conditions.append(Conversation.brand_id == UUID(brand_id))
        except ValueError:
            pass  # Ignore invalid brand UUID

    # Scope counts to a channel (whatsapp / instagram) when filtering by channel.
    if channel:
        try:
            scope_conditions.append(Conversation.channel == ConversationChannel(channel))
        except ValueError:
            pass  # Ignore invalid channel

    ad_slugs_query = (
        select(
            Conversation.first_ad_slug.label('slug'),
            func.count().label('slug_count'),
        )
        .select_from(Conversation)
        .where(Conversation.first_ad_slug.isnot(None))
        .group_by(Conversation.first_ad_slug)
        # Descending by count; slug breaks ties so paging/UI order is deterministic.
        .order_by(func.count().desc(), Conversation.first_ad_slug.asc())
    )

    if scope_conditions:
        counts_query = counts_query.where(*scope_conditions)
        ad_slugs_query = ad_slugs_query.where(*scope_conditions)

    result = await db.execute(counts_query)
    row = result.one()

    ad_slugs_result = await db.execute(ad_slugs_query)
    ad_slugs = [
        AdSlugCount(slug=slug_row.slug, count=slug_row.slug_count)
        for slug_row in ad_slugs_result
    ]

    return ConversationCountsResponse(
        all=row.all_count,
        my=row.my_count,
        unassigned=row.unassigned_count,
        ai_handling=row.ai_handling_count,
        human_handling=row.human_handling_count,
        needs_escalation=row.needs_escalation_count,
        window_active=row.window_active_count,
        window_expiring=row.window_expiring_count,
        replied_waiting=row.replied_waiting_count,
        ads=row.ads_count,
        ads_unassigned=row.ads_unassigned_count,
        ad_slugs=ad_slugs,
    )


@router.get("", response_model=PaginatedResponse)
async def get_conversations(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None, description="Search by customer name or phone"),
    assigned_to: Optional[str] = Query(default=None, description="Filter by assignment: 'me', 'unassigned', or agent_id"),
    brand_id: Optional[str] = Query(default=None, description="Filter by brand UUID"),
    channel: Optional[str] = Query(default=None, description="Filter by channel: 'whatsapp' or 'instagram'"),
    source: Optional[str] = Query(default=None, description="Attribution filter: 'ads' or 'organic'"),
    ad_slug: Optional[str] = Query(default=None, description="Narrow to one creative slug"),
    ad_id: Optional[str] = Query(default=None, description="Narrow to one Meta ad id"),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Get paginated list of conversations with server-side search and filtering.

    Args:
        page: Page number (1-indexed)
        page_size: Number of items per page
        status: Filter by conversation status (active, waiting, resolved, archived)
        search: Search by customer name or phone number
        assigned_to: Filter by assignment ('me', 'unassigned', or agent UUID)
        source: 'ads' (first_ad_at IS NOT NULL) or 'organic' (IS NULL)
        ad_slug: Only conversations whose first ad touch carried this creative slug
        ad_id: Only conversations whose first ad touch carried this Meta ad id

    Every filter is applied server-side to BOTH the page query and the count query —
    narrowing client-side on the fetched page would silently lie under pagination.
    """
    # Build base query with customer relationship
    query = select(Conversation).options(selectinload(Conversation.customer)).join(
        Customer, Conversation.customer_id == Customer.id
    )
    count_query = select(func.count()).select_from(Conversation).join(
        Customer, Conversation.customer_id == Customer.id
    )

    # Apply status filter if provided
    if status:
        try:
            status_enum = ConversationStatus(status)
            query = query.where(Conversation.status == status_enum)
            count_query = count_query.where(Conversation.status == status_enum)
        except ValueError:
            pass  # Ignore invalid status values

    # Apply brand filter (server-side — must not be client-side with pagination)
    if brand_id:
        try:
            brand_uuid = UUID(brand_id)
            query = query.where(Conversation.brand_id == brand_uuid)
            count_query = count_query.where(Conversation.brand_id == brand_uuid)
        except ValueError:
            pass  # Ignore invalid brand UUID

    # Apply channel filter (whatsapp / instagram) — server-side
    if channel:
        try:
            channel_enum = ConversationChannel(channel)
            query = query.where(Conversation.channel == channel_enum)
            count_query = count_query.where(Conversation.channel == channel_enum)
        except ValueError:
            pass  # Ignore invalid channel values

    # Ad attribution filters (spec 2.1). The inbox predicate is exactly
    # first_ad_at IS NOT NULL / IS NULL; any other `source` value is ignored, matching
    # the status/brand_id/channel behaviour above.
    if source == "ads":
        query = query.where(Conversation.first_ad_at.isnot(None))
        count_query = count_query.where(Conversation.first_ad_at.isnot(None))
    elif source == "organic":
        query = query.where(Conversation.first_ad_at.is_(None))
        count_query = count_query.where(Conversation.first_ad_at.is_(None))

    # Narrow to one creative. Exact match — slugs are a controlled vocabulary parsed
    # from the ad prefill, not free text.
    if ad_slug and ad_slug.strip():
        slug_value = ad_slug.strip()
        query = query.where(Conversation.first_ad_slug == slug_value)
        count_query = count_query.where(Conversation.first_ad_slug == slug_value)

    # Narrow to one Meta ad — how warm and cold audiences get separated.
    if ad_id and ad_id.strip():
        ad_id_value = ad_id.strip()
        query = query.where(Conversation.first_ad_id == ad_id_value)
        count_query = count_query.where(Conversation.first_ad_id == ad_id_value)

    # Apply search filter (server-side search by customer name or phone)
    if search and search.strip():
        search_term = f"%{search.strip()}%"
        conditions = [Customer.name.ilike(search_term)]
        # Phone matching works on digits only, so "+92 331-8080180" finds the
        # stored "923318080180". Stored Indian numbers have no country code,
        # so a query typed with 91/+91/0 also gets a stripped variant.
        digits = "".join(c for c in search if c.isdigit())
        if digits:
            variants = {digits}
            if len(digits) == 12 and digits.startswith("91"):
                variants.add(digits[2:])
            if len(digits) == 11 and digits.startswith("0"):
                variants.add(digits[1:])
            conditions.extend(Customer.phone.ilike(f"%{v}%") for v in variants)
        else:
            conditions.append(Customer.phone.ilike(search_term))
        search_filter = or_(*conditions)
        query = query.where(search_filter)
        count_query = count_query.where(search_filter)

    # Apply assignment filter
    if assigned_to:
        if assigned_to == 'me':
            query = query.where(Conversation.assigned_to_id == current_agent.id)
            count_query = count_query.where(Conversation.assigned_to_id == current_agent.id)
        elif assigned_to == 'unassigned':
            query = query.where(
                Conversation.assigned_to_id.is_(None),
                Conversation.status != ConversationStatus.CLOSED
            )
            count_query = count_query.where(
                Conversation.assigned_to_id.is_(None),
                Conversation.status != ConversationStatus.CLOSED
            )
        else:
            # Assume it's an agent UUID
            try:
                agent_uuid = UUID(assigned_to)
                query = query.where(Conversation.assigned_to_id == agent_uuid)
                count_query = count_query.where(Conversation.assigned_to_id == agent_uuid)
            except ValueError:
                pass

    # Order by most recent activity first (last customer message or started_at as fallback)
    query = query.order_by(
        func.coalesce(Conversation.last_customer_message_at, Conversation.started_at).desc()
    )

    total_result = await db.execute(count_query)
    total = total_result.scalar() or 0

    # Apply pagination
    offset = (page - 1) * page_size
    query = query.offset(offset).limit(page_size)

    # Execute query
    result = await db.execute(query)
    conversations = result.scalars().all()

    # Format response using optimized helper (batch queries, no N+1)
    items = await _format_conversations(db, conversations)

    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=(total + page_size - 1) // page_size if total > 0 else 1,
    )


# ===========================================
# Advanced Server-Side Filtering (P1-1)
# ===========================================


@router.post("/filter", response_model=ConversationFilterResponse)
async def filter_conversations(
    filters: ConversationFilterRequest,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_agent: Agent = Depends(require_agent_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """
    Advanced filtering endpoint for conversations.

    Supports comprehensive filtering including:
    - Multiple statuses, channels, tags
    - Agent assignment filters
    - AI handling and attention flags
    - Lead score ranges
    - Customer name/phone search
    - Date range filters
    - Full-text message search (use sparingly)
    - Flexible sorting options

    This is the preferred endpoint for complex filtering scenarios.
    """
    # Build base query with joins
    query = (
        select(Conversation)
        .options(selectinload(Conversation.customer))
        .join(Customer, Conversation.customer_id == Customer.id)
    )

    # Track applied filters for response metadata
    filters_applied = {}

    # Status filter (multiple values)
    if filters.statuses:
        valid_statuses = []
        for s in filters.statuses:
            try:
                valid_statuses.append(ConversationStatus(s))
            except ValueError:
                pass  # Ignore invalid values
        if valid_statuses:
            query = query.where(Conversation.status.in_(valid_statuses))
            filters_applied["statuses"] = [s.value for s in valid_statuses]

    # Channel filter
    if filters.channels:
        from app.models import ConversationChannel
        valid_channels = []
        for c in filters.channels:
            try:
                valid_channels.append(ConversationChannel(c))
            except ValueError:
                pass
        if valid_channels:
            query = query.where(Conversation.channel.in_(valid_channels))
            filters_applied["channels"] = [c.value for c in valid_channels]

    # Assignment filters
    if filters.assigned_to_me:
        query = query.where(Conversation.assigned_to_id == current_agent.id)
        filters_applied["assigned_to_me"] = True
    elif filters.unassigned_only:
        query = query.where(Conversation.assigned_to_id.is_(None))
        filters_applied["unassigned_only"] = True
    elif filters.assigned_to_agent_id:
        try:
            agent_uuid = UUID(filters.assigned_to_agent_id)
            query = query.where(Conversation.assigned_to_id == agent_uuid)
            filters_applied["assigned_to_agent_id"] = filters.assigned_to_agent_id
        except ValueError:
            pass

    # AI handling filters
    if filters.ai_enabled is not None:
        query = query.where(Conversation.ai_handled == filters.ai_enabled)
        filters_applied["ai_enabled"] = filters.ai_enabled

    if filters.needs_attention is not None:
        query = query.where(Conversation.needs_attention == filters.needs_attention)
        filters_applied["needs_attention"] = filters.needs_attention

    if filters.ai_confidence_low is not None:
        query = query.where(Conversation.ai_confidence_low == filters.ai_confidence_low)
        filters_applied["ai_confidence_low"] = filters.ai_confidence_low

    # Tag filters
    if filters.tags:
        if filters.tags_match_all:
            # Must contain ALL tags
            for tag in filters.tags:
                query = query.where(Conversation.tags.contains([tag]))
            filters_applied["tags"] = filters.tags
            filters_applied["tags_match_all"] = True
        else:
            # Match ANY tag
            query = query.where(Conversation.tags.overlap(filters.tags))
            filters_applied["tags"] = filters.tags

    # Lead score range (via Customer join)
    if filters.lead_score_min is not None:
        query = query.where(Customer.lead_score >= filters.lead_score_min)
        filters_applied["lead_score_min"] = filters.lead_score_min

    if filters.lead_score_max is not None:
        query = query.where(Customer.lead_score <= filters.lead_score_max)
        filters_applied["lead_score_max"] = filters.lead_score_max

    # Customer search (name or phone)
    if filters.customer_search:
        search_term = f"%{filters.customer_search}%"
        query = query.where(
            or_(
                Customer.name.ilike(search_term),
                Customer.phone.ilike(search_term),
            )
        )
        filters_applied["customer_search"] = filters.customer_search

    # Date range filters
    if filters.created_after:
        query = query.where(Conversation.started_at >= filters.created_after)
        filters_applied["created_after"] = filters.created_after.isoformat()

    if filters.created_before:
        query = query.where(Conversation.started_at <= filters.created_before)
        filters_applied["created_before"] = filters.created_before.isoformat()

    if filters.last_activity_after:
        query = query.where(
            func.coalesce(
                Conversation.last_customer_message_at,
                Conversation.started_at
            ) >= filters.last_activity_after
        )
        filters_applied["last_activity_after"] = filters.last_activity_after.isoformat()

    if filters.last_activity_before:
        query = query.where(
            func.coalesce(
                Conversation.last_customer_message_at,
                Conversation.started_at
            ) <= filters.last_activity_before
        )
        filters_applied["last_activity_before"] = filters.last_activity_before.isoformat()

    # Message content search (expensive operation)
    if filters.message_search:
        # Subquery for conversations with matching messages
        message_subquery = (
            select(Message.conversation_id)
            .where(Message.content.ilike(f"%{filters.message_search}%"))
            .distinct()
        )
        query = query.where(Conversation.id.in_(message_subquery))
        filters_applied["message_search"] = filters.message_search

    # Apply sorting
    sort_column = None
    if filters.sort_by == ConversationSortField.LAST_ACTIVITY:
        sort_column = func.coalesce(Conversation.last_customer_message_at, Conversation.started_at)
    elif filters.sort_by == ConversationSortField.CREATED_AT:
        sort_column = Conversation.started_at
    elif filters.sort_by == ConversationSortField.LEAD_SCORE:
        sort_column = Customer.lead_score
    elif filters.sort_by == ConversationSortField.CUSTOMER_NAME:
        sort_column = Customer.name
    elif filters.sort_by == ConversationSortField.WAITING_TIME:
        # Time since last customer message
        sort_column = func.coalesce(Conversation.last_customer_message_at, Conversation.started_at)
    else:
        sort_column = func.coalesce(Conversation.last_customer_message_at, Conversation.started_at)

    if filters.sort_order == SortOrder.ASC:
        query = query.order_by(sort_column.asc().nullslast())
    else:
        query = query.order_by(sort_column.desc().nullsfirst())

    filters_applied["sort_by"] = filters.sort_by.value
    filters_applied["sort_order"] = filters.sort_order.value

    # Get total count (with same filters but no pagination)
    count_query = (
        select(func.count(Conversation.id))
        .select_from(Conversation)
        .join(Customer, Conversation.customer_id == Customer.id)
    )

    # Re-apply all the same filters for count
    if filters.statuses:
        valid_statuses = [ConversationStatus(s) for s in filters.statuses if s in [e.value for e in ConversationStatus]]
        if valid_statuses:
            count_query = count_query.where(Conversation.status.in_(valid_statuses))
    if filters.channels:
        from app.models import ConversationChannel
        valid_channels = [ConversationChannel(c) for c in filters.channels if c in [e.value for e in ConversationChannel]]
        if valid_channels:
            count_query = count_query.where(Conversation.channel.in_(valid_channels))
    if filters.assigned_to_me:
        count_query = count_query.where(Conversation.assigned_to_id == current_agent.id)
    elif filters.unassigned_only:
        count_query = count_query.where(Conversation.assigned_to_id.is_(None))
    elif filters.assigned_to_agent_id:
        try:
            agent_uuid = UUID(filters.assigned_to_agent_id)
            count_query = count_query.where(Conversation.assigned_to_id == agent_uuid)
        except ValueError:
            pass
    if filters.ai_enabled is not None:
        count_query = count_query.where(Conversation.ai_handled == filters.ai_enabled)
    if filters.needs_attention is not None:
        count_query = count_query.where(Conversation.needs_attention == filters.needs_attention)
    if filters.ai_confidence_low is not None:
        count_query = count_query.where(Conversation.ai_confidence_low == filters.ai_confidence_low)
    if filters.tags:
        if filters.tags_match_all:
            for tag in filters.tags:
                count_query = count_query.where(Conversation.tags.contains([tag]))
        else:
            count_query = count_query.where(Conversation.tags.overlap(filters.tags))
    if filters.lead_score_min is not None:
        count_query = count_query.where(Customer.lead_score >= filters.lead_score_min)
    if filters.lead_score_max is not None:
        count_query = count_query.where(Customer.lead_score <= filters.lead_score_max)
    if filters.customer_search:
        search_term = f"%{filters.customer_search}%"
        count_query = count_query.where(
            or_(Customer.name.ilike(search_term), Customer.phone.ilike(search_term))
        )
    if filters.created_after:
        count_query = count_query.where(Conversation.started_at >= filters.created_after)
    if filters.created_before:
        count_query = count_query.where(Conversation.started_at <= filters.created_before)
    if filters.last_activity_after:
        count_query = count_query.where(
            func.coalesce(Conversation.last_customer_message_at, Conversation.started_at) >= filters.last_activity_after
        )
    if filters.last_activity_before:
        count_query = count_query.where(
            func.coalesce(Conversation.last_customer_message_at, Conversation.started_at) <= filters.last_activity_before
        )
    if filters.message_search:
        message_subquery = (
            select(Message.conversation_id)
            .where(Message.content.ilike(f"%{filters.message_search}%"))
            .distinct()
        )
        count_query = count_query.where(Conversation.id.in_(message_subquery))

    total_result = await db.execute(count_query)
    total = total_result.scalar() or 0

    # Apply pagination
    offset = (page - 1) * page_size
    query = query.offset(offset).limit(page_size)

    # Execute query
    result = await db.execute(query)
    conversations = result.scalars().all()

    # Format response using existing helper
    items = await _format_conversations(db, conversations)

    # Fetch available tags from database
    tag_query = select(Tag.name).where(Tag.is_active == True).order_by(Tag.label)
    tag_result = await db.execute(tag_query)
    available_tags = [row[0] for row in tag_result.fetchall()]

    # Build available filters metadata
    available_filters = {
        "statuses": [s.value for s in ConversationStatus],
        "channels": ["whatsapp", "instagram"],
        "tags": available_tags,
        "sort_fields": [f.value for f in ConversationSortField],
        "sort_orders": [o.value for o in SortOrder],
    }

    logger.info(
        "Filtered conversations",
        filters_applied=filters_applied,
        total_results=total,
        page=page,
        agent_id=str(current_agent.id),
    )

    return ConversationFilterResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=(total + page_size - 1) // page_size if total > 0 else 1,
        filters_applied=filters_applied,
        available_filters=available_filters,
    )


@router.get("/filter/counts")
async def get_filter_counts(
    current_agent: Agent = Depends(require_agent_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """
    Get counts for quick filter options.

    Returns counts for common filter scenarios like:
    - By status
    - Unassigned
    - My conversations
    - Needs attention
    - By channel

    These counts help display badge counts in the UI.
    """
    # Get counts by status
    status_counts = {}
    for status_enum in ConversationStatus:
        count_result = await db.execute(
            select(func.count()).select_from(Conversation).where(
                Conversation.status == status_enum
            )
        )
        status_counts[status_enum.value] = count_result.scalar() or 0

    # Unassigned count (excluding closed)
    unassigned_result = await db.execute(
        select(func.count()).select_from(Conversation).where(
            Conversation.assigned_to_id.is_(None),
            Conversation.status != ConversationStatus.CLOSED,
        )
    )
    unassigned_count = unassigned_result.scalar() or 0

    # My conversations count
    my_conversations_result = await db.execute(
        select(func.count()).select_from(Conversation).where(
            Conversation.assigned_to_id == current_agent.id,
            Conversation.status != ConversationStatus.CLOSED,
        )
    )
    my_conversations_count = my_conversations_result.scalar() or 0

    # Needs attention count
    needs_attention_result = await db.execute(
        select(func.count()).select_from(Conversation).where(
            Conversation.needs_attention == True,
            Conversation.status != ConversationStatus.CLOSED,
        )
    )
    needs_attention_count = needs_attention_result.scalar() or 0

    # AI confidence low count
    ai_low_confidence_result = await db.execute(
        select(func.count()).select_from(Conversation).where(
            Conversation.ai_confidence_low == True,
            Conversation.status != ConversationStatus.CLOSED,
        )
    )
    ai_low_confidence_count = ai_low_confidence_result.scalar() or 0

    # Channel counts
    from app.models import ConversationChannel
    channel_counts = {}
    for channel_enum in ConversationChannel:
        count_result = await db.execute(
            select(func.count()).select_from(Conversation).where(
                Conversation.channel == channel_enum,
                Conversation.status != ConversationStatus.CLOSED,
            )
        )
        channel_counts[channel_enum.value] = count_result.scalar() or 0

    # Total active conversations
    total_active_result = await db.execute(
        select(func.count()).select_from(Conversation).where(
            Conversation.status != ConversationStatus.CLOSED
        )
    )
    total_active = total_active_result.scalar() or 0

    return {
        "total_active": total_active,
        "by_status": status_counts,
        "unassigned": unassigned_count,
        "my_conversations": my_conversations_count,
        "needs_attention": needs_attention_count,
        "ai_low_confidence": ai_low_confidence_count,
        "by_channel": channel_counts,
    }


@router.get("/{conversation_id}")
async def get_conversation(
    conversation_id: str,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Get a specific conversation by ID.
    """
    try:
        conv_uuid = UUID(conversation_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid conversation ID format",
        )

    query = select(Conversation).options(
        selectinload(Conversation.customer)
    ).where(Conversation.id == conv_uuid)

    result = await db.execute(query)
    conv = result.scalar_one_or_none()

    if not conv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    # Use the same brand, customer and order-context contract as inbox rows.
    return (await _format_conversations(db, [conv]))[0]


@router.get("/{conversation_id}/messages", response_model=PaginatedResponse)
async def get_conversation_messages(
    conversation_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=200, ge=1, le=500),
    sort_order: str = Query(default="desc", pattern="^(asc|desc)$"),
    around: Optional[UUID] = Query(default=None, description="Return the page containing this message"),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Get messages for a specific conversation.

    Args:
        sort_order: "desc" returns newest first (for reverse infinite scroll),
                    "asc" returns oldest first (legacy behavior).
    """
    try:
        conv_uuid = UUID(conversation_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid conversation ID format",
        )

    # Get total count
    count_query = select(func.count()).select_from(Message).where(
        Message.conversation_id == conv_uuid
    )
    total_result = await db.execute(count_query)
    total = total_result.scalar() or 0

    # Locate an older quoted message without downloading every intervening page.
    # Include the id as a tie-breaker so same-timestamp messages stay on one page.
    if around:
        target = (await db.execute(select(Message).where(
            Message.id == around, Message.conversation_id == conv_uuid,
        ))).scalar_one_or_none()
        if target is None:
            raise HTTPException(status_code=404, detail="Original message unavailable")
        ahead = or_(Message.created_at > target.created_at,
                    and_(Message.created_at == target.created_at, Message.id > target.id))
        if sort_order == 'asc':
            ahead = or_(Message.created_at < target.created_at,
                        and_(Message.created_at == target.created_at, Message.id < target.id))
        rank = (await db.execute(select(func.count()).select_from(Message).where(
            Message.conversation_id == conv_uuid, ahead,
        ))).scalar_one()
        page = rank // page_size + 1

    # Get messages with pagination
    # Use selectinload to eagerly load reply_to_message relationship
    from sqlalchemy.orm import selectinload
    offset = (page - 1) * page_size

    # Conditional ordering: desc for reverse infinite scroll, asc for legacy
    if sort_order == "desc":
        order_clause = Message.created_at.desc()
    else:
        order_clause = Message.created_at.asc()

    query = (
        select(Message)
        .options(selectinload(Message.reply_to_message))
        .where(Message.conversation_id == conv_uuid)
        .order_by(order_clause, Message.id.desc() if sort_order == 'desc' else Message.id.asc())
        .offset(offset)
        .limit(page_size)
    )

    result = await db.execute(query)
    messages = result.scalars().all()

    # Format messages for frontend
    from app.services.message_link_tracking import tracking_for_messages
    try:
        link_states = await tracking_for_messages(db, messages)
    except Exception as exc:
        # Analytics availability must never prevent reading the conversation.
        logger.warning("message_link_indicators_unavailable", error_type=type(exc).__name__)
        link_states = {}
    items = []
    for msg in messages:
        # Map sender_type to direction
        direction = "inbound" if msg.sender_type == SenderType.CUSTOMER else "outbound"
        is_ai_generated = msg.sender_type == SenderType.AI

        # Build reply_to_message info if present
        reply_to_message_data = quoted_message(msg.reply_to_message)

        items.append({
            "id": str(msg.id),
            "conversation_id": str(msg.conversation_id),
            "direction": direction,
            "message_type": msg.message_type.value,
            "content": msg.content,
            "media_url": msg.media_url,
            "is_ai_generated": is_ai_generated,
            "created_at": msg.created_at.isoformat(),
            "whatsapp_message_id": msg.whatsapp_message_id,
            "reply_to_message_id": str(msg.reply_to_message_id) if msg.reply_to_message_id else None,
            "reply_to_message": reply_to_message_data,
            # Customer reaction on this message (for outbound messages)
            "customer_reaction_emoji": msg.customer_reaction_emoji,
            "customer_reaction_at": msg.customer_reaction_at.isoformat() if msg.customer_reaction_at else None,
            # WhatsApp delivery receipts (ticks) — None for customer/Instagram messages
            "delivered_at": msg.delivered_at.isoformat() if msg.delivered_at else None,
            "read_at": msg.read_at.isoformat() if msg.read_at else None,
            "failed_at": msg.failed_at.isoformat() if msg.failed_at else None,
            "failure_reason": msg.failure_reason,
            "delivery_status": msg.delivery_status,
            "link_tracking": link_states.get(str(msg.id)),
        })

    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=(total + page_size - 1) // page_size if total > 0 else 1,
    )


class SendMessageRequest(BaseModel):
    """Request body for sending a message."""
    content: str
    reply_to_message_id: Optional[str] = None  # UUID of message being replied to


@router.post("/{conversation_id}/messages")
async def send_message(
    conversation_id: str,
    request: SendMessageRequest,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Send a message in a conversation (from admin/human agent).
    This sends the message via WhatsApp and saves it to the database.
    """
    try:
        conv_uuid = UUID(conversation_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid conversation ID format",
        )

    # Get conversation with customer and its connected account (for outbound identity)
    query = select(Conversation).options(
        selectinload(Conversation.customer),
        selectinload(Conversation.channel_account),
    ).where(Conversation.id == conv_uuid)
    result = await db.execute(query)
    conv = result.scalar_one_or_none()

    if not conv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    # Validate and process reply_to_message_id if provided
    reply_to_message_uuid = None
    reply_to_whatsapp_id = None
    if request.reply_to_message_id:
        try:
            reply_to_message_uuid = UUID(request.reply_to_message_id)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid reply_to_message_id format",
            )

        # Verify message exists in this conversation and get its WhatsApp ID
        reply_query = select(Message).where(
            Message.id == reply_to_message_uuid,
            Message.conversation_id == conv_uuid,
        )
        reply_result = await db.execute(reply_query)
        reply_to_msg = reply_result.scalar_one_or_none()
        if not reply_to_msg:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Message to reply to not found in this conversation",
            )
        reply_to_whatsapp_id = reply_to_msg.whatsapp_message_id

    # Check if another agent has a lock on this conversation
    try:
        from app.services.conversation_lock_service import conversation_lock_service
        from app.models.conversation_lock import LockType

        can_send, block_reason = await conversation_lock_service.can_agent_send_message(
            db, conv_uuid, current_agent.id
        )
        if not can_send:
            raise HTTPException(
                status_code=409,
                detail={"message": block_reason, "error": "conversation_locked"}
            )
    except HTTPException:
        raise
    except Exception as e:
        logger.warning(
            "Lock check failed, proceeding with send",
            error=str(e),
            conversation_id=conversation_id,
        )

    logger.info(
        "Sending message from admin",
        conversation_id=conversation_id,
        customer_phone=conv.customer.phone,
        content=request.content[:50],
        reply_to=request.reply_to_message_id,
    )

    # Send the reply on the conversation's own channel (WhatsApp or Instagram),
    # from the brand's own connected account (outbound-identity lock).
    whatsapp_message_id = None
    instagram_message_id = None
    channel_type = conv.channel_account.channel_type.value if conv.channel_account else "whatsapp"
    # Reservation refreshes the identity-map conversation with populate_existing.
    # Resolve the loaded recipient/account first; relationship reads afterwards
    # would trigger implicit async SQL (MissingGreenlet).
    phone = to_wa_send_number(conv.customer.phone) if channel_type == "whatsapp" else None
    wa_client = (whatsapp_client_for(conv.channel_account) if conv.channel_account else whatsapp_client) if channel_type == "whatsapp" else None
    from app.services import customer_pilot_manual_send as manual_send
    manual_token = await manual_send.begin(db, conv_uuid, current_agent.id) if channel_type == "whatsapp" else None
    message_attempted = False
    try:
        if channel_type == "instagram":
            igsid = conv.customer.instagram_id
            if not igsid:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Customer has no Instagram id to reply to",
                )
            # Instagram's API (Instagram Login) has no native quoted reply, so an
            # IG reply is sent as a normal message (no quote — by product choice).
            ig_client = instagram_client_for(conv.channel_account)
            ig_response = await ig_client.send_text_message(to_igsid=igsid, message=request.content)
            instagram_message_id = ig_response.get("message_id") or ig_response.get("mid")
        else:
            # WhatsApp: format phone with country code and send from the brand's number.
            message_attempted = True
            wa_response = await manual_send.provider_call(wa_client, "send_text_message", reserved=bool(manual_token),
                to=phone,
                message=request.content,
                reply_to_whatsapp_id=reply_to_whatsapp_id,
            )
            whatsapp_message_id = wa_response.get("messages", [{}])[0].get("id")
            if not whatsapp_message_id:
                raise RuntimeError("Provider did not return a message identity; delivery needs review")
    except HTTPException as e:
        await manual_send.failed(db, conv_uuid, manual_token, attempted=message_attempted, error=e)
        raise
    except Exception as e:
        await manual_send.failed(db, conv_uuid, manual_token, attempted=message_attempted, error=e)
        logger.error(
            "Failed to send message",
            error=str(e),
            channel=channel_type,
            conversation_id=conversation_id,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to send message: {str(e)}",
        )

    # Re-load conversation with FOR UPDATE row lock to prevent race condition
    # with concurrent webhook updates. This ensures atomicity: if a customer
    # message arrives at the same time as an agent reply, the second transaction
    # waits for the first to commit before reading the row.
    lock_result = await db.execute(
        select(Conversation)
        .where(Conversation.id == conv_uuid)
        .with_for_update()
    )
    conv_locked = lock_result.scalar_one_or_none()
    if not conv_locked:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation was deleted during processing",
        )

    # Update conversation tracking - agent is now handling
    now = datetime.now(timezone.utc)
    conv_locked.last_agent_reply_at = now
    if conv_locked.first_agent_response_at is None:
        conv_locked.first_agent_response_at = now  # first human reply -> response-time KPI
    conv_locked.status = ConversationStatus.ACTIVE  # Agent is actively handling
    conv_locked.needs_attention = False  # Agent has responded

    # Save message to database (attributed to the sending agent)
    message = await whatsapp_service.save_message(
        db=db,
        conversation_id=conv_uuid,
        content=request.content,
        sender_type=SenderType.AGENT,
        message_type=MessageType.TEXT,
        whatsapp_message_id=whatsapp_message_id,
        instagram_message_id=instagram_message_id,
        reply_to_message_id=reply_to_message_uuid,
        agent_id=current_agent.id,
        commit=False,
    )
    await manual_send.finish(db, conv_uuid, manual_token, "sent", message_id=message.id)

    # Commit both the locked conversation updates and the saved message
    await db.commit()

    # Acquire a RESPONDING lock so other agents/AI know this agent just responded
    try:
        await conversation_lock_service.acquire_lock(
            db, conv_uuid, current_agent.id, LockType.RESPONDING, force=True
        )
    except Exception:
        pass  # Lock acquisition failure should never block a successful send

    # Broadcast message via WebSocket: full to subscribers, lightweight to all
    try:
        ws_event = NewMessageEvent.create(
            message_id=str(message.id),
            conversation_id=str(conv_uuid),
            customer_id=str(conv.customer_id),
            content=message.content,
            message_type=message.message_type.value,
            direction="outbound",
            sender_name=current_agent.name,
            created_at=message.created_at.isoformat() if message.created_at else None,
            is_ai_generated=False,
            delivery_status=message.delivery_status,
            reply_to_message_id=str(reply_to_message_uuid) if reply_to_message_uuid else None,
            reply_to_message=quoted_message(reply_to_msg) if reply_to_message_uuid else None,
        )
        ws_list_event = ConversationListUpdateEvent.create(
            conversation_id=str(conv.id),
            last_message_preview=request.content[:80] if request.content else "",
            last_message_at=message.created_at.isoformat() if message.created_at else datetime.now(timezone.utc).isoformat(),
            direction="outbound",
            sender_name=current_agent.name,
            is_ai_generated=False,
        )
        await connection_manager.broadcast_new_message(
            conversation_id=conv.id,
            full_event=ws_event,
            list_event=ws_list_event,
            assigned_agent_id=conv.assigned_to_id,
        )
        logger.debug(
            "WebSocket dual broadcast sent for agent message",
            conversation_id=conversation_id,
            message_id=str(message.id),
        )
    except Exception as e:
        # Don't fail the request if WebSocket broadcast fails
        logger.warning(
            "Failed to broadcast WebSocket message",
            error=str(e),
            conversation_id=conversation_id,
        )

    return {
        "id": str(message.id),
        "conversation_id": str(message.conversation_id),
        "direction": "outbound",
        "message_type": message.message_type.value,
        "content": message.content,
        "is_ai_generated": False,
        "created_at": message.created_at.isoformat(),
        "delivered_at": message.delivered_at.isoformat() if message.delivered_at else None,
        "read_at": message.read_at.isoformat() if message.read_at else None,
        "failed_at": message.failed_at.isoformat() if message.failed_at else None,
        "failure_reason": message.failure_reason,
        "delivery_status": message.delivery_status,
    }


@router.post("/{conversation_id}/send-catalogue")
async def send_catalogue(
    conversation_id: str,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Send the MetalExpress product catalogue as an Instagram carousel (generic
    template) to the conversation's customer, from the brand's connected account.

    Manual / agent-triggered. Instagram + MetalExpress only. The carousel cards
    deep-link to the storefront with the design pre-selected. A short summary line
    is logged to the thread so agents see what was sent.
    """
    try:
        conv_uuid = UUID(conversation_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid conversation ID format",
        )

    # Load conversation with customer + connected account + that account's brand.
    query = select(Conversation).options(
        selectinload(Conversation.customer),
        selectinload(Conversation.channel_account).selectinload(Channel.brand),
    ).where(Conversation.id == conv_uuid)
    result = await db.execute(query)
    conv = result.scalar_one_or_none()

    if not conv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    # Guard: the catalogue is Instagram + MetalExpress only.
    channel = conv.channel_account
    channel_type = channel.channel_type.value if channel else None
    brand = channel.brand if channel else None
    if channel_type != "instagram":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The catalogue can only be sent to Instagram conversations",
        )
    if not brand or brand.slug != "metalexpress":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The catalogue is only available for MetalExpress",
        )

    igsid = conv.customer.instagram_id
    if not igsid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Customer has no Instagram id to send to",
        )

    # Respect another agent's lock, exactly like a normal reply.
    try:
        from app.services.conversation_lock_service import conversation_lock_service
        from app.models.conversation_lock import LockType

        can_send, block_reason = await conversation_lock_service.can_agent_send_message(
            db, conv_uuid, current_agent.id
        )
        if not can_send:
            raise HTTPException(
                status_code=409,
                detail={"message": block_reason, "error": "conversation_locked"},
            )
    except HTTPException:
        raise
    except Exception as e:
        logger.warning(
            "Lock check failed, proceeding with catalogue send",
            error=str(e),
            conversation_id=conversation_id,
        )

    logger.info(
        "Sending catalogue from admin",
        conversation_id=conversation_id,
        brand=brand.slug,
    )

    # Build + send the carousel. No link fallback — a failure surfaces to the agent.
    elements = build_metalexpress_elements()
    try:
        ig_client = instagram_client_for(channel)
        ig_response = await ig_client.send_generic_template(
            to_igsid=igsid, elements=elements, image_aspect_ratio=CATALOGUE_IMAGE_ASPECT_RATIO
        )
        instagram_message_id = ig_response.get("message_id") or ig_response.get("mid")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(
            "Failed to send catalogue",
            error=str(e),
            conversation_id=conversation_id,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to send catalogue: {str(e)}",
        )

    summary = catalogue_summary_text()

    # Re-load with FOR UPDATE to avoid races with concurrent webhook updates.
    lock_result = await db.execute(
        select(Conversation).where(Conversation.id == conv_uuid).with_for_update()
    )
    conv_locked = lock_result.scalar_one_or_none()
    if not conv_locked:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation was deleted during processing",
        )
    now = datetime.now(timezone.utc)
    conv_locked.last_agent_reply_at = now
    if conv_locked.first_agent_response_at is None:
        conv_locked.first_agent_response_at = now
    conv_locked.status = ConversationStatus.ACTIVE
    conv_locked.needs_attention = False

    # Log a TEXT summary so the thread reflects what was sent (only after success).
    message = await whatsapp_service.save_message(
        db=db,
        conversation_id=conv_uuid,
        content=summary,
        sender_type=SenderType.AGENT,
        message_type=MessageType.TEXT,
        instagram_message_id=instagram_message_id,
        agent_id=current_agent.id,
    )

    await db.commit()

    try:
        await conversation_lock_service.acquire_lock(
            db, conv_uuid, current_agent.id, LockType.RESPONDING, force=True
        )
    except Exception:
        pass  # Lock acquisition failure should never block a successful send

    # Broadcast to the dashboard: full to subscribers, lightweight to all.
    try:
        ws_event = NewMessageEvent.create(
            message_id=str(message.id),
            conversation_id=str(conv_uuid),
            customer_id=str(conv.customer_id),
            content=message.content,
            message_type=message.message_type.value,
            direction="outbound",
            sender_name=current_agent.name,
            created_at=message.created_at.isoformat() if message.created_at else None,
            is_ai_generated=False,
            delivery_status=message.delivery_status,
        )
        ws_list_event = ConversationListUpdateEvent.create(
            conversation_id=str(conv.id),
            last_message_preview=summary[:80],
            last_message_at=message.created_at.isoformat() if message.created_at else datetime.now(timezone.utc).isoformat(),
            direction="outbound",
            sender_name=current_agent.name,
            is_ai_generated=False,
        )
        await connection_manager.broadcast_new_message(
            conversation_id=conv.id,
            full_event=ws_event,
            list_event=ws_list_event,
            assigned_agent_id=conv.assigned_to_id,
        )
    except Exception as e:
        logger.warning(
            "Failed to broadcast WebSocket catalogue message",
            error=str(e),
            conversation_id=conversation_id,
        )

    return {
        "id": str(message.id),
        "conversation_id": str(message.conversation_id),
        "direction": "outbound",
        "message_type": message.message_type.value,
        "content": message.content,
        "is_ai_generated": False,
        "created_at": message.created_at.isoformat(),
        "delivered_at": message.delivered_at.isoformat() if message.delivered_at else None,
        "read_at": message.read_at.isoformat() if message.read_at else None,
        "failed_at": message.failed_at.isoformat() if message.failed_at else None,
        "failure_reason": message.failure_reason,
        "delivery_status": message.delivery_status,
    }


# Supported file types and their mappings
SUPPORTED_MEDIA_TYPES = {
    # Images
    "image/jpeg": "image",
    "image/png": "image",
    "image/webp": "image",
    # Documents
    "application/pdf": "document",
    "application/msword": "document",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "document",
    "application/vnd.ms-excel": "document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "document",
    "text/plain": "document",
    # Audio
    "audio/mpeg": "audio",
    "audio/ogg": "audio",
    "audio/opus": "audio",
    "audio/aac": "audio",
    # Video
    "video/mp4": "video",
    "video/3gpp": "video",
}

MAX_FILE_SIZE = 16 * 1024 * 1024  # 16MB limit for WhatsApp


@router.post("/{conversation_id}/upload")
async def upload_and_send_file(
    conversation_id: str,
    request: Request,
    file: UploadFile = File(...),
    caption: Optional[str] = Form(None),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Upload a file and send it via WhatsApp.

    Supports images, documents, audio, and video files.
    Max file size: 16MB (WhatsApp limit)
    """
    # Comprehensive logging for debugging
    logger.info(
        "Upload request received",
        conversation_id=conversation_id,
        content_type=request.headers.get("content-type"),
        content_length=request.headers.get("content-length"),
        file_filename=file.filename if file else "NO FILE",
        file_content_type=file.content_type if file else "NO FILE",
        file_size=file.size if file and hasattr(file, 'size') else "UNKNOWN",
    )

    try:
        conv_uuid = UUID(conversation_id)
    except ValueError:
        logger.error("Invalid conversation ID format", conversation_id=conversation_id)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid conversation ID format",
        )

    # Get conversation with customer and its connected account (for outbound identity)
    query = select(Conversation).options(
        selectinload(Conversation.customer),
        selectinload(Conversation.channel_account),
    ).where(Conversation.id == conv_uuid)
    result = await db.execute(query)
    conv = result.scalar_one_or_none()

    if not conv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    # Outbound-identity lock: upload AND send must use the SAME number the customer
    # messaged (media is uploaded to a specific number's media store).
    # The client is resolved below, before reserving the manual send.

    # Validate file type
    content_type = file.content_type or "application/octet-stream"
    if content_type not in SUPPORTED_MEDIA_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type: {content_type}. Supported types: images, PDFs, documents, audio, video",
        )

    media_type = SUPPORTED_MEDIA_TYPES[content_type]

    # Read file content
    file_content = await file.read()

    # Check file size
    if len(file_content) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File too large. Maximum size is {MAX_FILE_SIZE // (1024*1024)}MB",
        )

    filename = file.filename or "file"

    logger.info(
        "Uploading file for conversation",
        conversation_id=conversation_id,
        filename=filename,
        content_type=content_type,
        media_type=media_type,
        size=len(file_content),
        file_content_preview=file_content[:20] if file_content else "EMPTY",
    )

    # Verify file content is not empty
    if not file_content or len(file_content) == 0:
        logger.error("File content is empty!")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File content is empty",
        )

    db_message_type = {
        "image": MessageType.IMAGE,
        "document": MessageType.DOCUMENT,
        "audio": MessageType.AUDIO,
        "video": MessageType.VIDEO,
    }.get(media_type, MessageType.DOCUMENT)

    # Save the file locally FIRST so it has a stable URL — used for dashboard display
    # and (for Instagram) as the publicly-fetchable URL Meta pulls the media from.
    file_ext = os.path.splitext(filename)[1] or ".bin"
    unique_filename = f"{uuid4().hex}{file_ext}"
    with open(UPLOADS_DIR / unique_filename, "wb") as f:
        f.write(file_content)
    local_media_url = f"local:{unique_filename}"
    public_url = f"{settings.public_base_url.rstrip('/')}/uploads/{unique_filename}"

    whatsapp_message_id = None
    instagram_message_id = None
    channel_type = conv.channel_account.channel_type.value if conv.channel_account else "whatsapp"
    # Reservation refreshes the identity-map conversation with populate_existing.
    # Resolve the loaded recipient/account first; relationship reads afterwards
    # would trigger implicit async SQL (MissingGreenlet).
    phone = to_wa_send_number(conv.customer.phone) if channel_type == "whatsapp" else None
    wa_client = (whatsapp_client_for(conv.channel_account) if conv.channel_account else whatsapp_client) if channel_type == "whatsapp" else None
    from app.services import customer_pilot_manual_send as manual_send
    manual_token = await manual_send.begin(db, conv_uuid, current_agent.id) if channel_type == "whatsapp" else None
    message_attempted = False

    # Send the media on the conversation's own channel.
    try:
        if channel_type == "instagram":
            igsid = conv.customer.instagram_id
            if not igsid:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Customer has no Instagram id to send media to",
                )
            ig_client = instagram_client_for(conv.channel_account)
            ig_resp = await ig_client.send_media(
                to_igsid=igsid, media_type=media_type, media_url=public_url, caption=caption
            )
            instagram_message_id = ig_resp.get("message_id") or ig_resp.get("mid")
            logger.info("Media sent via Instagram", media_type=media_type)
        else:
            media_id = await wa_client.upload_media(
                file_content=file_content, mime_type=content_type, filename=filename
            )
            if not media_id:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Failed to upload file to WhatsApp",
                )
            message_attempted = True
            wa_response = await manual_send.provider_call(wa_client, "send_media_by_id", reserved=bool(manual_token),
                to=phone,
                media_id=media_id,
                media_type=media_type,
                caption=caption,
                filename=filename if media_type == "document" else None,
            )
            whatsapp_message_id = wa_response.get("messages", [{}])[0].get("id")
            if not whatsapp_message_id:
                raise RuntimeError("Provider did not return a message identity; delivery needs review")
            logger.info("Media sent via WhatsApp", media_type=media_type)
    except HTTPException as e:
        await manual_send.failed(db, conv_uuid, manual_token, attempted=message_attempted, error=e)
        raise
    except (WhatsAppAPIError, InstagramAPIError) as e:
        await manual_send.failed(db, conv_uuid, manual_token, attempted=message_attempted, error=e)
        logger.error("Media send failed", error=str(e), channel=channel_type, conversation_id=conversation_id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Media send failed: {str(e)}"
        )
    except Exception as e:
        await manual_send.failed(db, conv_uuid, manual_token, attempted=message_attempted, error=e)
        logger.error("Failed to upload/send media", error=str(e), channel=channel_type, conversation_id=conversation_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Failed to send file: {str(e)}"
        )

    # Save message to the thread with the local media url (attributed to the agent).
    content = caption or f"[{media_type.upper()}] {filename}"
    message = await whatsapp_service.save_message(
        db=db,
        conversation_id=conv_uuid,
        content=content,
        sender_type=SenderType.AGENT,
        message_type=db_message_type,
        whatsapp_message_id=whatsapp_message_id,
        instagram_message_id=instagram_message_id,
        media_url=local_media_url,
        agent_id=current_agent.id,
        commit=False,
    )
    await manual_send.finish(db, conv_uuid, manual_token, "sent", message_id=message.id)
    conv_locked = await db.scalar(select(Conversation).where(Conversation.id == conv_uuid)
        .with_for_update().execution_options(populate_existing=True))
    now = datetime.now(timezone.utc)
    conv_locked.last_agent_reply_at = now
    if conv_locked.first_agent_response_at is None:
        conv_locked.first_agent_response_at = now
    conv_locked.status = ConversationStatus.ACTIVE
    conv_locked.needs_attention = False
    await db.commit()

    return {
        "id": str(message.id),
        "conversation_id": str(message.conversation_id),
        "direction": "outbound",
        "message_type": message.message_type.value,
        "content": message.content,
        "media_url": local_media_url,
        "media_type": media_type,
        "filename": filename,
        "is_ai_generated": False,
        "created_at": message.created_at.isoformat(),
        "delivered_at": message.delivered_at.isoformat() if message.delivered_at else None,
        "read_at": message.read_at.isoformat() if message.read_at else None,
        "failed_at": message.failed_at.isoformat() if message.failed_at else None,
        "failure_reason": message.failure_reason,
        "delivery_status": message.delivery_status,
    }


class UpdateConversationRequest(BaseModel):
    """Request body for updating conversation."""
    status: Optional[str] = None
    ai_enabled: Optional[bool] = None
    needs_attention: Optional[bool] = None


@router.patch("/{conversation_id}")
async def update_conversation(
    conversation_id: str,
    request: UpdateConversationRequest,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Update conversation status or AI settings.
    """
    try:
        conv_uuid = UUID(conversation_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid conversation ID format",
        )

    query = select(Conversation).options(
        selectinload(Conversation.customer)
    ).where(Conversation.id == conv_uuid).with_for_update().execution_options(populate_existing=True)
    result = await db.execute(query)
    conv = result.scalar_one_or_none()

    if not conv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    logger.info(
        "Updating conversation",
        conversation_id=conversation_id,
        updates=request.model_dump(exclude_none=True),
    )

    if request.status in {"active", "waiting", "resolved"}:
        from app.services.qualification_live import human_takeover
        await human_takeover(db, conv_uuid, agent_id=current_agent.id,
                             reason="agent_resolved" if request.status == "resolved" else "agent_activity")

    # Track if conversation is being closed
    is_closing = False
    old_status = conv.status

    # Update status
    if request.status:
        status_map = {
            "active": ConversationStatus.ACTIVE,
            "waiting": ConversationStatus.ESCALATED,
            "resolved": ConversationStatus.CLOSED,
        }
        if request.status in status_map:
            new_status = status_map[request.status]
            # Check if we're closing the conversation
            if new_status == ConversationStatus.CLOSED and old_status != ConversationStatus.CLOSED:
                is_closing = True
            conv.status = new_status
            if new_status == ConversationStatus.CLOSED:
                conv.needs_attention = False

    # Update AI handling
    if request.ai_enabled is not None:
        from app.services import customer_pilot as pilot, customer_pilot_handback as handback
        from app.models.customer_pilot import PilotSession
        cfg = await pilot.config(db)
        session = await db.scalar(select(PilotSession).where(
            PilotSession.conversation_id == conv.id).with_for_update())
        governed = bool(session and handback.enabled(cfg)
            and str(conv.channel_id) == cfg.get('channel_id')
            and str(conv.brand_id) == cfg.get('brand_id')
            and conv.channel == ConversationChannel.WHATSAPP)
        if governed:
            if request.ai_enabled:
                if session.status == 'stopped' or conv.status == ConversationStatus.CLOSED:
                    raise HTTPException(409, 'Reopen the conversation first. Customer opt-out cannot be overridden here.')
                if (session.owner == 'legacy' or pilot.runtime_blocked(cfg)
                    or not await pilot.scoped(db, cfg, conv)):
                    raise HTTPException(409, 'Mira is unavailable. Review the current handling state before resuming.')
                if not await handback.resume(db, conv, session, cfg,
                    actor_id=current_agent.id, reason='staff_enabled', recover_pending=True):
                    raise HTTPException(409, 'Review the pending or uncertain send before continuing automatically.')
            else:
                from app.services.qualification_live import human_takeover
                await human_takeover(db, conv_uuid, agent_id=current_agent.id, reason='automation_disabled')
                conv.ai_handled = False
        else:
            conv.ai_handled = request.ai_enabled
            if request.ai_enabled:
                conv.needs_attention = False

    # Update needs_attention flag
    if request.needs_attention is not None:
        conv.needs_attention = request.needs_attention

    await db.commit()
    await db.refresh(conv)

    # Broadcast WebSocket update to all connected clients
    try:
        ws_event = ConversationUpdateEvent.create(
            conversation_id=str(conv.id),
            status=conv.status.value if request.status else None,
            ai_enabled=conv.ai_handled if request.ai_enabled is not None else None,
            update_type="ai_toggled" if request.ai_enabled is not None else "status_updated",
        )
        await connection_manager.broadcast_to_all(ws_event)
        logger.info(
            "Broadcasted conversation update via WebSocket",
            conversation_id=str(conv.id),
            ai_enabled=conv.ai_handled,
        )
    except Exception as e:
        # Don't fail the request if WebSocket broadcast fails
        logger.warning(
            "Failed to broadcast conversation update via WebSocket",
            error=str(e),
        )

    # Auto-summarize when conversation is closed
    if is_closing:
        logger.info(
            "Conversation closed, generating summary",
            conversation_id=conversation_id,
        )
        try:
            await memory_service.summarize_conversation(db, conv.id)
        except Exception as e:
            logger.error("Failed to summarize conversation", error=str(e))

    # Get message count
    msg_count_query = select(func.count()).select_from(Message).where(
        Message.conversation_id == conv.id
    )
    msg_count_result = await db.execute(msg_count_query)
    message_count = msg_count_result.scalar() or 0

    # Get last message
    last_msg_query = select(Message).where(
        Message.conversation_id == conv.id
    ).order_by(Message.created_at.desc()).limit(1)
    last_msg_result = await db.execute(last_msg_query)
    last_message = last_msg_result.scalar_one_or_none()

    status_map_reverse = {
        "active": "active",
        "closed": "resolved",
        "escalated": "waiting",
    }

    return {
        "id": str(conv.id),
        "customer_id": str(conv.customer_id),
        "customer": {
            "id": str(conv.customer.id),
            "name": (conv.customer.name or (f"@{conv.customer.instagram_username}" if conv.customer.instagram_username else None) or (format_phone_display(conv.customer.phone) or "Instagram user")),
            "phone": format_phone_display(conv.customer.phone),
            "instagram_username": conv.customer.instagram_username,
            "profile_picture_url": conv.customer.profile_picture_url,
            "lead_status": conv.customer.lead_status.value if conv.customer.lead_status else "new_lead",
            "lead_score": conv.customer.lead_score or 0,
        },
        "status": status_map_reverse.get(conv.status.value, conv.status.value),
        "channel": conv.channel.value,
        "ai_enabled": conv.ai_handled,
        "tags": conv.tags or [],
        "message_count": message_count,
        "last_message": last_message.content if last_message else None,
        "last_message_at": last_message.created_at.isoformat() if last_message else None,
        "created_at": conv.started_at.isoformat(),
        "updated_at": conv.started_at.isoformat(),
    }


# ===========================================
# Secure Media Access Endpoints
# ===========================================


@router.get("/{conversation_id}/media-urls")
async def get_conversation_media_urls(
    conversation_id: str,
    expires_in: int = Query(default=3600, ge=60, le=86400, description="Token lifetime in seconds"),
    current_agent: Agent = Depends(require_agent_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """
    Get signed URLs for all media in a conversation.

    This batch operation generates time-limited, signed URLs for all media
    messages in a conversation. URLs include authentication tokens and
    expire after the specified time.

    Security: Tokens are tied to the requesting agent and cannot be shared.
    """
    try:
        conv_uuid = UUID(conversation_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid conversation ID format",
        )

    # Verify conversation exists
    conv_result = await db.execute(
        select(Conversation).where(Conversation.id == conv_uuid)
    )
    conversation = conv_result.scalar_one_or_none()

    if not conversation:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    # Generate signed URLs
    media_service = get_media_security_service()
    urls = await media_service.generate_conversation_media_urls(
        db=db,
        conversation_id=conv_uuid,
        agent_id=current_agent.id,
        expires_in_seconds=expires_in,
    )

    return {
        "conversation_id": str(conversation_id),
        "urls": urls,
        "expires_in_seconds": expires_in,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/media/{message_id}")
async def get_media(
    message_id: str,
    request: Request,
    token: Optional[str] = Query(default=None, description="Signed access token"),
    variant: str = Query(default='original', pattern='^(original|preview)$'),
    current_agent: Agent = Depends(require_agent_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """
    Fetch media content with secure token validation.

    This endpoint requires a signed token for access. Tokens are generated
    via the /{conversation_id}/media-urls endpoint and include:
    - Time-limited expiration
    - Agent-specific authorization
    - Cryptographic signature

    For backwards compatibility, if no token is provided, basic agent
    authentication is still required (but this is deprecated and will
    be removed in a future version).
    """
    from fastapi.responses import Response
    import mimetypes

    try:
        msg_uuid = UUID(message_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid message ID format",
        )

    media_service = get_media_security_service()

    # If token provided, validate it
    if token:
        try:
            grant = await media_service.validate_access(
                db=db,
                token=token,
                requesting_agent_id=current_agent.id,
            )
            if grant.message_id != msg_uuid:
                raise MediaAccessDeniedError('Token does not match requested message')

            # Token validated, grant.media_url contains the media reference
            media_url = grant.media_url

            logger.info(
                "Secure media access granted",
                message_id=str(msg_uuid),
                agent_id=str(current_agent.id),
            )

        except MediaTokenExpiredError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Media access token has expired. Please refresh the conversation.",
            )
        except MediaTokenInvalidError as e:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Invalid media access token: {str(e)}",
            )
        except MediaAccessDeniedError as e:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied: {str(e)}",
            )
        except MediaNotFoundError as e:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=str(e),
            )
    else:
        # Backwards compatibility: allow access with just agent auth
        # This path is DEPRECATED and should be removed in production
        logger.warning(
            "Media accessed without token (deprecated)",
            message_id=str(msg_uuid),
            agent_id=str(current_agent.id),
        )

        # Get message directly
        query = select(Message).where(Message.id == msg_uuid)
        result = await db.execute(query)
        msg = result.scalar_one_or_none()

        if not msg:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Message not found",
            )

        if not msg.media_url:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Message has no media",
            )

        media_url = msg.media_url

    # Authorization always precedes cache access and conditional 304 responses.
    msg = (await db.execute(select(Message).where(Message.id == msg_uuid))).scalar_one_or_none()
    if msg is None:
        raise HTTPException(status_code=404, detail='Message not found')
    if msg.message_type == MessageType.IMAGE:
        from fastapi.responses import FileResponse
        from app.services.message_media import image_resource
        async def download_image(ref):
            conv = (await db.execute(select(Conversation).options(
                selectinload(Conversation.channel_account)
            ).where(Conversation.id == msg.conversation_id))).scalar_one()
            client = whatsapp_client_for(conv.channel_account) if conv.channel_account else whatsapp_client
            return await client.download_media(ref)
        try:
            resource, content_type, etag = await image_resource(
                msg_uuid, media_url, UPLOADS_DIR, variant, download_image,
            )
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail='Image unavailable')
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        headers = {'Cache-Control': 'private, max-age=300', 'ETag': etag,
                   'X-Content-Type-Options': 'nosniff', 'Vary': 'Cookie, Authorization'}
        matches = [value.strip().removeprefix('W/') for value in request.headers.get('if-none-match', '').split(',')]
        if '*' in matches or etag.removeprefix('W/') in matches:
            return Response(status_code=304, headers=headers)
        if isinstance(resource, bytes):
            return Response(resource, media_type=content_type or 'image/jpeg', headers=headers)
        return FileResponse(resource, media_type=content_type, headers=headers)
    if variant == 'preview':
        raise HTTPException(status_code=400, detail='Preview is available for images only')

    if msg.message_type == MessageType.DOCUMENT:
        if media_url.startswith('pickup-label:'):
            from app.services.shiprocket_pickup_notifications import message_label_bytes
            content = await message_label_bytes(db, msg)
            return Response(content, media_type='application/pdf', headers={
                'Content-Disposition': 'inline; filename="CarbonCraft-collection-label.pdf"',
                'Cache-Control': 'private, no-store', 'Vary': 'Cookie, Authorization',
                'X-Content-Type-Options': 'nosniff',
            })
        from app.services import customer_pilot_catalogue_document as catalogue_document
        if media_url == catalogue_document.metadata()['url']:
            # The approved catalogue already lives on this server. Read its
            # verified bytes instead of sending a WhatsApp credential to our
            # public URL and returning a PDF as an unnamed octet-stream.
            import asyncio
            from urllib.parse import quote
            try:
                filename, content = await asyncio.to_thread(
                    catalogue_document.read_document, UPLOADS_DIR, media_url)
            except (OSError, ValueError):
                raise HTTPException(status_code=404, detail='Catalogue unavailable')
            return Response(content, media_type='application/pdf', headers={
                'Content-Disposition': "inline; filename*=UTF-8''" + quote(filename, safe=''),
                'Cache-Control': 'private, max-age=300',
                'Vary': 'Cookie, Authorization',
                'X-Content-Type-Options': 'nosniff',
            })

    # Now serve the media based on media_url
    if media_url.startswith("local:"):
        local_filename = media_url[6:]  # Remove "local:" prefix
        local_file_path = UPLOADS_DIR / local_filename

        if not local_file_path.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Local file not found",
            )

        with open(local_file_path, "rb") as f:
            media_bytes = f.read()

        # Determine content type from file extension
        content_type, _ = mimetypes.guess_type(local_filename)
        if not content_type:
            # Get message type for fallback
            query = select(Message).where(Message.id == msg_uuid)
            result = await db.execute(query)
            msg = result.scalar_one_or_none()

            content_type_map = {
                "image": "image/jpeg",
                "audio": "audio/ogg",
                "video": "video/mp4",
                "document": "application/octet-stream",
            }
            content_type = content_type_map.get(
                msg.message_type.value if msg else "document",
                "application/octet-stream"
            )

        return Response(
            content=media_bytes,
            media_type=content_type,
            headers={
                # Shorter cache for secure URLs
                "Cache-Control": "private, max-age=300",
                # Security headers
                "X-Content-Type-Options": "nosniff",
            }
        )

    # Download media from WhatsApp (for non-local URLs)
    media_bytes = await whatsapp_client.download_media(media_url)

    if not media_bytes:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to download media from WhatsApp",
        )

    # Determine content type based on message type
    query = select(Message).where(Message.id == msg_uuid)
    result = await db.execute(query)
    msg = result.scalar_one_or_none()

    content_type_map = {
        "image": "image/jpeg",
        "audio": "audio/ogg",
        "video": "video/mp4",
        "document": "application/octet-stream",
    }
    content_type = content_type_map.get(
        msg.message_type.value if msg else "document",
        "application/octet-stream"
    )

    return Response(
        content=media_bytes,
        media_type=content_type,
        headers={
            "Cache-Control": "private, max-age=300",
            "X-Content-Type-Options": "nosniff",
        }
    )


# ===========================================
# Conversation Assignment Endpoints
# ===========================================


class AssignConversationRequest(BaseModel):
    """Request body for assigning a conversation."""
    agent_id: str


@router.post("/{conversation_id}/assign")
async def assign_conversation(
    conversation_id: str,
    request: AssignConversationRequest,
    current_agent: Agent = Depends(require_agent_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """
    Assign a conversation to an agent.
    """
    try:
        conv_uuid = UUID(conversation_id)
        agent_uuid = UUID(request.agent_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid ID format",
        )

    # Acquire row lock to prevent race condition: two agents clicking
    # "Assign to Me" simultaneously. FOR UPDATE ensures the second
    # transaction blocks until the first commits, then reads the updated row.
    query = select(Conversation).options(
        selectinload(Conversation.customer)
    ).where(Conversation.id == conv_uuid).with_for_update()
    result = await db.execute(query)
    conv = result.scalar_one_or_none()

    if not conv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    # Check if already assigned to another agent
    if conv.assigned_to_id is not None and conv.assigned_to_id != agent_uuid:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Conversation already assigned to another agent",
        )

    # Verify agent exists and is active
    agent_query = select(Agent).where(Agent.id == agent_uuid)
    agent_result = await db.execute(agent_query)
    target_agent = agent_result.scalar_one_or_none()

    if not target_agent:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent not found",
        )

    if not target_agent.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot assign to inactive agent",
        )

    from app.services.qualification_live import human_takeover
    await human_takeover(db, conv_uuid, agent_id=current_agent.id, reason="agent_assigned")

    # Update conversation assignment
    conv.assigned_to_id = agent_uuid
    conv.assigned_at = datetime.now(timezone.utc)
    conv.ai_handled = False
    conv.needs_attention = False

    # Track agent in handled_by if not already there
    if conv.handled_by is None:
        conv.handled_by = []
    if str(agent_uuid) not in conv.handled_by:
        conv.handled_by = conv.handled_by + [str(agent_uuid)]

    await db.commit()
    await db.refresh(conv)

    logger.info(
        "Conversation assigned",
        conversation_id=conversation_id,
        agent_id=str(agent_uuid),
        assigned_by=str(current_agent.id),
    )

    # Broadcast assignment via WebSocket so all agents see the update in real-time
    try:
        ws_event = ConversationUpdateEvent.create(
            conversation_id=str(conv.id),
            assigned_to_id=str(agent_uuid),
            assigned_to_name=target_agent.name,
            update_type="assigned",
        )
        await connection_manager.broadcast_to_all(ws_event)
    except Exception as e:
        logger.warning("Failed to broadcast assignment", error=str(e))

    return {
        "message": "Conversation assigned successfully",
        "conversation_id": str(conv.id),
        "assigned_to": str(target_agent.id),
        "assigned_to_name": target_agent.name,
        "assigned_at": conv.assigned_at.isoformat(),
    }


@router.post("/{conversation_id}/unassign")
async def unassign_conversation(
    conversation_id: str,
    current_agent: Agent = Depends(require_agent_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """
    Unassign a conversation (return to unassigned pool).
    """
    try:
        conv_uuid = UUID(conversation_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid conversation ID format",
        )

    # Acquire row lock to prevent race condition with concurrent
    # assign/unassign/transfer operations on the same conversation.
    query = select(Conversation).where(
        Conversation.id == conv_uuid
    ).with_for_update()
    result = await db.execute(query)
    conv = result.scalar_one_or_none()

    if not conv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    # Check if conversation is actually assigned
    if conv.assigned_to_id is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Conversation is not currently assigned",
        )

    from app.services.qualification_live import human_takeover
    await human_takeover(db, conv_uuid, agent_id=current_agent.id, reason="agent_unassigned")

    conv.assigned_to_id = None
    conv.assigned_at = None
    # Mira's explicit control policy is authoritative in its scoped channel.
    # Releasing an assignment cannot clear a hold or pretend a blocked send is safe.
    from app.services import customer_pilot as pilot, customer_pilot_handback as handback
    from app.models.customer_pilot import PilotSession
    cfg = await pilot.config(db)
    session = await db.scalar(select(PilotSession).where(PilotSession.conversation_id == conv.id))
    if (session and handback.enabled(cfg) and str(conv.channel_id) == cfg.get('channel_id')
        and str(conv.brand_id) == cfg.get('brand_id')):
        conv.ai_handled = bool(session.owner in {'pilot', 'legacy'} and session.status in {'active', 'fallback'})
    else:
        from app.services.settings_service import settings_service
        conv.ai_handled = await settings_service.is_ai_enabled(db)
    if not conv.ai_handled:
        conv.needs_attention = True

    # Set status to ACTIVE so it appears in the unassigned pool
    # (The unassigned filter only shows ACTIVE, WAITING, AI_HANDLING, UNREAD)
    if conv.status == ConversationStatus.CLOSED:
        conv.status = ConversationStatus.ACTIVE

    await db.commit()

    logger.info(
        "Conversation unassigned",
        conversation_id=conversation_id,
        unassigned_by=str(current_agent.id),
    )

    # Broadcast unassignment via WebSocket so all agents see the update in real-time
    try:
        ws_event = ConversationUpdateEvent.create(
            conversation_id=str(conv.id),
            assigned_to_id=None,
            update_type="unassigned",
        )
        await connection_manager.broadcast_to_all(ws_event)
    except Exception as e:
        logger.warning("Failed to broadcast unassignment", error=str(e))

    return {
        "message": "Conversation unassigned successfully",
        "conversation_id": str(conv.id),
    }


class TransferConversationRequest(BaseModel):
    """Request body for transferring a conversation."""
    to_agent_id: str
    note: Optional[str] = None


class UpdateTagsRequest(BaseModel):
    """Request body for updating conversation tags."""
    tags: List[str]


@router.post("/{conversation_id}/transfer")
async def transfer_conversation(
    conversation_id: str,
    request: TransferConversationRequest,
    current_agent: Agent = Depends(require_agent_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """
    Transfer a conversation from one agent to another.
    """
    try:
        conv_uuid = UUID(conversation_id)
        to_agent_uuid = UUID(request.to_agent_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid ID format",
        )

    # Acquire row lock to prevent race condition with concurrent
    # assign/unassign/transfer operations on the same conversation.
    query = select(Conversation).options(
        selectinload(Conversation.customer)
    ).where(Conversation.id == conv_uuid).with_for_update()
    result = await db.execute(query)
    conv = result.scalar_one_or_none()

    if not conv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    # Check if conversation is already assigned to the target agent
    if conv.assigned_to_id == to_agent_uuid:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Conversation is already assigned to this agent",
        )

    # Verify target agent exists and is active
    agent_query = select(Agent).where(Agent.id == to_agent_uuid)
    agent_result = await db.execute(agent_query)
    target_agent = agent_result.scalar_one_or_none()

    if not target_agent:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Target agent not found",
        )

    if not target_agent.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot transfer to inactive agent",
        )

    from app.services.qualification_live import human_takeover
    await human_takeover(db, conv_uuid, agent_id=current_agent.id, reason="agent_transferred")
    previous_agent_id = conv.assigned_to_id

    # Update assignment
    conv.assigned_to_id = to_agent_uuid
    conv.assigned_at = datetime.now(timezone.utc)
    conv.needs_attention = False

    # Track in handled_by
    if conv.handled_by is None:
        conv.handled_by = []
    if str(to_agent_uuid) not in conv.handled_by:
        conv.handled_by = conv.handled_by + [str(to_agent_uuid)]

    await db.commit()
    await db.refresh(conv)

    logger.info(
        "Conversation transferred",
        conversation_id=conversation_id,
        from_agent_id=str(previous_agent_id) if previous_agent_id else None,
        to_agent_id=str(to_agent_uuid),
        transferred_by=str(current_agent.id),
        note=request.note,
    )

    # Broadcast transfer via WebSocket so all agents see the update in real-time
    try:
        ws_event = ConversationUpdateEvent.create(
            conversation_id=str(conv.id),
            assigned_to_id=str(to_agent_uuid),
            assigned_to_name=target_agent.name,
            update_type="transferred",
        )
        await connection_manager.broadcast_to_all(ws_event)
    except Exception as e:
        logger.warning("Failed to broadcast transfer", error=str(e))

    return {
        "message": "Conversation transferred successfully",
        "conversation_id": str(conv.id),
        "previous_agent_id": str(previous_agent_id) if previous_agent_id else None,
        "assigned_to": str(target_agent.id),
        "assigned_to_name": target_agent.name,
        "assigned_at": conv.assigned_at.isoformat(),
    }


# ===========================================
# Conversation Tagging Endpoints
# ===========================================


# Fallback tag names for backwards compatibility (used if DB query fails)
FALLBACK_TAG_OPTIONS = [
    "converted",
    "lost",
    "hot_lead",
    "cold_lead",
    "follow_up",
    "objection_price",
    "objection_trust",
    "objection_nfc",
    "needs_escalation",
    "bulk_order",
    "custom_design",
    "returning_customer",
    "vip",
]


@router.get("/tags/options")
async def get_tag_options(
    current_agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """
    Get available tag options for conversations.
    Returns tags from database with full metadata (emoji, color, label).
    """
    try:
        # Query active tags from database
        query = select(Tag).where(Tag.is_active == True).order_by(Tag.label)
        result = await db.execute(query)
        tags = result.scalars().all()

        return {
            "tags": [tag.to_dict() for tag in tags],
        }
    except Exception as e:
        # Fallback to simple tag names if DB fails
        logger.warning("Failed to fetch tags from database, using fallback", error=str(e))
        return {
            "tags": [{"name": name, "label": name.replace("_", " ").title(), "emoji": None, "color": "gray"} for name in FALLBACK_TAG_OPTIONS],
        }


@router.put("/{conversation_id}/tags")
async def update_conversation_tags(
    conversation_id: str,
    request: UpdateTagsRequest,
    current_agent: Agent = Depends(require_agent_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """
    Update tags for a conversation.
    Agents can tag conversations for analysis (converted, lost, objection_price, etc.)
    """
    try:
        conv_uuid = UUID(conversation_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid conversation ID format",
        )

    # Get conversation
    query = select(Conversation).options(
        selectinload(Conversation.customer)
    ).where(Conversation.id == conv_uuid)
    result = await db.execute(query)
    conv = result.scalar_one_or_none()

    if not conv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    # Validate tags against database
    tag_query = select(Tag.name).where(Tag.is_active == True)
    tag_result = await db.execute(tag_query)
    valid_tag_names = {row[0] for row in tag_result.fetchall()}

    invalid_tags = [t for t in request.tags if t not in valid_tag_names]
    if invalid_tags:
        logger.warning(
            "Invalid tags provided",
            invalid_tags=invalid_tags,
            valid_tags=list(valid_tag_names),
        )
        # Allow custom tags but log warning

    # Update tags
    conv.tags = request.tags
    await db.commit()
    await db.refresh(conv)

    logger.info(
        "Conversation tags updated",
        conversation_id=conversation_id,
        tags=request.tags,
        updated_by=str(current_agent.id),
    )

    return {
        "message": "Tags updated successfully",
        "conversation_id": str(conv.id),
        "tags": conv.tags,
    }


@router.post("/{conversation_id}/tags/add")
async def add_conversation_tag(
    conversation_id: str,
    tag: str = Query(..., description="Tag to add"),
    current_agent: Agent = Depends(require_agent_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """
    Add a single tag to a conversation.
    """
    try:
        conv_uuid = UUID(conversation_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid conversation ID format",
        )

    # Get conversation
    query = select(Conversation).where(Conversation.id == conv_uuid)
    result = await db.execute(query)
    conv = result.scalar_one_or_none()

    if not conv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    # Initialize tags if None
    if conv.tags is None:
        conv.tags = []

    # Add tag if not already present
    if tag not in conv.tags:
        conv.tags = conv.tags + [tag]
        await db.commit()
        await db.refresh(conv)

    logger.info(
        "Tag added to conversation",
        conversation_id=conversation_id,
        tag=tag,
        updated_by=str(current_agent.id),
    )

    return {
        "message": "Tag added successfully",
        "conversation_id": str(conv.id),
        "tags": conv.tags,
    }


@router.delete("/{conversation_id}/tags/{tag}")
async def remove_conversation_tag(
    conversation_id: str,
    tag: str,
    current_agent: Agent = Depends(require_agent_or_admin),
    db: AsyncSession = Depends(get_db),
):
    """
    Remove a single tag from a conversation.
    """
    try:
        conv_uuid = UUID(conversation_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid conversation ID format",
        )

    # Get conversation
    query = select(Conversation).where(Conversation.id == conv_uuid)
    result = await db.execute(query)
    conv = result.scalar_one_or_none()

    if not conv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    # Remove tag if present
    if conv.tags and tag in conv.tags:
        conv.tags = [t for t in conv.tags if t != tag]
        await db.commit()
        await db.refresh(conv)

    logger.info(
        "Tag removed from conversation",
        conversation_id=conversation_id,
        tag=tag,
        updated_by=str(current_agent.id),
    )

    return {
        "message": "Tag removed successfully",
        "conversation_id": str(conv.id),
        "tags": conv.tags or [],
    }


# ===========================================
# Agent Dashboard Views
# ===========================================


@router.get("/agent/my-conversations")
async def get_my_conversations(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    current_agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """
    Get conversations assigned to the current agent.
    """
    # Build query for agent's conversations
    query = select(Conversation).options(
        selectinload(Conversation.customer)
    ).where(Conversation.assigned_to_id == current_agent.id)

    # Apply status filter
    if status_filter:
        try:
            status_enum = ConversationStatus(status_filter)
            query = query.where(Conversation.status == status_enum)
        except ValueError:
            pass

    # Order by most recent activity first
    query = query.order_by(
        func.coalesce(Conversation.last_customer_message_at, Conversation.started_at).desc()
    )

    # Get total count
    count_query = select(func.count()).select_from(Conversation).where(
        Conversation.assigned_to_id == current_agent.id
    )
    if status_filter:
        try:
            status_enum = ConversationStatus(status_filter)
            count_query = count_query.where(Conversation.status == status_enum)
        except ValueError:
            pass

    total_result = await db.execute(count_query)
    total = total_result.scalar() or 0

    # Apply pagination
    offset = (page - 1) * page_size
    query = query.offset(offset).limit(page_size)

    result = await db.execute(query)
    conversations = result.scalars().all()

    items = await _format_conversations(db, conversations)

    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=(total + page_size - 1) // page_size if total > 0 else 1,
    )


@router.get("/agent/unassigned")
async def get_unassigned_conversations(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """
    Get unassigned conversations (available for pickup).
    Returns all conversations where assigned_to_id is NULL, excluding only CLOSED status.
    """
    query = select(Conversation).options(
        selectinload(Conversation.customer)
    ).where(
        Conversation.assigned_to_id.is_(None),
        Conversation.status != ConversationStatus.CLOSED,
    ).order_by(
        func.coalesce(Conversation.last_customer_message_at, Conversation.started_at).desc()
    )

    # Get total count
    count_query = select(func.count()).select_from(Conversation).where(
        Conversation.assigned_to_id.is_(None),
        Conversation.status != ConversationStatus.CLOSED,
    )
    total_result = await db.execute(count_query)
    total = total_result.scalar() or 0

    # Apply pagination
    offset = (page - 1) * page_size
    query = query.offset(offset).limit(page_size)

    result = await db.execute(query)
    conversations = result.scalars().all()

    items = await _format_conversations(db, conversations)

    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=(total + page_size - 1) // page_size if total > 0 else 1,
    )


# ===========================================
# AI Suggestions Endpoint
# ===========================================


async def _batch_fetch_message_data(db: AsyncSession, conversations) -> tuple[dict, dict]:
    """
    Batch fetch message counts and last messages for a list of conversations.
    Returns (msg_counts_dict, last_messages_dict) keyed by conversation_id.

    PERFORMANCE: This replaces 2N queries with just 2 queries where N = number of conversations.
    """
    if not conversations:
        return {}, {}

    conv_ids = [conv.id for conv in conversations]

    # Batch query 1: Get message counts for all conversations in ONE query
    counts_query = (
        select(Message.conversation_id, func.count().label('count'))
        .where(Message.conversation_id.in_(conv_ids))
        .group_by(Message.conversation_id)
    )
    counts_result = await db.execute(counts_query)
    msg_counts = {row.conversation_id: row.count for row in counts_result}

    # Batch query 2: Get last message for all conversations using window function
    # This uses ROW_NUMBER() to efficiently get the most recent message per conversation
    from sqlalchemy import literal_column

    last_msg_subquery = (
        select(
            Message.id,
            Message.conversation_id,
            Message.content,
            Message.created_at,
            func.row_number().over(
                partition_by=Message.conversation_id,
                order_by=Message.created_at.desc()
            ).label('rn')
        )
        .where(Message.conversation_id.in_(conv_ids))
        .subquery()
    )

    last_msgs_query = select(
        last_msg_subquery.c.conversation_id,
        last_msg_subquery.c.content,
        last_msg_subquery.c.created_at
    ).where(last_msg_subquery.c.rn == 1)

    last_msgs_result = await db.execute(last_msgs_query)
    last_messages = {
        row.conversation_id: {"content": row.content, "created_at": row.created_at}
        for row in last_msgs_result
    }

    return msg_counts, last_messages


async def _format_conversations(db: AsyncSession, conversations) -> list:
    """
    Helper to format conversations for API response.

    OPTIMIZED: Uses batch queries to fetch message data in 2 queries total,
    instead of 2 queries per conversation (N+1 problem fixed).
    """
    if not conversations:
        return []

    # Batch fetch all message data upfront (2 queries total)
    msg_counts, last_messages = await _batch_fetch_message_data(db, conversations)

    # Customer + brand is the authoritative relationship for website and agent
    # orders alike; optional Order.conversation_id is only a navigation hint.
    from app.services.customer_order_context import batch_order_context
    order_contexts = await batch_order_context(db, [
        (conv.customer_id, conv.brand_id) for conv in conversations if conv.brand_id
    ])

    # Batch fetch brands for these conversations (one query) so every row can show
    # its brand chip without N+1 lookups or relying on caller-side eager loading.
    brand_ids = {conv.brand_id for conv in conversations if conv.brand_id}
    brands_map = {}
    if brand_ids:
        brand_rows = await db.execute(select(Brand).where(Brand.id.in_(brand_ids)))
        brands_map = {b.id: b for b in brand_rows.scalars().all()}

    # Batch fetch channels (one query) for the "Replying as <number>" indicator.
    channel_ids = {conv.channel_id for conv in conversations if conv.channel_id}
    channels_map = {}
    if channel_ids:
        channel_rows = await db.execute(select(Channel).where(Channel.id.in_(channel_ids)))
        channels_map = {c.id: c for c in channel_rows.scalars().all()}

    # Batch fetch readable Meta ad names for this page's distinct ad ids (ONE query,
    # not one per row). This is the LEFT JOIN of the spec expressed as a batched
    # lookup: a conversation with no matching meta_ad_labels row simply gets None
    # names, and prefill-only attribution (no first_ad_id) never queries at all.
    ad_ids = {conv.first_ad_id for conv in conversations if conv.first_ad_id}
    ad_labels_map = {}
    if ad_ids:
        label_rows = await db.execute(select(MetaAdLabel).where(MetaAdLabel.ad_id.in_(ad_ids)))
        ad_labels_map = {label.ad_id: label for label in label_rows.scalars().all()}

    # Map new statuses to frontend-friendly values
    status_map = {
        "active": "active",
        "closed": "resolved",
        "escalated": "waiting",
        "unread": "unread",
        "waiting": "waiting",
        "ai_handling": "ai_handling",
    }

    items = []
    for conv in conversations:
        # Use pre-fetched data (no database queries in loop!)
        message_count = msg_counts.get(conv.id, 0)
        last_msg_data = last_messages.get(conv.id)

        # Null-safe contact display: Instagram customers have no phone (IGSID only).
        _cust = conv.customer
        _phone_display = format_phone_display(_cust.phone)
        _name_display = (
            _cust.name
            or (f"@{_cust.instagram_username}" if _cust.instagram_username else None)
            or (_phone_display if _cust.phone else "Instagram user")
        )

        # Ad attribution block (spec 2.2) — null for organic conversations. Built
        # through the schema so this inline dict and the documented response shape
        # cannot drift apart (mode="json" gives the same ISO strings as the fields
        # around it).
        _ad = None
        if conv.first_ad_at is not None:
            _label = ad_labels_map.get(conv.first_ad_id) if conv.first_ad_id else None
            _ad = ConversationAdInfo(
                slug=conv.first_ad_slug,
                ad_id=conv.first_ad_id,
                at=conv.first_ad_at,
                source=conv.first_ad_source,
                ad_name=_label.ad_name if _label else None,
                adset_name=_label.adset_name if _label else None,
                campaign_name=_label.campaign_name if _label else None,
            ).model_dump(mode="json")

        items.append({
            "id": str(conv.id),
            "customer_id": str(conv.customer_id),
            "customer": {
                "id": str(_cust.id),
                "name": _name_display,
                "phone": _phone_display,
                "instagram_username": _cust.instagram_username,
                "profile_picture_url": _cust.profile_picture_url,
                "lead_status": _cust.lead_status.value if _cust.lead_status else "new_lead",
                "lead_score": _cust.lead_score or 0,
            },
            "status": status_map.get(conv.status.value, conv.status.value),
            "channel": conv.channel.value,
            "brand": (
                {"id": str(_b.id), "slug": _b.slug, "name": _b.name, "color": _b.color}
                if (_b := brands_map.get(conv.brand_id)) else None
            ),
            "channel_display_number": (
                _c.display_phone_number if (_c := channels_map.get(conv.channel_id)) else None
            ),
            "order_context": order_contexts.get((conv.customer_id, conv.brand_id)),
            "ai_enabled": conv.ai_handled,
            "tags": conv.tags or [],
            "assigned_to_id": str(conv.assigned_to_id) if conv.assigned_to_id else None,
            "assigned_at": conv.assigned_at.isoformat() if conv.assigned_at else None,
            "message_count": message_count,
            "last_message": last_msg_data["content"] if last_msg_data else None,
            "last_message_at": last_msg_data["created_at"].isoformat() if last_msg_data else None,
            "created_at": conv.started_at.isoformat(),
            "updated_at": conv.started_at.isoformat(),
            # New tracking fields
            "last_customer_message_at": conv.last_customer_message_at.isoformat() if conv.last_customer_message_at else None,
            "last_agent_reply_at": conv.last_agent_reply_at.isoformat() if conv.last_agent_reply_at else None,
            "last_ai_reply_at": conv.last_ai_reply_at.isoformat() if conv.last_ai_reply_at else None,
            "needs_attention": conv.needs_attention,
            "ai_confidence_low": conv.ai_confidence_low,
            # Where this conversation came from (null = organic)
            "ad": _ad,
        })

    return items

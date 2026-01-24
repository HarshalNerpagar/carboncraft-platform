"""
CarbonCraft AI System - Regional A/B Testing Service

Service for managing regional A/B testing (ULTRATHINK+).
Enables region-specific prompt variants based on customer location.

Key Features:
- Detect customer region from phone number
- Select region-specific variants
- Track regional performance
- Manage regional segments
"""

import re
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

import structlog
from sqlalchemy import select, func, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.prompt_variant import PromptVariant
from app.models.training import ExtractedPattern, PromptVersion
from app.models.conversation import Conversation
from app.models.customer import Customer

logger = structlog.get_logger(__name__)


class RegionalSegment:
    """Regional segment constants."""
    DELHI_NCR = "delhi_ncr"
    MUMBAI = "mumbai"
    BANGALORE = "bangalore"
    CHENNAI = "chennai"
    KOLKATA = "kolkata"
    HYDERABAD = "hyderabad"
    PUNE = "pune"
    AHMEDABAD = "ahmedabad"
    TIER2 = "tier2"  # Smaller cities
    TIER3 = "tier3"  # Rural/small towns
    UNKNOWN = "unknown"


# Indian phone number prefix to region mapping
# First 2-3 digits of mobile numbers (after country code)
PHONE_PREFIX_REGIONS = {
    # Delhi NCR
    "98": RegionalSegment.DELHI_NCR,
    "99": RegionalSegment.DELHI_NCR,
    "70": RegionalSegment.DELHI_NCR,
    "88": RegionalSegment.DELHI_NCR,
    "77": RegionalSegment.DELHI_NCR,

    # Mumbai
    "72": RegionalSegment.MUMBAI,
    "79": RegionalSegment.MUMBAI,
    "86": RegionalSegment.MUMBAI,
    "93": RegionalSegment.MUMBAI,

    # Bangalore
    "80": RegionalSegment.BANGALORE,
    "81": RegionalSegment.BANGALORE,
    "96": RegionalSegment.BANGALORE,

    # Chennai
    "73": RegionalSegment.CHENNAI,
    "82": RegionalSegment.CHENNAI,
    "94": RegionalSegment.CHENNAI,

    # Kolkata
    "83": RegionalSegment.KOLKATA,
    "90": RegionalSegment.KOLKATA,

    # Hyderabad
    "84": RegionalSegment.HYDERABAD,
    "89": RegionalSegment.HYDERABAD,

    # Pune
    "76": RegionalSegment.PUNE,
    "85": RegionalSegment.PUNE,

    # Ahmedabad
    "75": RegionalSegment.AHMEDABAD,
    "87": RegionalSegment.AHMEDABAD,
}

# City names to region mapping (from customer.city field)
CITY_REGIONS = {
    # Delhi NCR
    "delhi": RegionalSegment.DELHI_NCR,
    "new delhi": RegionalSegment.DELHI_NCR,
    "noida": RegionalSegment.DELHI_NCR,
    "gurgaon": RegionalSegment.DELHI_NCR,
    "gurugram": RegionalSegment.DELHI_NCR,
    "faridabad": RegionalSegment.DELHI_NCR,
    "ghaziabad": RegionalSegment.DELHI_NCR,

    # Mumbai
    "mumbai": RegionalSegment.MUMBAI,
    "navi mumbai": RegionalSegment.MUMBAI,
    "thane": RegionalSegment.MUMBAI,

    # Bangalore
    "bangalore": RegionalSegment.BANGALORE,
    "bengaluru": RegionalSegment.BANGALORE,

    # Chennai
    "chennai": RegionalSegment.CHENNAI,

    # Kolkata
    "kolkata": RegionalSegment.KOLKATA,
    "calcutta": RegionalSegment.KOLKATA,

    # Hyderabad
    "hyderabad": RegionalSegment.HYDERABAD,

    # Pune
    "pune": RegionalSegment.PUNE,

    # Ahmedabad
    "ahmedabad": RegionalSegment.AHMEDABAD,
}


class RegionalABService:
    """
    Service for regional A/B testing.

    Detects customer regions and selects appropriate prompt variants
    for localized testing.
    """

    def __init__(self, db: AsyncSession):
        """
        Initialize Regional A/B service.

        Args:
            db: Async database session
        """
        self.db = db

    def detect_region(
        self,
        phone: Optional[str] = None,
        city: Optional[str] = None,
        state: Optional[str] = None
    ) -> str:
        """
        Detect customer region from phone number and/or location.

        Priority:
        1. City name (most accurate)
        2. Phone prefix (fallback)
        3. UNKNOWN if neither available

        Args:
            phone: Customer phone number (10 digits)
            city: Customer city name
            state: Customer state name (for tier classification)

        Returns:
            Regional segment string
        """
        # Try city first (most accurate)
        if city:
            city_lower = city.lower().strip()
            if city_lower in CITY_REGIONS:
                return CITY_REGIONS[city_lower]

        # Try phone prefix
        if phone:
            # Normalize phone: remove country code, spaces, etc.
            phone_clean = re.sub(r'\D', '', phone)
            if phone_clean.startswith('91'):
                phone_clean = phone_clean[2:]
            if phone_clean.startswith('0'):
                phone_clean = phone_clean[1:]

            if len(phone_clean) >= 2:
                prefix = phone_clean[:2]
                if prefix in PHONE_PREFIX_REGIONS:
                    return PHONE_PREFIX_REGIONS[prefix]

        # Fall back to tier classification based on state
        if state:
            state_lower = state.lower().strip()
            # Major metro states typically have tier1 cities
            tier1_states = {
                "maharashtra", "karnataka", "tamil nadu",
                "telangana", "west bengal", "gujarat"
            }
            if state_lower in tier1_states:
                return RegionalSegment.TIER2
            return RegionalSegment.TIER3

        return RegionalSegment.UNKNOWN

    async def detect_and_set_customer_region(
        self,
        customer: Customer
    ) -> str:
        """
        Detect and set region for a customer.

        Also updates the customer's regional_classification field.

        Args:
            customer: Customer to analyze

        Returns:
            Detected regional segment
        """
        region = self.detect_region(
            phone=customer.phone,
            city=customer.city,
            state=customer.state
        )

        customer.regional_classification = region
        await self.db.commit()

        logger.info(
            "Set customer region",
            customer_id=str(customer.id),
            region=region
        )

        return region

    async def select_regional_variant(
        self,
        conversation_id: uuid.UUID,
        customer_region: str
    ) -> Optional[PromptVariant]:
        """
        Select a region-specific variant for a conversation.

        First looks for variants targeting the specific region,
        then falls back to global variants if none found.

        Args:
            conversation_id: The conversation to select for
            customer_region: The customer's regional segment

        Returns:
            Selected PromptVariant or None if no variants available
        """
        # Get active prompt version
        version_result = await self.db.execute(
            select(PromptVersion)
            .where(PromptVersion.is_active == True)
            .limit(1)
        )
        version = version_result.scalar_one_or_none()

        if not version:
            return None

        # Look for regional variant first
        regional_result = await self.db.execute(
            select(PromptVariant)
            .where(
                PromptVariant.prompt_version_id == version.id,
                PromptVariant.is_active == True,
                PromptVariant.regional_segment == customer_region
            )
            .order_by(func.random())  # Random selection among regional variants
            .limit(1)
        )
        regional_variant = regional_result.scalar_one_or_none()

        if regional_variant:
            logger.info(
                "Selected regional variant",
                conversation_id=str(conversation_id),
                region=customer_region,
                variant=regional_variant.variant_name
            )
            return regional_variant

        # Fall back to global variants (no regional_segment)
        global_result = await self.db.execute(
            select(PromptVariant)
            .where(
                PromptVariant.prompt_version_id == version.id,
                PromptVariant.is_active == True,
                or_(
                    PromptVariant.regional_segment == None,
                    PromptVariant.regional_segment == ""
                )
            )
            .limit(1)
        )
        global_variant = global_result.scalar_one_or_none()

        if global_variant:
            logger.info(
                "Selected global variant (no regional match)",
                conversation_id=str(conversation_id),
                region=customer_region,
                variant=global_variant.variant_name
            )

        return global_variant

    async def get_regional_performance(
        self,
        days: int = 30
    ) -> Dict[str, Dict[str, Any]]:
        """
        Get performance metrics by region.

        Args:
            days: Number of days to analyze

        Returns:
            Dict mapping region to performance metrics
        """
        since = datetime.utcnow() - timedelta(days=days)

        # Get conversation counts and outcomes by region
        result = await self.db.execute(
            select(
                Conversation.customer_region,
                func.count(Conversation.id).label('total'),
                func.sum(
                    func.cast(Conversation.status == 'closed', int)
                ).label('closed'),
            )
            .where(
                Conversation.started_at >= since,
                Conversation.customer_region.isnot(None)
            )
            .group_by(Conversation.customer_region)
        )

        performance = {}
        for row in result.all():
            region = row[0]
            total = row[1] or 0
            closed = row[2] or 0

            performance[region] = {
                "total_conversations": total,
                "closed_conversations": closed,
                "close_rate": (closed / total) if total > 0 else 0,
            }

        return performance

    async def get_regional_variants(
        self,
        region: Optional[str] = None
    ) -> List[PromptVariant]:
        """
        Get variants for a region (or all regional variants).

        Args:
            region: Optional specific region to filter by

        Returns:
            List of PromptVariant records
        """
        query = select(PromptVariant).where(
            PromptVariant.is_active == True,
            PromptVariant.regional_segment.isnot(None)
        )

        if region:
            query = query.where(PromptVariant.regional_segment == region)

        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def create_regional_variant(
        self,
        prompt_version_id: uuid.UUID,
        variant_name: str,
        variant_content: str,
        regional_segment: str,
        description: Optional[str] = None,
        hypothesis: Optional[str] = None
    ) -> PromptVariant:
        """
        Create a new regional variant.

        Args:
            prompt_version_id: Parent prompt version
            variant_name: Name of the variant
            variant_content: Full prompt content
            regional_segment: Target region
            description: Optional description
            hypothesis: Optional hypothesis being tested

        Returns:
            Created PromptVariant
        """
        variant = PromptVariant(
            prompt_version_id=prompt_version_id,
            variant_name=variant_name,
            variant_content=variant_content,
            regional_segment=regional_segment,
            description=description,
            hypothesis=hypothesis,
            is_active=True,
            activated_at=datetime.utcnow()
        )

        self.db.add(variant)
        await self.db.commit()

        logger.info(
            "Created regional variant",
            variant_id=str(variant.id),
            region=regional_segment,
            name=variant_name
        )

        return variant

    async def update_pattern_regional_effectiveness(
        self,
        pattern: ExtractedPattern,
        region: str,
        success: bool
    ) -> None:
        """
        Update a pattern's regional effectiveness tracking.

        Args:
            pattern: The pattern to update
            region: The region where the pattern was used
            success: Whether the interaction was successful
        """
        effectiveness = pattern.regional_effectiveness or {}

        if region not in effectiveness:
            effectiveness[region] = {
                "success_count": 0,
                "total_count": 0,
                "success_rate": 0.0
            }

        effectiveness[region]["total_count"] += 1
        if success:
            effectiveness[region]["success_count"] += 1

        total = effectiveness[region]["total_count"]
        successes = effectiveness[region]["success_count"]
        effectiveness[region]["success_rate"] = successes / total

        pattern.regional_effectiveness = effectiveness
        await self.db.commit()

    async def get_all_regions(self) -> List[str]:
        """
        Get all regions with data.

        Returns:
            List of region strings
        """
        result = await self.db.execute(
            select(Conversation.customer_region)
            .where(Conversation.customer_region.isnot(None))
            .distinct()
        )
        return [row[0] for row in result.all() if row[0]]


# Convenience functions
def detect_region_from_phone(phone: str) -> str:
    """Convenience function to detect region from phone number."""
    service = RegionalABService(None)  # DB not needed for this
    return service.detect_region(phone=phone)


async def select_regional_variant_for_conversation(
    db: AsyncSession,
    conversation_id: uuid.UUID,
    customer_region: str
) -> Optional[PromptVariant]:
    """Convenience function to select a regional variant."""
    service = RegionalABService(db)
    return await service.select_regional_variant(conversation_id, customer_region)

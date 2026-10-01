"""Bounded browser observations. None of these fields proves a person or payment."""
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional
from uuid import UUID
from urllib.parse import urlsplit
import re
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

class JourneyTouch(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    event_id: UUID
    occurred_at: datetime
    session_id: UUID
    landing_path: str = Field(default="/", max_length=500)
    experiment: Optional[str] = Field(None, max_length=64)
    arm: Optional[str] = Field(None, max_length=64)
    campaign_id: Optional[str] = Field(None, max_length=64)
    adset_id: Optional[str] = Field(None, max_length=64)
    ad_id: Optional[str] = Field(None, max_length=64)
    utm_source: Optional[str] = Field(None, max_length=100)
    utm_medium: Optional[str] = Field(None, max_length=100)
    utm_campaign: Optional[str] = Field(None, max_length=100)
    utm_content: Optional[str] = Field(None, max_length=100)

    @field_validator("occurred_at")
    @classmethod
    def timestamp(cls, value):
        if value.tzinfo is None:
            raise ValueError("timezone required")
        now = datetime.now(timezone.utc)
        if not now-timedelta(days=90) <= value <= now+timedelta(minutes=5):
            raise ValueError("browser observation outside allowed window")
        return value.astimezone(timezone.utc)

    @field_validator("landing_path")
    @classmethod
    def path_only(cls, value):
        # Do not retain URL query strings, fragments, credentials or external URLs.
        path = urlsplit(value)
        if path.scheme or path.netloc or not path.path.startswith("/"):
            raise ValueError("local path required")
        if not re.fullmatch(r"/(?:ae(?:/|$))?(?:design/[a-z0-9-]+|designs(?:/[a-z0-9-]+)?|go/[a-z0-9-]+|custom|how-it-works|faq|reviews|contact)?", path.path) or len(path.path) > 200:
            raise ValueError("public browsing path required")
        return path.path

    @field_validator("campaign_id", "adset_id", "ad_id", mode="before")
    @classmethod
    def meta_id(cls, value):
        return value if isinstance(value, str) and re.fullmatch(r"[0-9]{5,32}", value) else None

    @field_validator("experiment", "arm", "utm_source", "utm_medium", "utm_campaign", "utm_content", mode="before")
    @classmethod
    def label(cls, value):
        return value.strip() if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_. -]+", value) else None

class JourneyContext(BaseModel):
    model_config = ConfigDict(extra="ignore")
    schema_version: Literal[1] = 1
    session_id: UUID
    checkout_key: Optional[UUID] = None
    collection_mode: Literal["session", "memory"] = "session"
    touches: list[JourneyTouch] = Field(default_factory=list, max_length=40)
    truncated: bool = False

    @model_validator(mode="after")
    def same_session(self):
        if any(t.session_id != self.session_id for t in self.touches):
            raise ValueError("touch does not belong to declared session")
        if any(not any((t.ad_id,t.adset_id,t.campaign_id,t.utm_source,t.utm_campaign,t.experiment)) for t in self.touches):
            raise ValueError("touch lacks source evidence")
        return self

    @field_validator("touches")
    @classmethod
    def distinct(cls, values):
        ids = [v.event_id for v in values]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate touch identity")
        return sorted(values, key=lambda v: (v.occurred_at, str(v.event_id)))

def clean_journey(value):
    """Invalid optional telemetry cannot block checkout or become trusted evidence."""
    if value is None:
        return None
    try:
        return JourneyContext.model_validate(value).model_dump(mode="json", exclude_none=True)
    except (ValueError, TypeError):
        return None

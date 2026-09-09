"""Bounded acquisition labels supplied by a website visit, never Meta referrals."""

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class WebsiteAcquisition(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    experiment: Optional[str] = Field(None, max_length=64)
    arm: Optional[str] = Field(None, max_length=64)
    campaign_id: Optional[str] = Field(None, max_length=64)
    adset_id: Optional[str] = Field(None, max_length=64)
    ad_id: Optional[str] = Field(None, max_length=64)
    utm_source: Optional[str] = Field(None, max_length=100)
    utm_medium: Optional[str] = Field(None, max_length=100)
    utm_campaign: Optional[str] = Field(None, max_length=100)
    utm_content: Optional[str] = Field(None, max_length=100)
    first_touch_at: Optional[str] = Field(None, max_length=40)
    landing_path: Optional[str] = Field(None, max_length=500)
    provenance: Literal["website_click"] = "website_click"

    def attribution_dict(self) -> Optional[dict]:
        """An empty visit is unknown, not a manufactured acquisition record."""
        values = self.model_dump(exclude_none=True)
        values = {key: value for key, value in values.items() if value}
        return values if any(key != "provenance" for key in values) else None

"""Customer-facing inbound collection input, without provider/session identifiers."""
import re

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ForwardPickupAddress(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=2, max_length=100)
    phone: str = Field(min_length=10, max_length=16)
    email: str = Field(min_length=5, max_length=200)
    address: str = Field(min_length=8, max_length=500)
    landmark: str = Field(default="", max_length=200)
    city: str = Field(min_length=2, max_length=100)
    state: str = Field(min_length=2, max_length=100)
    pincode: str = Field(pattern=r"^[1-9][0-9]{5}$")
    ready: bool
    expected_digest: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")

    @field_validator("name", "email", "address", "landmark", "city", "state", "pincode", mode="before")
    @classmethod
    def trim(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("phone", mode="before")
    @classmethod
    def normalize_phone(cls, value):
        value = re.sub(r"[\s()+-]", "", str(value))
        if len(value) == 12 and value.startswith("91"):
            value = value[2:]
        if len(value) == 11 and value.startswith("0"):
            value = value[1:]
        if not re.fullmatch(r"[6-9][0-9]{9}", value):
            raise ValueError("Enter a valid Indian mobile number")
        return value

    @field_validator("email")
    @classmethod
    def valid_email(cls, value):
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Enter a valid email address")
        return value


class ForwardPickupOtp(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(pattern=r"^[0-9]{6}$")


class ForwardPickupTrial(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    weight_kg: float = Field(default=0.3, gt=0, le=5)
    length_cm: float = Field(default=15, gt=0, le=60)
    breadth_cm: float = Field(default=10, gt=0, le=60)
    height_cm: float = Field(default=5, gt=0, le=60)
    declared_value: float = Field(default=100, gt=0, le=100000)
    max_rate: float = Field(default=400, gt=0, le=400)

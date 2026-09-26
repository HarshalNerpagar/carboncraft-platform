from decimal import Decimal
import re
from pydantic import BaseModel, Field, ConfigDict, field_validator


class OutboundParcel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    weight_kg: Decimal = Field(default=Decimal("0.3"), gt=0, le=30)
    length_cm: Decimal = Field(default=Decimal("15"), gt=0, le=200)
    width_cm: Decimal = Field(default=Decimal("10"), gt=0, le=200)
    height_cm: Decimal = Field(default=Decimal("5"), gt=0, le=200)
    declared_value: Decimal = Field(gt=0, le=100000, decimal_places=2)
    cod_amount: Decimal = Field(default=Decimal("0"), ge=0, le=100000, decimal_places=2)


class DeliveryAddress(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=2, max_length=100)
    phone: str
    address: str = Field(min_length=8, max_length=400)
    landmark: str = Field(default="", max_length=150)
    pincode: str = Field(pattern=r"^[1-9]\d{5}$")
    city: str = Field(min_length=2, max_length=100)
    state: str = Field(min_length=2, max_length=100)

    @field_validator("phone")
    @classmethod
    def phone_number(cls, value):
        digits = re.sub(r"\D", "", value)
        if len(digits) == 12 and digits.startswith("91"):
            digits = digits[2:]
        if not re.fullmatch(r"[6-9]\d{9}", digits):
            raise ValueError("Enter a valid Indian mobile number")
        return digits

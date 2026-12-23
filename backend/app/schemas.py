"""Pydantic request/response contracts."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, PlainSerializer, field_validator


def iso(d: datetime | None) -> str | None:
    """SQLite returns naive datetimes; everything is stored in UTC."""
    if d is None:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


UTCDatetime = Annotated[datetime, PlainSerializer(iso, return_type=str)]


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    display_name: str | None = Field(default=None, max_length=80)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    email: str
    display_name: str | None
    preferred_currency: str
    preferred_unit: str
    created_at: UTCDatetime


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class PrefsIn(BaseModel):
    display_name: str | None = Field(default=None, max_length=80)
    preferred_currency: Literal["USD", "INR"] | None = None
    preferred_unit: Literal["oz", "10g"] | None = None


AlertSymbol = Literal["XAUUSD", "XAU24K", "XAU22K", "XAU18K"]


class AlertIn(BaseModel):
    symbol: AlertSymbol
    condition: Literal["ABOVE", "BELOW"]
    target_value: float = Field(gt=0)
    note: str | None = Field(default=None, max_length=140)

    @field_validator("target_value")
    @classmethod
    def sane(cls, v: float) -> float:
        if v > 10_000_000:
            raise ValueError("Target is unrealistically large.")
        return round(v, 2)


class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    symbol: str
    unit: str
    condition: str
    target_value: float
    status: str
    note: str | None
    created_at: UTCDatetime
    triggered_at: UTCDatetime | None
    triggered_price: float | None

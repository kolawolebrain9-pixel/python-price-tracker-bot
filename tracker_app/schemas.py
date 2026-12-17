"""Pydantic v2 request schemas for PriceHawk Commerce Watch."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ProductCreate(BaseModel):
    url: str = Field(..., min_length=1, max_length=2048)
    target_price: float | None = Field(None, gt=0)
    drop_percent: float = Field(5.0, ge=0.5, le=95.0)
    custom_selector: str = Field("", max_length=256)
    check_interval_minutes: int = Field(30, ge=1, le=10080)
    title_override: str = Field("", max_length=180)


class ProductUpdate(BaseModel):
    target_price: float | None = Field(None, gt=0)
    drop_percent: float | None = Field(None, ge=0.5, le=95.0)
    check_interval_minutes: int | None = Field(None, ge=1, le=10080)
    active: bool | None = None
    custom_selector: str | None = Field(None, max_length=256)


class TestAlertRequest(BaseModel):
    message: str = Field("PriceHawk test notification", max_length=500)

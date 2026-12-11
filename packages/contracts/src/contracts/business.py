"""Versioned contracts for observed retail data and exact sales records."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: UUID
    camera_id: UUID
    visitor_id: str = Field(min_length=1, max_length=128)
    event_type: Literal["ENTRY", "EXIT", "ZONE_ENTER", "ZONE_EXIT", "ZONE_DWELL"]
    observed_at: AwareDatetime
    zone_id: str | None = Field(default=None, max_length=128)
    dwell_ms: int | None = Field(default=None, ge=0, le=86_400_000)
    is_staff: bool = False
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)


class SaleRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    external_id: str = Field(min_length=1, max_length=128)
    occurred_at: AwareDatetime
    amount_minor: int = Field(ge=-(10**12), le=10**12)
    kind: Literal["sale", "refund"]

    @model_validator(mode="after")
    def check_amount(self) -> SaleRecord:
        if (self.kind == "sale" and self.amount_minor <= 0) or (
            self.kind == "refund" and self.amount_minor >= 0
        ):
            raise ValueError("sale amounts must be positive and refund amounts negative")
        return self


class ImportResult(BaseModel):
    accepted: int
    duplicates: int


class ObservedMetrics(BaseModel):
    start: datetime
    end: datetime
    observed_entries: int
    sales_count: int
    refund_count: int
    net_sales_minor: int
    transaction_to_visit_ratio: float | None
    conversion_rate: None = None
    coverage_verified: bool = False
    currency: Literal["INR"] = "INR"

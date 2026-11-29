from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .matching.types import Side


class TradeIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    source: str = Field(min_length=1, max_length=32)
    trade_ref: str = Field(min_length=1, max_length=64)
    symbol: str = Field(min_length=1, max_length=32)
    side: Side
    quantity: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    price: Decimal = Field(gt=0, max_digits=20, decimal_places=8)
    currency: str = Field(min_length=3, max_length=3)
    trade_date: date
    settle_date: date

    @field_validator("source", "symbol", "currency")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.upper()

    @field_validator("side", mode="before")
    @classmethod
    def _side(cls, v: Any) -> Any:
        return v.strip().upper() if isinstance(v, str) else v

    @model_validator(mode="after")
    def _dates(self):
        if self.settle_date < self.trade_date:
            raise ValueError("settle_date must be on or after trade_date")
        return self


class IngestRequest(BaseModel):
    source: str = Field(min_length=1, max_length=32)
    batch_id: str = Field(min_length=1, max_length=64)
    trades: list[dict[str, Any]] = Field(max_length=50_000)


class IngestError(BaseModel):
    row: int
    reason: str


class IngestResponse(BaseModel):
    batch_id: str
    source: str
    received: int
    inserted: int
    duplicates: int
    rejected: int
    errors: list[IngestError]


class _ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class TradeOut(_ORM):
    id: int
    source: str
    trade_ref: str
    symbol: str
    side: str
    quantity: Decimal
    price: Decimal
    currency: str
    trade_date: date
    settle_date: date
    status: str
    batch_id: str


class RunRequest(BaseModel):
    source_a: str = Field(min_length=1, max_length=32)
    source_b: str = Field(min_length=1, max_length=32)


class RunOut(_ORM):
    id: int
    source_a: str
    source_b: str
    status: str
    started_at: datetime
    finished_at: datetime | None
    total_a: int
    total_b: int
    matched: int
    exceptions_created: int
    auto_match_rate: float


class EventOut(_ORM):
    from_status: str
    to_status: str
    actor: str
    note: str | None
    at: datetime


class ExceptionOut(_ORM):
    id: int
    run_id: int
    trade_id: int
    counter_trade_id: int | None
    type: str
    severity: str
    status: str
    assignee: str | None
    details: dict[str, Any]
    created_at: datetime
    due_at: datetime
    resolved_at: datetime | None
    resolution_note: str | None


class ExceptionDetail(ExceptionOut):
    events: list[EventOut]


class TransitionIn(BaseModel):
    to_status: str
    actor: str = Field(min_length=1, max_length=64)
    note: str | None = None


class AssignIn(BaseModel):
    assignee: str = Field(min_length=1, max_length=64)
    actor: str = Field(min_length=1, max_length=64)

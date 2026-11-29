from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import (JSON, Date, DateTime, Float, ForeignKey, Index, Numeric,
                        String, Text, UniqueConstraint)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

JsonType = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Trade(Base):
    __tablename__ = "trades"
    __table_args__ = (
        UniqueConstraint("source", "trade_ref", name="uq_trade_source_ref"),
        Index("ix_trade_source_status", "source", "status"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(32))
    trade_ref: Mapped[str] = mapped_column(String(64))
    symbol: Mapped[str] = mapped_column(String(32))
    side: Mapped[str] = mapped_column(String(4))
    quantity: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    price: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    currency: Mapped[str] = mapped_column(String(3))
    trade_date: Mapped[date] = mapped_column(Date)
    settle_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), default="UNMATCHED")  # UNMATCHED|MATCHED|EXCEPTION
    batch_id: Mapped[str] = mapped_column(String(64))
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RejectedRecord(Base):
    """Rows that failed validation at ingest. Nothing is silently dropped."""
    __tablename__ = "rejected_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(32))
    batch_id: Mapped[str] = mapped_column(String(64))
    row_index: Mapped[int]
    raw: Mapped[Any] = mapped_column(JsonType)
    reason: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ReconRun(Base):
    __tablename__ = "recon_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_a: Mapped[str] = mapped_column(String(32))
    source_b: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), default="RUNNING")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    total_a: Mapped[int] = mapped_column(default=0)
    total_b: Mapped[int] = mapped_column(default=0)
    matched: Mapped[int] = mapped_column(default=0)
    exceptions_created: Mapped[int] = mapped_column(default=0)
    auto_match_rate: Mapped[float] = mapped_column(Float, default=0.0)


class MatchRecord(Base):
    __tablename__ = "matches"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("recon_runs.id"), index=True)
    trade_a_id: Mapped[int] = mapped_column(ForeignKey("trades.id"))
    trade_b_id: Mapped[int] = mapped_column(ForeignKey("trades.id"))
    match_type: Mapped[str] = mapped_column(String(16))


class ReconException(Base):
    __tablename__ = "exceptions"
    __table_args__ = (Index("ix_exc_status_sev", "status", "severity"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("recon_runs.id"), index=True)
    trade_id: Mapped[int] = mapped_column(ForeignKey("trades.id"), index=True)
    counter_trade_id: Mapped[int | None] = mapped_column(ForeignKey("trades.id"))
    type: Mapped[str] = mapped_column(String(32), index=True)
    severity: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(16), default="OPEN")
    assignee: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[Any] = mapped_column(JsonType, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolution_note: Mapped[str | None] = mapped_column(Text)
    events: Mapped[list["ExceptionEvent"]] = relationship(
        order_by="ExceptionEvent.id", cascade="all, delete-orphan")


class ExceptionEvent(Base):
    """Append-only audit trail for every state change."""
    __tablename__ = "exception_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    exception_id: Mapped[int] = mapped_column(ForeignKey("exceptions.id"), index=True)
    from_status: Mapped[str] = mapped_column(String(16))
    to_status: Mapped[str] = mapped_column(String(16))
    actor: Mapped[str] = mapped_column(String(64))
    note: Mapped[str | None] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

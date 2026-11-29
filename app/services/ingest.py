from __future__ import annotations

from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import RejectedRecord, Trade
from ..schemas import IngestError, IngestResponse, TradeIn

CHUNK = 500


def ingest_trades(db: Session, source: str, batch_id: str, rows: list[dict[str, Any]]) -> IngestResponse:
    """Validate row-by-row so one bad record never fails the batch; re-ingest is idempotent."""
    source = source.strip().upper()
    valid: list[TradeIn] = []
    errors: list[IngestError] = []
    seen: set[str] = set()
    dupes = 0

    for i, row in enumerate(rows):
        try:
            t = TradeIn.model_validate({**row, "source": source})
        except ValidationError as e:
            reason = "; ".join(f"{'.'.join(map(str, err['loc']))}: {err['msg']}" for err in e.errors())
            errors.append(IngestError(row=i, reason=reason))
            db.add(RejectedRecord(source=source, batch_id=batch_id, row_index=i, raw=row, reason=reason))
            continue
        if t.trade_ref in seen:
            dupes += 1
            continue
        seen.add(t.trade_ref)
        valid.append(t)

    refs = [t.trade_ref for t in valid]
    existing: set[str] = set()
    for i in range(0, len(refs), CHUNK):
        existing.update(db.scalars(
            select(Trade.trade_ref).where(Trade.source == source, Trade.trade_ref.in_(refs[i:i + CHUNK]))))

    new = [t for t in valid if t.trade_ref not in existing]
    dupes += len(valid) - len(new)
    db.add_all(
        Trade(**{**t.model_dump(), "side": t.side.value, "batch_id": batch_id}) for t in new
    )
    db.commit()

    return IngestResponse(batch_id=batch_id, source=source, received=len(rows), inserted=len(new),
                          duplicates=dupes, rejected=len(errors), errors=errors[:50])

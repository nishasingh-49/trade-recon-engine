from fastapi import APIRouter, Query
from sqlalchemy import select

from ..db import DB
from ..models import Trade
from ..schemas import IngestRequest, IngestResponse, TradeOut
from ..services.ingest import ingest_trades

router = APIRouter(prefix="/api/v1/trades", tags=["trades"])


@router.post("/ingest", response_model=IngestResponse)
def ingest(body: IngestRequest, db: DB):
    """Idempotent batch ingest. Invalid rows are quarantined, never fail the batch."""
    return ingest_trades(db, body.source, body.batch_id, body.trades)


@router.get("", response_model=list[TradeOut])
def list_trades(db: DB, source: str | None = None, status: str | None = None,
                limit: int = Query(100, le=500), offset: int = 0):
    q = select(Trade).order_by(Trade.id).limit(limit).offset(offset)
    if source:
        q = q.where(Trade.source == source.upper())
    if status:
        q = q.where(Trade.status == status.upper())
    return list(db.scalars(q))

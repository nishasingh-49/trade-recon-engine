from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..matching.engine import reconcile
from ..matching.types import BreakType, Tolerances, TradeRecord
from ..models import MatchRecord, ReconException, ReconRun, Trade, utcnow
from .workflow import OPEN_STATES, apply_transition


def _record(t: Trade) -> TradeRecord:
    return TradeRecord(t.id, t.source, t.trade_ref, t.symbol, t.side, t.quantity, t.price,
                       t.currency, t.trade_date, t.settle_date)


def run_reconciliation(db: Session, source_a: str, source_b: str) -> ReconRun:
    cfg = get_settings()
    source_a, source_b = source_a.strip().upper(), source_b.strip().upper()
    run = ReconRun(source_a=source_a, source_b=source_b)
    db.add(run)
    db.flush()

    def pending(src: str) -> list[Trade]:
        return list(db.scalars(select(Trade).where(Trade.source == src, Trade.status == "UNMATCHED")))

    ta, tb = pending(source_a), pending(source_b)
    by_id = {t.id: t for t in ta + tb}
    result = reconcile([_record(t) for t in ta], [_record(t) for t in tb],
                       Tolerances(cfg.price_tolerance, cfg.quantity_tolerance),
                       source_a=source_a, source_b=source_b)

    matched_ids: set[int] = set()
    for m in result.matches:
        db.add(MatchRecord(run_id=run.id, trade_a_id=m.a_id, trade_b_id=m.b_id, match_type=m.match_type.value))
        by_id[m.a_id].status = by_id[m.b_id].status = "MATCHED"
        matched_ids.update((m.a_id, m.b_id))

    open_missing = set(db.scalars(select(ReconException.trade_id).where(
        ReconException.type == BreakType.MISSING_COUNTERPARTY.value,
        ReconException.status.in_(OPEN_STATES))))

    created = 0
    now = utcnow()
    for br in result.breaks:
        if br.type is BreakType.MISSING_COUNTERPARTY:
            if br.trade_id in open_missing:
                continue  # already tracked; stays UNMATCHED so a late arrival can still match
        else:
            by_id[br.trade_id].status = "EXCEPTION"
            if br.counter_trade_id:
                by_id[br.counter_trade_id].status = "EXCEPTION"
        db.add(ReconException(
            run_id=run.id, trade_id=br.trade_id, counter_trade_id=br.counter_trade_id,
            type=br.type.value, severity=br.severity.value, details=br.details,
            created_at=now, due_at=now + timedelta(hours=cfg.sla_hours(br.severity.value))))
        created += 1

    # Late-arriving counterparty records auto-resolve their earlier MISSING exceptions.
    if matched_ids:
        stale = db.scalars(select(ReconException).where(
            ReconException.type == BreakType.MISSING_COUNTERPARTY.value,
            ReconException.status.in_(OPEN_STATES),
            ReconException.trade_id.in_(matched_ids)))
        for ex in stale:
            apply_transition(db, ex, "RESOLVED", "system", f"Counterparty record arrived; auto-matched in run {run.id}")

    run.total_a, run.total_b = result.count_a, result.count_b
    run.matched = len(result.matches)
    run.exceptions_created = created
    run.auto_match_rate = result.auto_match_rate
    run.status = "COMPLETED"
    run.finished_at = utcnow()
    db.commit()
    return run

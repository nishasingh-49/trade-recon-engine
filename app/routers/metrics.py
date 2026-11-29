from collections import Counter

from fastapi import APIRouter
from sqlalchemy import func, select

from ..db import DB
from ..models import ReconException, ReconRun, Trade, utcnow
from ..services.workflow import OPEN_STATES

router = APIRouter(prefix="/api/v1/metrics", tags=["metrics"])


@router.get("/summary")
def summary(db: DB):
    trades = dict(db.execute(select(Trade.status, func.count()).group_by(Trade.status)).all())
    open_by_sev = dict(db.execute(
        select(ReconException.severity, func.count())
        .where(ReconException.status.in_(OPEN_STATES)).group_by(ReconException.severity)).all())
    sla_breached = db.scalar(select(func.count()).where(
        ReconException.status.in_(OPEN_STATES), ReconException.due_at < utcnow())) or 0
    by_type = Counter(dict(db.execute(select(ReconException.type, func.count()).group_by(ReconException.type)).all()))
    done = db.execute(select(ReconException.created_at, ReconException.resolved_at)
                      .where(ReconException.resolved_at.is_not(None))).all()
    hours = [(r - c).total_seconds() / 3600 for c, r in done]
    last = db.scalar(select(ReconRun).order_by(ReconRun.id.desc()).limit(1))
    return {
        "trades_by_status": trades,
        "open_exceptions_by_severity": open_by_sev,
        "sla_breached": sla_breached,
        "exceptions_by_type": dict(by_type),
        "mean_time_to_resolve_hours": round(sum(hours) / len(hours), 3) if hours else None,
        "last_run": {"id": last.id, "auto_match_rate": last.auto_match_rate, "matched": last.matched,
                     "exceptions_created": last.exceptions_created} if last else None,
    }

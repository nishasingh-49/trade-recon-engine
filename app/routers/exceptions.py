from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select

from ..db import DB
from ..models import ExceptionEvent, ReconException
from ..schemas import AssignIn, ExceptionDetail, ExceptionOut, TransitionIn
from ..services.workflow import apply_transition

router = APIRouter(prefix="/api/v1/exceptions", tags=["exceptions"])


def _get(db, exc_id: int) -> ReconException:
    ex = db.get(ReconException, exc_id)
    if not ex:
        raise HTTPException(404, "exception not found")
    return ex


@router.get("", response_model=list[ExceptionOut])
def list_exceptions(db: DB, status: str | None = None, severity: str | None = None,
                    type: str | None = None, assignee: str | None = None,
                    limit: int = Query(100, le=500), offset: int = 0):
    q = select(ReconException).order_by(ReconException.due_at, ReconException.id).limit(limit).offset(offset)
    for col, val in ((ReconException.status, status), (ReconException.severity, severity),
                     (ReconException.type, type), (ReconException.assignee, assignee)):
        if val:
            q = q.where(col == (val if col is ReconException.assignee else val.upper()))
    return list(db.scalars(q))


@router.get("/{exc_id}", response_model=ExceptionDetail)
def get_exception(exc_id: int, db: DB):
    return _get(db, exc_id)


@router.post("/{exc_id}/transition", response_model=ExceptionDetail)
def transition(exc_id: int, body: TransitionIn, db: DB):
    ex = _get(db, exc_id)
    try:
        apply_transition(db, ex, body.to_status.upper(), body.actor, body.note)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    db.commit()
    return ex


@router.post("/{exc_id}/assign", response_model=ExceptionDetail)
def assign(exc_id: int, body: AssignIn, db: DB):
    ex = _get(db, exc_id)
    db.add(ExceptionEvent(exception_id=ex.id, from_status=ex.status, to_status=ex.status,
                          actor=body.actor, note=f"assigned to {body.assignee}"))
    ex.assignee = body.assignee
    db.commit()
    return ex

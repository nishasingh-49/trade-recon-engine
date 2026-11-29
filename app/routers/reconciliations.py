from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select

from ..db import DB
from ..models import ReconRun
from ..schemas import RunOut, RunRequest
from ..services.reconcile import run_reconciliation

router = APIRouter(prefix="/api/v1/reconciliations", tags=["reconciliation"])


@router.post("", response_model=RunOut, status_code=201)
def create_run(body: RunRequest, db: DB):
    if body.source_a.strip().upper() == body.source_b.strip().upper():
        raise HTTPException(422, "source_a and source_b must differ")
    return run_reconciliation(db, body.source_a, body.source_b)


@router.get("", response_model=list[RunOut])
def list_runs(db: DB, limit: int = Query(50, le=200)):
    return list(db.scalars(select(ReconRun).order_by(ReconRun.id.desc()).limit(limit)))


@router.get("/{run_id}", response_model=RunOut)
def get_run(run_id: int, db: DB):
    run = db.get(ReconRun, run_id)
    if not run:
        raise HTTPException(404, "run not found")
    return run

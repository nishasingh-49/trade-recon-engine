from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from . import __version__
from .db import DB, Base, engine
from .routers import exceptions, metrics, reconciliations, trades
from .services.workflow import InvalidTransition


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(engine)  # swap for Alembic migrations in production
    yield


app = FastAPI(
    title="Trade Reconciliation & Exception Workflow Engine",
    version=__version__,
    description="Multi-party trade matching, break classification and exception workflow.",
    lifespan=lifespan,
)
for r in (trades.router, reconciliations.router, exceptions.router, metrics.router):
    app.include_router(r)


@app.exception_handler(InvalidTransition)
async def _invalid_transition(_: Request, exc: InvalidTransition):
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.get("/health", tags=["ops"])
def health(db: DB):
    db.execute(text("SELECT 1"))
    return {"status": "ok", "version": __version__}

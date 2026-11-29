"""Daily multi-party trade reconciliation pipeline.

discover -> load (mapped per source, chunked, idempotent) -> reconcile (INTERNAL vs each
counterparty) -> report (surface open HIGH-severity exceptions).
"""
from __future__ import annotations

import csv
import logging
import os
import pathlib
from datetime import datetime, timedelta

import requests
from airflow.decorators import dag, task
from airflow.exceptions import AirflowSkipException

log = logging.getLogger(__name__)

API = os.environ.get("RECON_API_URL", "http://api:8000")
LANDING = pathlib.Path(os.environ.get("LANDING_DIR", "/opt/airflow/data/landing"))
SOURCES = os.environ.get("RECON_SOURCES", "INTERNAL,BROKER_A,CUSTODIAN_B").split(",")
BASE_SOURCE = os.environ.get("RECON_BASE_SOURCE", "INTERNAL")
CHUNK = int(os.environ.get("INGEST_CHUNK", "2000"))


def _post(path: str, payload: dict) -> dict:
    r = requests.post(f"{API}{path}", json=payload, timeout=120)
    r.raise_for_status()
    return r.json()


@dag(
    dag_id="trade_reconciliation_daily",
    schedule="0 18 * * 1-5",
    start_date=datetime(2026, 5, 1),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 3, "retry_delay": timedelta(minutes=2), "retry_exponential_backoff": True},
    tags=["reconciliation"],
)
def trade_reconciliation():
    @task
    def discover(ds=None) -> list[dict]:
        found = []
        for src in SOURCES:
            p = LANDING / src / f"{ds}.csv"
            if p.exists():
                found.append({"source": src, "path": str(p)})
            else:
                log.warning("no file for %s on %s", src, ds)
        if not found:
            raise AirflowSkipException(f"no landing files for {ds}")
        return found

    @task
    def load(item: dict, ds=None) -> dict:
        totals = {"source": item["source"], "received": 0, "inserted": 0, "duplicates": 0, "rejected": 0}
        with open(item["path"], newline="") as fh:
            reader = csv.DictReader(fh)
            chunk, n = [], 0
            for row in reader:
                chunk.append(row)
                if len(chunk) == CHUNK:
                    n = _flush(item["source"], ds, n, chunk, totals)
                    chunk = []
            if chunk:
                _flush(item["source"], ds, n, chunk, totals)
        log.info("loaded %s", totals)
        return totals

    def _flush(source, ds, n, chunk, totals):
        # deterministic batch_id => safe to retry; the API de-duplicates on (source, trade_ref)
        res = _post("/api/v1/trades/ingest", {"source": source, "batch_id": f"{source}:{ds}:{n}", "trades": chunk})
        for k in ("received", "inserted", "duplicates", "rejected"):
            totals[k] += res[k]
        return n + 1

    @task
    def reconcile(loads: list[dict]) -> list[dict]:
        loaded = {x["source"] for x in loads}
        if BASE_SOURCE not in loaded:
            raise ValueError(f"base source {BASE_SOURCE} missing; cannot reconcile")
        runs = [_post("/api/v1/reconciliations", {"source_a": BASE_SOURCE, "source_b": s})
                for s in sorted(loaded - {BASE_SOURCE})]
        for r in runs:
            log.info("run %s %s vs %s: matched=%s exceptions=%s rate=%s",
                     r["id"], r["source_a"], r["source_b"], r["matched"], r["exceptions_created"], r["auto_match_rate"])
        return runs

    @task
    def report(runs: list[dict]) -> None:
        m = requests.get(f"{API}/api/v1/metrics/summary", timeout=30).json()
        high = m["open_exceptions_by_severity"].get("HIGH", 0)
        log.info("metrics: %s", m)
        if high or m["sla_breached"]:
            # hook point: Slack / PagerDuty / email
            log.warning("ATTENTION: %s open HIGH exceptions, %s past SLA", high, m["sla_breached"])

    files = discover()
    loads = load.expand(item=files)
    report(reconcile(loads))


trade_reconciliation()

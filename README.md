# Trade Reconciliation & Exception Workflow Engine

[![CI](https://github.com/nishasingh-49/trade-recon-engine/actions/workflows/ci.yml/badge.svg)](https://github.com/nishasingh-49/trade-recon-engine/actions)
![Python](https://img.shields.io/badge/python-3.12-blue) ![FastAPI](https://img.shields.io/badge/FastAPI-009688) ![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-336791) ![Airflow](https://img.shields.io/badge/Airflow-2.9-017CEE) ![License](https://img.shields.io/badge/license-MIT-green)

An end-to-end engine that ingests multi-party trade feeds, matches them deterministically, classifies every break by type and exposure, and routes breaks through an auditable analyst workflow. Ingestion is orchestrated by Apache Airflow; everything is exposed through a FastAPI service backed by PostgreSQL and covered by a Postman suite. Product spec: [docs/PRD.md](docs/PRD.md).

## Architecture

```mermaid
flowchart LR
  A[Internal books] & B[Broker feed] & C[Custodian feed] --> L[(Landing zone CSV)]
  L --> D[Airflow DAG]
  D -->|chunked, idempotent| I[POST /trades/ingest]
  I --> P[(PostgreSQL)]
  D --> R[POST /reconciliations]
  R --> E[Matching engine]
  E --> P
  P --> X[Exception workflow API]
  X --> U[Analysts / Ops leads]
  D --> M[Metrics + SLA alerts]
```

## Matching engine

Pure, deterministic, `Decimal`-only (no DB or web imports — see [`app/matching/engine.py`](app/matching/engine.py)).

| Pass | Joins on | Outcome |
|------|----------|---------|
| 1. Reference | shared `trade_ref` | clean → `EXACT_REF` match; else field-level breaks |
| 2. Economic key | (symbol, side, ccy, trade date) bucket, qty/price/settle within tolerance | `FUZZY` match (handles re-keyed trades) |
| 3. Residual | lone leftover pair in a bucket → real breaks; everything else → `MISSING_COUNTERPARTY` | ambiguous buckets are never guessed |

**Break types:** `QUANTITY_MISMATCH` · `PRICE_MISMATCH` · `SETTLE_DATE_MISMATCH` · `ATTRIBUTE_MISMATCH` · `MISSING_COUNTERPARTY`
**Severity:** from notional exposure (LOW < 10k, MEDIUM < 100k, HIGH ≥ 100k); attribute mismatches are HIGH; missing trades are at least MEDIUM.
**Boundaries:** tolerance is inclusive (`|a−b| ≤ tol` matches) and tested at exactly-on and one-tick-over.

## Exception workflow

```
OPEN ⇄ IN_REVIEW ──► RESOLVED   (note required)
  └──────────────► WAIVED     (note required)
```
Every transition and assignment writes an append-only audit event. Each exception gets an SLA due date by severity. If a counterparty record arrives late, the next run auto-matches it and auto-resolves the earlier `MISSING_COUNTERPARTY` exception (actor `system`).

## Reliability by design
- **No silent drops:** row-level validation; bad rows go to `rejected_records` with the reason, the rest of the batch loads. `received = inserted + duplicates + rejected`.
- **Idempotent:** unique `(source, trade_ref)`; deterministic Airflow batch ids make retries safe.
- **Re-runs don't duplicate exceptions;** only `UNMATCHED` trades are re-evaluated.
- **Money is `NUMERIC`/`Decimal`,** never float.

## Quick start

```bash
git clone https://github.com/nishasingh-49/trade-recon-engine && cd trade-recon-engine
make up        # Postgres + API (:8000) + Airflow (:8080)
make seed      # writes synthetic CSVs to data/landing/
```
- API docs: http://localhost:8000/docs
- Airflow UI: http://localhost:8080 (standalone mode prints the admin password: `docker compose logs airflow | grep -i password`). Unpause and trigger `trade_reconciliation_daily`.
- Or skip Airflow and import [`postman/`](postman/trade-recon-engine.postman_collection.json) and run the folder end-to-end.

Local dev without Docker: `make install && cp .env.example .env && make run` (needs a local Postgres).

## API

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/api/v1/trades/ingest` | Idempotent batch ingest with row-level quarantine |
| GET | `/api/v1/trades` | List trades (`source`, `status`) |
| POST | `/api/v1/reconciliations` | Run a reconciliation between two sources |
| GET | `/api/v1/reconciliations[/{id}]` | Run history / detail |
| GET | `/api/v1/exceptions` | Queue, filter by `status` `severity` `type` `assignee` (ordered by SLA) |
| GET | `/api/v1/exceptions/{id}` | Detail with audit trail |
| POST | `/api/v1/exceptions/{id}/transition` | Move through the lifecycle |
| POST | `/api/v1/exceptions/{id}/assign` | Assign an analyst |
| GET | `/api/v1/metrics/summary` | Auto-match rate, open by severity, SLA breaches, mean time-to-resolve |

## Testing
`make test` runs the matching-engine unit tests (tolerance boundaries, determinism, ambiguity) and API integration tests (idempotent ingest, quarantine, workflow, late-arrival auto-resolution). `make bench` runs the engine against synthetic data with known ground truth. CI runs lint, tests, the benchmark and a Docker build.

## Benchmark
Synthetic data, 15% injected breaks incl. re-keyed trades and tolerance edge cases (engine only, single core; your numbers will differ):

    trades per side     : 100,000
    engine time         : 0.465s  (430,404 trades/s)
    auto-match rate     : 90.17%
    breaks raised       : 10,797
    classification acc. : 100.0000%  (100,000/100,000 vs ground truth)

## Measuring business impact
The engine records what you need to quantify "less manual work": auto-match rate per run, exceptions per run, time-to-resolve and SLA breaches (`/metrics/summary`). To claim a % reduction, capture the same measures from the manual process first and compare against them — the PRD ([G3](docs/PRD.md)) defines the method.

## Design decisions & trade-offs
- **Engine is pure functions** → deterministic, fast to test, reusable outside the API.
- **Never guess on ambiguity** → a wrong auto-match is worse than a flagged exception.
- **Sync SQLAlchemy** → simple and sufficient for batch workloads; reconciliation runs inline.
- **`create_all` on startup** → fine for a demo; adopt Alembic for production.

## Roadmap
Alembic migrations · async/background run queue · N-way matching · FX normalisation · auth/RBAC · analyst UI · Slack/PagerDuty alert hook (stub in the DAG).

## License
MIT © 2026 Nisha Singh

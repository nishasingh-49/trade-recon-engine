# PRD — Automated Trade Reconciliation & Exception Workflow Engine

| | |
|---|---|
| **Author** | Nisha Singh |
| **Status** | v1.0 shipped |
| **Last updated** | May 2026 |

## 1. Problem
Operations teams reconcile trades across several parties (internal books, brokers, custodians). Feeds arrive as files with inconsistent references and small rounding differences. Analysts compare them in spreadsheets, so most time goes to *finding* breaks rather than *fixing* them, and nothing tracks who owns a break or whether it breached its SLA.

## 2. Goals
| # | Goal | Success metric |
|---|------|----------------|
| G1 | Auto-match clean trades across parties | Auto-match rate of all ingested trades (`/metrics/summary → last_run.auto_match_rate`) |
| G2 | Classify every break precisely and rank by exposure | 100% classification accuracy vs. labelled synthetic ground truth, incl. tolerance-boundary cases (`make bench`) |
| G3 | Cut manual exception-handling effort | Median time-to-resolve and analyst touches per exception, **compared against a pre-automation baseline** |
| G4 | Ingest without silent data loss | Every received row is inserted, a known duplicate, or quarantined with a reason (`received = inserted + duplicates + rejected`) |
| G5 | Operate unattended | Daily Airflow run with retries; no manual file handling |

## 3. Non-goals (v1)
Real-time streaming matching, multi-currency FX normalisation, N-way (>2) single-pass matching, UI front-end, authentication/RBAC.

## 4. Users
- **Ops analyst** — works the exception queue, resolves or waives breaks.
- **Ops lead** — assigns, monitors SLA breaches, reviews the audit trail.
- **Data engineer** — owns pipelines, adds new counterparty feeds.

## 5. Functional requirements
| ID | Requirement |
|----|-------------|
| FR-1 | Ingest trades per source via API; rows validated individually (positive qty/price, 3-letter ccy, BUY/SELL, settle ≥ trade date, max precision) |
| FR-2 | Ingest is idempotent on `(source, trade_ref)`; invalid rows are quarantined with the reason |
| FR-3 | Matching: (1) shared reference, (2) economic key within tolerance, (3) residual pairing; 1-to-1, deterministic |
| FR-4 | Tolerances configurable; boundary inclusive (`|a−b| ≤ tol` matches) |
| FR-5 | Break types: QUANTITY, PRICE, SETTLE_DATE, ATTRIBUTE mismatch, MISSING_COUNTERPARTY |
| FR-6 | Severity from notional exposure (LOW <10k, MEDIUM <100k, HIGH ≥100k); attribute mismatches HIGH; missing ≥ MEDIUM |
| FR-7 | Exception lifecycle OPEN → IN_REVIEW → RESOLVED / WAIVED; terminal states require a note; illegal moves → 409 |
| FR-8 | Append-only audit event per state change and assignment |
| FR-9 | SLA due-date per severity; breached items surfaced in metrics |
| FR-10 | Late-arriving counterparty records auto-match and auto-resolve prior MISSING exceptions |
| FR-11 | Airflow DAG: discover → load → reconcile → report, with retries and chunked loads |

## 6. Non-functional requirements
Deterministic output for identical inputs · re-runs never duplicate exceptions · matching O(n) per pass · all money arithmetic in `Decimal`/`NUMERIC` (no floats) · containerised, one-command start.

## 7. Risks & mitigations
| Risk | Mitigation |
|------|------------|
| Fuzzy pass pairs the wrong trades | Strict key + tolerance; ambiguous buckets are never guessed — they become MISSING for human review |
| Float rounding at tolerance edges | `Decimal` everywhere; boundary unit tests and benchmark edge cases |
| Bad rows block a whole feed | Row-level validation + quarantine table |
| Duplicate file deliveries | Idempotent ingest + deterministic Airflow batch ids |

## 8. Milestones
M1 data model & ingest → M2 matching engine & tests → M3 exception workflow & audit → M4 Airflow pipelines → M5 Postman suite, CI, docs.

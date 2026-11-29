def row(ref, **kw):
    base = dict(trade_ref=ref, symbol="AAPL", side="BUY", quantity="100", price="150.00",
                currency="USD", trade_date="2026-05-04", settle_date="2026-05-06")
    return {**base, **kw}


def ingest(c, source, rows, batch="b1"):
    return c.post("/api/v1/trades/ingest", json={"source": source, "batch_id": batch, "trades": rows})


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_ingest_is_idempotent_and_quarantines_bad_rows(client):
    rows = [row("1"), row("2"), row("2"), row("3", quantity="0"), row("4", side="HOLD"),
            row("5", settle_date="2026-05-01"), row("6", price="abc")]
    r = ingest(client, "internal", rows).json()
    assert (r["received"], r["inserted"], r["duplicates"], r["rejected"]) == (7, 2, 1, 4)
    again = ingest(client, "INTERNAL", [row("1"), row("2")], "b2").json()
    assert (again["inserted"], again["duplicates"]) == (0, 2)
    assert len(client.get("/api/v1/trades").json()) == 2


def test_end_to_end_reconcile_and_workflow(client):
    ingest(client, "INTERNAL", [row("1"), row("2"), row("3")])
    ingest(client, "BROKER_A", [row("1"), row("2", price="151.00"), row("9", symbol="MSFT")])
    run = client.post("/api/v1/reconciliations", json={"source_a": "INTERNAL", "source_b": "BROKER_A"}).json()
    assert run["matched"] == 1 and run["exceptions_created"] == 3

    excs = client.get("/api/v1/exceptions", params={"status": "open"}).json()
    assert {e["type"] for e in excs} == {"PRICE_MISMATCH", "MISSING_COUNTERPARTY"}
    price = next(e for e in excs if e["type"] == "PRICE_MISMATCH")

    url = f"/api/v1/exceptions/{price['id']}/transition"
    assert client.post(url, json={"to_status": "RESOLVED", "actor": "ana"}).status_code == 422  # note required
    ok = client.post(url, json={"to_status": "resolved", "actor": "ana", "note": "broker re-confirmed"})
    assert ok.status_code == 200 and ok.json()["status"] == "RESOLVED"
    assert client.post(url, json={"to_status": "OPEN", "actor": "ana"}).status_code == 409  # terminal
    assert len(client.get(f"/api/v1/exceptions/{price['id']}").json()["events"]) == 1


def test_late_arrival_auto_resolves_missing_exception(client):
    ingest(client, "INTERNAL", [row("1")])
    ingest(client, "BROKER_A", [])
    client.post("/api/v1/reconciliations", json={"source_a": "INTERNAL", "source_b": "BROKER_A"})
    (missing,) = client.get("/api/v1/exceptions").json()
    assert missing["type"] == "MISSING_COUNTERPARTY"

    ingest(client, "BROKER_A", [row("1")], "late")
    client.post("/api/v1/reconciliations", json={"source_a": "INTERNAL", "source_b": "BROKER_A"})
    done = client.get(f"/api/v1/exceptions/{missing['id']}").json()
    assert done["status"] == "RESOLVED" and done["events"][-1]["actor"] == "system"


def test_rerun_does_not_duplicate_open_missing(client):
    ingest(client, "INTERNAL", [row("1")])
    for _ in range(3):
        client.post("/api/v1/reconciliations", json={"source_a": "INTERNAL", "source_b": "BROKER_A"})
    assert len(client.get("/api/v1/exceptions").json()) == 1


def test_assign_and_metrics(client):
    ingest(client, "INTERNAL", [row("1")])
    client.post("/api/v1/reconciliations", json={"source_a": "INTERNAL", "source_b": "BROKER_A"})
    (e,) = client.get("/api/v1/exceptions").json()
    a = client.post(f"/api/v1/exceptions/{e['id']}/assign", json={"assignee": "ana", "actor": "lead"}).json()
    assert a["assignee"] == "ana"
    m = client.get("/api/v1/metrics/summary").json()
    assert m["open_exceptions_by_severity"] == {"MEDIUM": 1} and m["last_run"]["matched"] == 0


def test_same_source_rejected(client):
    r = client.post("/api/v1/reconciliations", json={"source_a": "X", "source_b": "x"})
    assert r.status_code == 422

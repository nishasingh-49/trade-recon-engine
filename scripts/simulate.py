"""Synthetic trade generator + benchmark harness.

  python scripts/simulate.py csv   --n 5000            # write landing-zone CSVs for Airflow
  python scripts/simulate.py bench --n 100000          # measure throughput & classification accuracy
"""
from __future__ import annotations

import argparse
import csv
import pathlib
import random
import sys
import time
from datetime import date, timedelta
from decimal import Decimal

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from app.matching.engine import reconcile  # noqa: E402
from app.matching.types import Tolerances, TradeRecord  # noqa: E402

SYMBOLS = ["AAPL", "MSFT", "GOOG", "AMZN", "TSLA", "NVDA", "JPM", "GS", "XOM", "BAC"]
FIELDS = ["trade_ref", "symbol", "side", "quantity", "price", "currency", "trade_date", "settle_date"]
KINDS = ["QUANTITY_MISMATCH", "PRICE_MISMATCH", "SETTLE_DATE_MISMATCH", "MISSING_COUNTERPARTY",
         "REF_DRIFT", "TOL_EDGE_PASS", "TOL_EDGE_FAIL"]


def generate(n: int, seed: int = 42, break_rate: float = 0.15):
    """Return (internal_rows, external_rows, truth) where truth[ref] = expected outcome."""
    rng = random.Random(seed)
    internal, external, truth = [], [], {}
    for i in range(n):
        td = date(2026, 5, 1) + timedelta(days=rng.randint(0, 20))
        row = dict(trade_ref=f"T{i:09d}", symbol=rng.choice(SYMBOLS), side=rng.choice(["BUY", "SELL"]),
                   quantity=str(rng.randint(1, 500) * 100), price=str(Decimal(rng.randint(1000, 50000)) / 100),
                   currency="USD", trade_date=td.isoformat(), settle_date=(td + timedelta(days=2)).isoformat())
        internal.append(row)
        ext = dict(row)
        ref = row["trade_ref"]
        truth[ref] = "MATCH"
        if rng.random() < break_rate:
            kind = rng.choice(KINDS)
            if kind == "QUANTITY_MISMATCH":
                ext["quantity"] = str(Decimal(row["quantity"]) + 100)
                truth[ref] = kind
            elif kind == "PRICE_MISMATCH":
                ext["price"] = str(Decimal(row["price"]) + Decimal("0.05"))
                truth[ref] = kind
            elif kind == "SETTLE_DATE_MISMATCH":
                ext["settle_date"] = (td + timedelta(days=3)).isoformat()
                truth[ref] = kind
            elif kind == "MISSING_COUNTERPARTY":
                truth[ref] = kind
                continue
            elif kind == "REF_DRIFT":  # counterparty re-keys the trade; still the same economics
                ext["trade_ref"] = "BRK-" + ref
            elif kind == "TOL_EDGE_PASS":  # exactly at tolerance -> must match
                ext["price"] = str(Decimal(row["price"]) + Decimal("0.0001"))
            elif kind == "TOL_EDGE_FAIL":  # one tick over tolerance -> must break
                ext["price"] = str(Decimal(row["price"]) + Decimal("0.0002"))
                truth[ref] = "PRICE_MISMATCH"
        external.append(ext)
    return internal, external, truth


def _records(rows, source, start_id):
    return [TradeRecord(start_id + i, source, r["trade_ref"], r["symbol"], r["side"], Decimal(r["quantity"]),
                        Decimal(r["price"]), r["currency"], date.fromisoformat(r["trade_date"]),
                        date.fromisoformat(r["settle_date"])) for i, r in enumerate(rows)]


def cmd_csv(a):
    internal, external, _ = generate(a.n, a.seed)
    for src, rows in (("INTERNAL", internal), ("BROKER_A", external)):
        p = pathlib.Path(a.out) / src
        p.mkdir(parents=True, exist_ok=True)
        with open(p / f"{a.date}.csv", "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=FIELDS)
            w.writeheader()
            w.writerows(rows)
        print(f"wrote {len(rows):>7} rows -> {p / (a.date + '.csv')}")


def cmd_bench(a):
    internal, external, truth = generate(a.n, a.seed)
    ra, rb = _records(internal, "INTERNAL", 1), _records(external, "BROKER_A", a.n + 1)
    ref_of = {t.id: t.trade_ref for t in ra}
    t0 = time.perf_counter()
    res = reconcile(ra, rb, Tolerances(), source_a="INTERNAL", source_b="BROKER_A")
    dt = time.perf_counter() - t0

    got = {ref_of[m.a_id]: "MATCH" for m in res.matches}
    for b in res.breaks:
        if b.trade_id in ref_of:
            got.setdefault(ref_of[b.trade_id], b.type.value)
    ok = sum(got.get(ref) == exp for ref, exp in truth.items())
    print(f"trades per side     : {a.n:,}")
    print(f"engine time         : {dt:.3f}s  ({2 * a.n / dt:,.0f} trades/s)")
    print(f"auto-match rate     : {res.auto_match_rate:.2%}")
    print(f"breaks raised       : {len(res.breaks):,}")
    print(f"classification acc. : {ok / len(truth):.4%}  ({ok:,}/{len(truth):,} vs ground truth)")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    sp = p.add_subparsers(dest="cmd", required=True)
    for name, fn in (("csv", cmd_csv), ("bench", cmd_bench)):
        s = sp.add_parser(name)
        s.add_argument("--n", type=int, default=5000)
        s.add_argument("--seed", type=int, default=42)
        s.add_argument("--out", default="data/landing")
        s.add_argument("--date", default=date.today().isoformat())
        s.set_defaults(fn=fn)
    a = p.parse_args()
    a.fn(a)

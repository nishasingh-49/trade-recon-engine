"""Three-pass deterministic matching engine.

Pass 1  reference join     O(n)  both sides share a trade_ref -> compare fields
Pass 2  economic-key join  O(n)  (symbol, side, ccy, trade date) bucket, within tolerance
Pass 3  residual pairing   O(n)  lone leftover pair in a bucket -> field-level breaks,
                                 everything else -> MISSING_COUNTERPARTY

Pure functions over immutable records: deterministic, trivially unit-testable.
Tolerance boundaries are inclusive (|a-b| <= tol matches). All arithmetic is Decimal.
"""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Sequence

from .types import (
    Break,
    BreakType,
    Match,
    MatchType,
    ReconResult,
    Severity,
    Tolerances,
    TradeRecord,
)

HIGH_NOTIONAL = Decimal("100000")
MEDIUM_NOTIONAL = Decimal("10000")


def notional(t: TradeRecord) -> Decimal:
    return t.quantity * t.price


def severity_for(amount: Decimal, floor: Severity = Severity.LOW) -> Severity:
    if amount >= HIGH_NOTIONAL:
        s = Severity.HIGH
    elif amount >= MEDIUM_NOTIONAL:
        s = Severity.MEDIUM
    else:
        s = Severity.LOW
    return s if s.rank >= floor.rank else floor


def _key(t: TradeRecord) -> tuple:
    return (t.symbol, t.side, t.currency, t.trade_date)


def compare(a: TradeRecord, b: TradeRecord, tol: Tolerances) -> list[Break]:
    """Field-level comparison of a candidate pair. Empty list == clean match."""
    out: list[Break] = []
    exposure = abs(notional(a) - notional(b))

    if (a.symbol, a.side, a.currency) != (b.symbol, b.side, b.currency):
        out.append(Break(a.id, b.id, BreakType.ATTRIBUTE_MISMATCH, Severity.HIGH, {
            "a": [a.symbol, a.side, a.currency], "b": [b.symbol, b.side, b.currency]}))
    if abs(a.quantity - b.quantity) > tol.quantity:
        out.append(Break(a.id, b.id, BreakType.QUANTITY_MISMATCH, severity_for(exposure), {
            "a": str(a.quantity), "b": str(b.quantity),
            "diff": str(a.quantity - b.quantity), "exposure": str(exposure)}))
    if abs(a.price - b.price) > tol.price:
        out.append(Break(a.id, b.id, BreakType.PRICE_MISMATCH, severity_for(exposure), {
            "a": str(a.price), "b": str(b.price),
            "diff": str(a.price - b.price), "exposure": str(exposure)}))
    if a.settle_date != b.settle_date:
        out.append(Break(a.id, b.id, BreakType.SETTLE_DATE_MISMATCH, Severity.MEDIUM, {
            "a": a.settle_date.isoformat(), "b": b.settle_date.isoformat()}))
    return out


def _missing(t: TradeRecord, absent_in: str) -> Break:
    n = notional(t)
    return Break(t.id, None, BreakType.MISSING_COUNTERPARTY,
                 severity_for(n, floor=Severity.MEDIUM),
                 {"present_in": t.source, "missing_in": absent_in,
                  "trade_ref": t.trade_ref, "notional": str(n)})


def reconcile(
    side_a: Sequence[TradeRecord],
    side_b: Sequence[TradeRecord],
    tol: Tolerances | None = None,
    *,
    source_a: str = "A",
    source_b: str = "B",
) -> ReconResult:
    tol = tol or Tolerances()
    a_sorted = sorted(side_a, key=lambda t: t.id)
    b_sorted = sorted(side_b, key=lambda t: t.id)
    matches: list[Match] = []
    breaks: list[Break] = []
    taken_a: set[int] = set()
    taken_b: set[int] = set()

    # ---- Pass 1: shared reference ------------------------------------------------
    b_by_ref: dict[str, TradeRecord] = {}
    for b in b_sorted:
        b_by_ref.setdefault(b.trade_ref, b)
    for a in a_sorted:
        b = b_by_ref.get(a.trade_ref)
        if b is None or b.id in taken_b:
            continue
        taken_a.add(a.id)
        taken_b.add(b.id)
        diffs = compare(a, b, tol)
        if diffs:
            breaks.extend(diffs)
        else:
            matches.append(Match(a.id, b.id, MatchType.EXACT_REF))

    rem_a = [a for a in a_sorted if a.id not in taken_a]
    rem_b = [b for b in b_sorted if b.id not in taken_b]

    # ---- Pass 2: economic key within tolerance -----------------------------------
    pool: dict[tuple, list[TradeRecord]] = defaultdict(list)
    for b in rem_b:
        pool[_key(b)].append(b)
    for a in rem_a:
        best: tuple[Decimal, TradeRecord] | None = None
        for b in pool.get(_key(a), ()):
            if b.id in taken_b or compare(a, b, tol):
                continue
            d = abs(a.price - b.price)
            if best is None or d < best[0]:  # strict '<' keeps lowest id on ties
                best = (d, b)
        if best:
            taken_a.add(a.id)
            taken_b.add(best[1].id)
            matches.append(Match(a.id, best[1].id, MatchType.FUZZY))

    # ---- Pass 3: residual pairing, then missing ----------------------------------
    left_a: dict[tuple, list[TradeRecord]] = defaultdict(list)
    for a in rem_a:
        if a.id not in taken_a:
            left_a[_key(a)].append(a)
    for key, alist in left_a.items():
        blist = [b for b in pool.get(key, ()) if b.id not in taken_b]
        if len(alist) == 1 and len(blist) == 1:  # unambiguous -> report real breaks
            a, b = alist[0], blist[0]
            taken_a.add(a.id)
            taken_b.add(b.id)
            breaks.extend(compare(a, b, tol))

    breaks.extend(_missing(a, source_b) for a in rem_a if a.id not in taken_a)
    breaks.extend(_missing(b, source_a) for b in rem_b if b.id not in taken_b)

    return ReconResult(matches, breaks, len(a_sorted), len(b_sorted))

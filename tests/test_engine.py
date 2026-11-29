from datetime import date
from decimal import Decimal as D

from app.matching.engine import reconcile, severity_for
from app.matching.types import BreakType, MatchType, Severity, Tolerances, TradeRecord


def T(id, ref, qty="100", px="150.00", sym="AAPL", side="BUY", settle=date(2026, 5, 6), src="A"):
    return TradeRecord(id, src, ref, sym, side, D(qty), D(px), "USD", date(2026, 5, 4), settle)


def types(res):
    return sorted(b.type.value for b in res.breaks)


def test_exact_reference_match():
    res = reconcile([T(1, "X1")], [T(2, "X1", src="B")])
    assert [m.match_type for m in res.matches] == [MatchType.EXACT_REF]
    assert not res.breaks and res.auto_match_rate == 1.0


def test_fuzzy_match_when_reference_differs():
    res = reconcile([T(1, "X1")], [T(2, "BRK-X1", src="B")])
    assert [m.match_type for m in res.matches] == [MatchType.FUZZY]


def test_price_tolerance_boundary_is_inclusive():
    tol = Tolerances(price=D("0.0001"))
    assert reconcile([T(1, "X")], [T(2, "X", px="150.0001")], tol).matches
    over = reconcile([T(1, "X")], [T(2, "X", px="150.0002")], tol)
    assert not over.matches and types(over) == ["PRICE_MISMATCH"]


def test_quantity_mismatch_severity_scales_with_exposure():
    res = reconcile([T(1, "X", qty="1000")], [T(2, "X", qty="2000")])
    (b,) = res.breaks
    assert b.type is BreakType.QUANTITY_MISMATCH and b.severity is Severity.HIGH  # 150k exposure


def test_multiple_breaks_on_one_pair():
    res = reconcile([T(1, "X")], [T(2, "X", qty="101", px="151", settle=date(2026, 5, 7))])
    assert types(res) == ["PRICE_MISMATCH", "QUANTITY_MISMATCH", "SETTLE_DATE_MISMATCH"]


def test_side_flip_is_attribute_mismatch():
    res = reconcile([T(1, "X")], [T(2, "X", side="SELL")])
    assert types(res) == ["ATTRIBUTE_MISMATCH"]


def test_missing_both_directions():
    res = reconcile([T(1, "A1")], [T(2, "B1", sym="MSFT")], source_a="INT", source_b="BRK")
    assert types(res) == ["MISSING_COUNTERPARTY"] * 2
    assert {b.details["missing_in"] for b in res.breaks} == {"INT", "BRK"}


def test_residual_pair_reports_field_breaks_not_missing():
    # no shared ref, same bucket, quantity differs -> one QUANTITY break rather than 2 missing
    res = reconcile([T(1, "A1")], [T(2, "B1", qty="200")])
    assert types(res) == ["QUANTITY_MISMATCH"]


def test_ambiguous_bucket_does_not_guess():
    res = reconcile([T(1, "A1"), T(2, "A2")], [T(3, "B1", qty="5")])
    assert types(res) == ["MISSING_COUNTERPARTY"] * 3


def test_deterministic_and_one_to_one():
    a = [T(i, f"A{i}") for i in range(1, 4)]
    b = [T(i + 10, f"B{i}", src="B") for i in range(1, 4)]
    r1, r2 = reconcile(a, b), reconcile(list(reversed(a)), list(reversed(b)))
    assert r1.matches == r2.matches
    assert len({m.b_id for m in r1.matches}) == 3


def test_empty_inputs():
    res = reconcile([], [])
    assert res.matches == [] and res.breaks == [] and res.auto_match_rate == 1.0


def test_severity_thresholds():
    assert severity_for(D("99999.99")) is Severity.MEDIUM
    assert severity_for(D("100000")) is Severity.HIGH
    assert severity_for(D("1"), floor=Severity.MEDIUM) is Severity.MEDIUM

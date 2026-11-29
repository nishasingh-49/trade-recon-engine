"""Pure domain types for the matching engine (no DB / web dependencies)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Any


class Side(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class BreakType(str, Enum):
    QUANTITY_MISMATCH = "QUANTITY_MISMATCH"
    PRICE_MISMATCH = "PRICE_MISMATCH"
    SETTLE_DATE_MISMATCH = "SETTLE_DATE_MISMATCH"
    ATTRIBUTE_MISMATCH = "ATTRIBUTE_MISMATCH"
    MISSING_COUNTERPARTY = "MISSING_COUNTERPARTY"


class Severity(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"

    @property
    def rank(self) -> int:
        return {"LOW": 0, "MEDIUM": 1, "HIGH": 2}[self.value]


class MatchType(str, Enum):
    EXACT_REF = "EXACT_REF"  # joined on shared trade reference
    FUZZY = "FUZZY"  # joined on economic key within tolerance


@dataclass(frozen=True, slots=True)
class TradeRecord:
    id: int
    source: str
    trade_ref: str
    symbol: str
    side: str
    quantity: Decimal
    price: Decimal
    currency: str
    trade_date: date
    settle_date: date


@dataclass(frozen=True, slots=True)
class Tolerances:
    price: Decimal = Decimal("0.0001")
    quantity: Decimal = Decimal("0")


@dataclass(frozen=True, slots=True)
class Match:
    a_id: int
    b_id: int
    match_type: MatchType


@dataclass(frozen=True, slots=True)
class Break:
    trade_id: int
    counter_trade_id: int | None
    type: BreakType
    severity: Severity
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class ReconResult:
    matches: list[Match]
    breaks: list[Break]
    count_a: int
    count_b: int

    @property
    def auto_match_rate(self) -> float:
        total = self.count_a + self.count_b
        return round(2 * len(self.matches) / total, 4) if total else 1.0

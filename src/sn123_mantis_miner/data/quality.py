from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Literal, Sequence

from sn123_mantis_miner.data.aligner import CausalSnapshot
from sn123_mantis_miner.data.schemas import Candle, FundingRate

Severity = Literal["warning", "error"]


@dataclass(frozen=True)
class QualityIssue:
    severity: Severity
    code: str
    message: str
    symbol: str | None = None


@dataclass
class QualityReport:
    issues: list[QualityIssue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(issue.severity == "error" for issue in self.issues)

    @property
    def error_count(self) -> int:
        return sum(1 for issue in self.issues if issue.severity == "error")

    @property
    def warning_count(self) -> int:
        return sum(1 for issue in self.issues if issue.severity == "warning")

    def add(self, severity: Severity, code: str, message: str, *, symbol: str | None = None) -> None:
        self.issues.append(QualityIssue(severity=severity, code=code, message=message, symbol=symbol))

    def as_dict(self) -> dict[str, object]:
        return {
            "ok": self.ok,
            "error_count": self.error_count,
            "warning_count": self.warning_count,
            "issues": [issue.__dict__ for issue in self.issues],
        }


def detect_candle_gaps(candles: Sequence[Candle], *, expected_interval_ms: int) -> list[tuple[Candle, Candle, int]]:
    if expected_interval_ms <= 0:
        raise ValueError("expected_interval_ms must be positive")
    sorted_candles = sorted(candles, key=lambda c: c.close_time_ms)
    gaps: list[tuple[Candle, Candle, int]] = []
    for prev, cur in zip(sorted_candles, sorted_candles[1:]):
        delta = cur.close_time_ms - prev.close_time_ms
        if delta != expected_interval_ms:
            gaps.append((prev, cur, delta))
    return gaps


def assess_snapshot(
    snapshot: CausalSnapshot,
    *,
    max_candle_age_ms: int,
    max_funding_age_ms: int | None = None,
    require_all_candles: bool = True,
    require_all_funding: bool = False,
) -> QualityReport:
    report = QualityReport()

    if snapshot.has_future_leakage:
        report.add("error", "future_leakage", "snapshot contains data newer than as_of_ms")

    if require_all_candles:
        for symbol in snapshot.missing_candles:
            report.add("error", "missing_candle", "missing latest closed candle", symbol=symbol)
    else:
        for symbol in snapshot.missing_candles:
            report.add("warning", "missing_candle", "missing latest closed candle", symbol=symbol)

    if require_all_funding:
        for symbol in snapshot.missing_funding:
            report.add("error", "missing_funding", "missing latest funding observation", symbol=symbol)
    else:
        for symbol in snapshot.missing_funding:
            report.add("warning", "missing_funding", "missing latest funding observation", symbol=symbol)

    for symbol, candle in snapshot.candles.items():
        age = snapshot.as_of_ms - candle.close_time_ms
        if age < 0:
            report.add("error", "future_candle", "candle closes after as_of_ms", symbol=symbol)
        elif age > max_candle_age_ms:
            report.add(
                "warning",
                "stale_candle",
                f"latest candle is stale: age_ms={age}",
                symbol=symbol,
            )

    if max_funding_age_ms is not None:
        for symbol, rate in snapshot.funding_rates.items():
            age = snapshot.as_of_ms - rate.funding_time_ms
            if age < 0:
                report.add("error", "future_funding", "funding observation after as_of_ms", symbol=symbol)
            elif age > max_funding_age_ms:
                report.add(
                    "warning",
                    "stale_funding",
                    f"latest funding is stale: age_ms={age}",
                    symbol=symbol,
                )

    return report


def summarize_availability(*, candles: Iterable[Candle] = (), funding_rates: Iterable[FundingRate] = ()) -> dict[str, object]:
    candle_rows = list(candles)
    funding_rows = list(funding_rates)
    return {
        "candle_count": len(candle_rows),
        "funding_count": len(funding_rows),
        "candle_symbols": sorted({c.symbol for c in candle_rows}),
        "funding_symbols": sorted({f.symbol for f in funding_rows}),
        "min_candle_close_time_ms": min((c.close_time_ms for c in candle_rows), default=None),
        "max_candle_close_time_ms": max((c.close_time_ms for c in candle_rows), default=None),
        "min_funding_time_ms": min((f.funding_time_ms for f in funding_rows), default=None),
        "max_funding_time_ms": max((f.funding_time_ms for f in funding_rows), default=None),
    }

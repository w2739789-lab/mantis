from __future__ import annotations

import csv
import math
from pathlib import Path
from typing import Iterable, Optional, Protocol, Sequence

from sn123_mantis_miner.data.schemas import FundingRate, MS_PER_HOUR, normalize_symbol


class FundingRateSource(Protocol):
    def load_funding_rates(self, *, symbols: Optional[Sequence[str]] = None) -> list[FundingRate]:
        ...


class CsvFundingRateSource:
    """Load funding-rate observations from CSV.

    Accepted columns include symbol, funding_time_ms/timestamp_ms/timestamp,
    funding_rate, optional mark_price, optional source.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def load_funding_rates(self, *, symbols: Optional[Sequence[str]] = None) -> list[FundingRate]:
        wanted = None if symbols is None else {normalize_symbol(symbol) for symbol in symbols}
        rates: list[FundingRate] = []
        with self.path.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                if wanted is not None and normalize_symbol(str(row.get("symbol", ""))) not in wanted:
                    continue
                rates.append(FundingRate.from_mapping(row))
        rates.sort(key=lambda r: (r.symbol, r.funding_time_ms))
        return rates


class InMemoryFundingRateSource:
    def __init__(self, rates: Iterable[FundingRate]) -> None:
        self.rates = list(rates)

    def load_funding_rates(self, *, symbols: Optional[Sequence[str]] = None) -> list[FundingRate]:
        wanted = None if symbols is None else {normalize_symbol(symbol) for symbol in symbols}
        out = [r for r in self.rates if wanted is None or r.symbol in wanted]
        return sorted(out, key=lambda r: (r.symbol, r.funding_time_ms))


class SyntheticFundingRateSource:
    """Deterministic offline funding source for Stage 5/6 tests and demos."""

    def __init__(
        self,
        *,
        symbols: Sequence[str],
        start_ms: int,
        periods: int,
        interval_ms: int = 8 * MS_PER_HOUR,
        source: str = "synthetic",
    ) -> None:
        self.symbols = [normalize_symbol(s) for s in symbols]
        self.start_ms = int(start_ms)
        self.periods = int(periods)
        self.interval_ms = int(interval_ms)
        self.source = source
        if self.periods <= 0:
            raise ValueError("periods must be positive")

    def load_funding_rates(self, *, symbols: Optional[Sequence[str]] = None) -> list[FundingRate]:
        wanted = set(self.symbols) if symbols is None else {normalize_symbol(s) for s in symbols}
        rates: list[FundingRate] = []
        for symbol_index, symbol in enumerate(self.symbols):
            if symbol not in wanted:
                continue
            for i in range(self.periods):
                t = self.start_ms + i * self.interval_ms
                rate = 0.0001 * math.sin(i * 0.73 + symbol_index * 0.41) + 0.00002 * (symbol_index - 2)
                mark_price = 100.0 + 10.0 * symbol_index + 0.5 * i
                rates.append(
                    FundingRate(
                        symbol=symbol,
                        funding_time_ms=t,
                        funding_rate=rate,
                        mark_price=mark_price,
                        source=self.source,
                    )
                )
        return rates

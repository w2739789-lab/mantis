from __future__ import annotations

import csv
import math
from pathlib import Path
from typing import Iterable, Optional, Protocol, Sequence

from sn123_mantis_miner.data.schemas import Candle, MS_PER_MINUTE, normalize_symbol


class CandleSource(Protocol):
    def load_candles(self, *, symbols: Optional[Sequence[str]] = None) -> list[Candle]:
        ...


class CsvCandleSource:
    """Load closed candles from a CSV file.

    Accepted columns include:
    symbol, open_time_ms/timestamp_ms/timestamp, optional close_time_ms,
    optional interval_ms, open, high, low, close, volume.
    """

    def __init__(self, path: str | Path, *, default_interval_ms: int = MS_PER_MINUTE) -> None:
        self.path = Path(path)
        self.default_interval_ms = int(default_interval_ms)

    def load_candles(self, *, symbols: Optional[Sequence[str]] = None) -> list[Candle]:
        wanted = None if symbols is None else {normalize_symbol(symbol) for symbol in symbols}
        candles: list[Candle] = []
        with self.path.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                if wanted is not None and normalize_symbol(str(row.get("symbol", ""))) not in wanted:
                    continue
                candles.append(Candle.from_mapping(row, default_interval_ms=self.default_interval_ms))
        candles.sort(key=lambda c: (c.symbol, c.interval_ms, c.close_time_ms))
        return candles


class InMemoryCandleSource:
    def __init__(self, candles: Iterable[Candle]) -> None:
        self.candles = list(candles)

    def load_candles(self, *, symbols: Optional[Sequence[str]] = None) -> list[Candle]:
        wanted = None if symbols is None else {normalize_symbol(symbol) for symbol in symbols}
        out = [c for c in self.candles if wanted is None or c.symbol in wanted]
        return sorted(out, key=lambda c: (c.symbol, c.interval_ms, c.close_time_ms))


class SyntheticCandleSource:
    """Deterministic offline candle source for tests and dry runs.

    This source is intentionally not an alpha model.  It lets Stage 5/6 exercise
    cache/alignment/missing-data behavior without relying on exchange APIs.
    """

    def __init__(
        self,
        *,
        symbols: Sequence[str],
        start_ms: int,
        periods: int,
        interval_ms: int = MS_PER_MINUTE,
        source: str = "synthetic",
    ) -> None:
        self.symbols = [normalize_symbol(s) for s in symbols]
        self.start_ms = int(start_ms)
        self.periods = int(periods)
        self.interval_ms = int(interval_ms)
        self.source = source
        if self.periods <= 0:
            raise ValueError("periods must be positive")

    def load_candles(self, *, symbols: Optional[Sequence[str]] = None) -> list[Candle]:
        wanted = set(self.symbols) if symbols is None else {normalize_symbol(s) for s in symbols}
        candles: list[Candle] = []
        for symbol_index, symbol in enumerate(self.symbols):
            if symbol not in wanted:
                continue
            base = 100.0 + 11.0 * symbol_index
            last_close = base
            for i in range(self.periods):
                open_time = self.start_ms + i * self.interval_ms
                close_time = open_time + self.interval_ms
                drift = 0.0004 * (symbol_index + 1)
                wave = 0.004 * math.sin((i + 1) * 0.37 + symbol_index)
                close = max(0.01, last_close * (1.0 + drift + wave))
                open_ = last_close
                high = max(open_, close) * (1.0 + 0.0015 + 0.0002 * (symbol_index % 3))
                low = min(open_, close) * (1.0 - 0.0015 - 0.0001 * (i % 4))
                volume = 1_000.0 + 17.0 * i + 101.0 * (symbol_index + 1)
                candles.append(
                    Candle(
                        symbol=symbol,
                        interval_ms=self.interval_ms,
                        open_time_ms=open_time,
                        close_time_ms=close_time,
                        open=open_,
                        high=high,
                        low=low,
                        close=close,
                        volume=volume,
                        source=self.source,
                    )
                )
                last_close = close
        return candles

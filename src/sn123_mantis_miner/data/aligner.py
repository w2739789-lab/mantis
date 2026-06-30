from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Mapping, Optional, Sequence

from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.schemas import Candle, FundingRate, normalize_symbol


class AlignmentError(RuntimeError):
    pass


@dataclass(frozen=True)
class CausalSnapshot:
    as_of_ms: int
    interval_ms: int
    candles: Mapping[str, Candle]
    funding_rates: Mapping[str, FundingRate]
    missing_candles: tuple[str, ...]
    missing_funding: tuple[str, ...]

    @property
    def max_source_time_ms(self) -> Optional[int]:
        times = [c.close_time_ms for c in self.candles.values()]
        times.extend(r.funding_time_ms for r in self.funding_rates.values())
        return max(times) if times else None

    @property
    def has_future_leakage(self) -> bool:
        return any(c.close_time_ms > self.as_of_ms for c in self.candles.values()) or any(
            r.funding_time_ms > self.as_of_ms for r in self.funding_rates.values()
        )

    def require_no_future_leakage(self) -> None:
        if self.has_future_leakage:
            raise AlignmentError("snapshot contains data after as_of_ms")


@dataclass(frozen=True)
class ReturnFeature:
    symbol: str
    periods: int
    start_close_time_ms: int
    end_close_time_ms: int
    start_close: float
    end_close: float
    simple_return: float
    log_return: float


class CausalDataAligner:
    """Build causally safe snapshots/features from the local cache."""

    def __init__(self, cache: CausalDataCache) -> None:
        self.cache = cache

    def snapshot(
        self,
        *,
        as_of_ms: int,
        candle_symbols: Sequence[str],
        interval_ms: int,
        funding_symbols: Sequence[str] = (),
    ) -> CausalSnapshot:
        candles: dict[str, Candle] = {}
        missing_candles: list[str] = []
        for symbol in candle_symbols:
            norm = normalize_symbol(symbol)
            candle = self.cache.latest_closed_candle(norm, interval_ms=interval_ms, as_of_ms=as_of_ms)
            if candle is None:
                missing_candles.append(norm)
            else:
                candles[norm] = candle

        funding_rates: dict[str, FundingRate] = {}
        missing_funding: list[str] = []
        for symbol in funding_symbols:
            norm = normalize_symbol(symbol)
            rate = self.cache.latest_funding_rate(norm, as_of_ms=as_of_ms)
            if rate is None:
                missing_funding.append(norm)
            else:
                funding_rates[norm] = rate

        snapshot = CausalSnapshot(
            as_of_ms=int(as_of_ms),
            interval_ms=int(interval_ms),
            candles=candles,
            funding_rates=funding_rates,
            missing_candles=tuple(sorted(missing_candles)),
            missing_funding=tuple(sorted(missing_funding)),
        )
        snapshot.require_no_future_leakage()
        return snapshot

    def trailing_candles(
        self,
        symbol: str,
        *,
        as_of_ms: int,
        interval_ms: int,
        lookback: int,
    ) -> list[Candle]:
        if lookback <= 0:
            raise ValueError("lookback must be positive")
        candles = self.cache.candles_until(symbol, interval_ms=interval_ms, as_of_ms=as_of_ms, limit=lookback)
        if any(c.close_time_ms > as_of_ms for c in candles):
            raise AlignmentError("trailing_candles leaked a future candle")
        return candles

    def trailing_return(
        self,
        symbol: str,
        *,
        as_of_ms: int,
        interval_ms: int,
        periods: int,
    ) -> Optional[ReturnFeature]:
        if periods <= 0:
            raise ValueError("periods must be positive")
        candles = self.trailing_candles(symbol, as_of_ms=as_of_ms, interval_ms=interval_ms, lookback=periods + 1)
        if len(candles) < periods + 1:
            return None
        start = candles[0]
        end = candles[-1]
        simple_return = (end.close / start.close) - 1.0
        return ReturnFeature(
            symbol=end.symbol,
            periods=periods,
            start_close_time_ms=start.close_time_ms,
            end_close_time_ms=end.close_time_ms,
            start_close=start.close,
            end_close=end.close,
            simple_return=simple_return,
            log_return=math.log(end.close / start.close),
        )

    def cross_sectional_returns(
        self,
        symbols: Iterable[str],
        *,
        as_of_ms: int,
        interval_ms: int,
        periods: int,
    ) -> dict[str, ReturnFeature]:
        out: dict[str, ReturnFeature] = {}
        for symbol in symbols:
            feature = self.trailing_return(symbol, as_of_ms=as_of_ms, interval_ms=interval_ms, periods=periods)
            if feature is not None:
                out[feature.symbol] = feature
        return out

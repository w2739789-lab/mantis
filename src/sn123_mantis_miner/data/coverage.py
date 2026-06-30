from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Iterable, Mapping, Sequence

from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.schemas import MS_PER_MINUTE, normalize_symbol
from sn123_mantis_miner.data.symbols import ExchangeSymbolMapper
from sn123_mantis_miner.features.market_features import required_funding_symbols, required_market_symbols


@dataclass(frozen=True)
class AssetCoverage:
    symbol: str
    remote_symbol: str | None
    candle_count: int
    has_candles: bool
    last_close_time_ms: int | None
    candle_age_ms: int | None
    candle_stale: bool
    funding_count: int
    has_funding: bool
    last_funding_time_ms: int | None
    funding_age_ms: int | None
    funding_stale: bool
    requires_market: bool = True
    requires_funding: bool = False
    unsupported_remote: bool = False

    @property
    def market_ok(self) -> bool:
        return (not self.requires_market) or (self.has_candles and not self.candle_stale)

    @property
    def funding_ok(self) -> bool:
        return (not self.requires_funding) or (self.has_funding and not self.funding_stale)

    @property
    def ok(self) -> bool:
        return self.market_ok and self.funding_ok

    def to_dict(self) -> dict[str, object]:
        return {
            "symbol": self.symbol,
            "remote_symbol": self.remote_symbol,
            "candle_count": self.candle_count,
            "has_candles": self.has_candles,
            "last_close_time_ms": self.last_close_time_ms,
            "candle_age_ms": self.candle_age_ms,
            "candle_stale": self.candle_stale,
            "funding_count": self.funding_count,
            "has_funding": self.has_funding,
            "last_funding_time_ms": self.last_funding_time_ms,
            "funding_age_ms": self.funding_age_ms,
            "funding_stale": self.funding_stale,
            "requires_market": self.requires_market,
            "requires_funding": self.requires_funding,
            "unsupported_remote": self.unsupported_remote,
            "market_ok": self.market_ok,
            "funding_ok": self.funding_ok,
            "ok": self.ok,
        }


@dataclass(frozen=True)
class DataCoverageReport:
    ok: bool
    as_of_ms: int
    interval_ms: int
    market_coverage: float
    funding_coverage: float
    mapped_remote_coverage: float
    row_counts: dict[str, int]
    stale_market_symbols: tuple[str, ...] = field(default_factory=tuple)
    stale_funding_symbols: tuple[str, ...] = field(default_factory=tuple)
    missing_market_symbols: tuple[str, ...] = field(default_factory=tuple)
    missing_funding_symbols: tuple[str, ...] = field(default_factory=tuple)
    unsupported_remote_symbols: tuple[str, ...] = field(default_factory=tuple)
    assets: tuple[AssetCoverage, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, object]:
        return {
            "ok": self.ok,
            "as_of_ms": self.as_of_ms,
            "interval_ms": self.interval_ms,
            "market_coverage": self.market_coverage,
            "funding_coverage": self.funding_coverage,
            "mapped_remote_coverage": self.mapped_remote_coverage,
            "row_counts": self.row_counts,
            "stale_market_symbols": list(self.stale_market_symbols),
            "stale_funding_symbols": list(self.stale_funding_symbols),
            "missing_market_symbols": list(self.missing_market_symbols),
            "missing_funding_symbols": list(self.missing_funding_symbols),
            "unsupported_remote_symbols": list(self.unsupported_remote_symbols),
            "assets": [asset.to_dict() for asset in self.assets],
        }


def _coverage(n_ok: int, n_total: int) -> float:
    return 1.0 if n_total <= 0 else n_ok / n_total


def build_data_coverage_report(
    cache: CausalDataCache,
    *,
    as_of_ms: int | None = None,
    interval_ms: int = MS_PER_MINUTE,
    market_symbols: Sequence[str] | None = None,
    funding_symbols: Sequence[str] | None = None,
    max_candle_age_ms: int = 180_000,
    max_funding_age_ms: int = 86_400_000,
    mapper: ExchangeSymbolMapper | None = None,
) -> DataCoverageReport:
    """Return a live-data coverage report for required MANTIS symbols.

    This is a Stage 10 production diagnostic, not a model input.  It makes
    missing/stale/mis-mapped symbols explicit before alpha lanes are promoted.
    """
    if as_of_ms is None:
        as_of_ms = int(time.time() * 1000)
    as_of_ms = int(as_of_ms)
    interval_ms = int(interval_ms)
    mapper = mapper or ExchangeSymbolMapper.from_env()
    required_market = {normalize_symbol(s) for s in (market_symbols or required_market_symbols())}
    required_funding = {normalize_symbol(s) for s in (funding_symbols or required_funding_symbols())}
    all_symbols = sorted(required_market | required_funding)

    assets: list[AssetCoverage] = []
    for symbol in all_symbols:
        candles = cache.candles_until(symbol, interval_ms=interval_ms, as_of_ms=as_of_ms)
        rates = cache.funding_until(symbol, as_of_ms=as_of_ms)
        last_candle = candles[-1] if candles else None
        last_rate = rates[-1] if rates else None
        candle_age = None if last_candle is None else as_of_ms - last_candle.close_time_ms
        funding_age = None if last_rate is None else as_of_ms - last_rate.funding_time_ms
        remote = mapper.remote_symbol(symbol)
        assets.append(
            AssetCoverage(
                symbol=symbol,
                remote_symbol=remote,
                candle_count=len(candles),
                has_candles=last_candle is not None,
                last_close_time_ms=None if last_candle is None else last_candle.close_time_ms,
                candle_age_ms=candle_age,
                candle_stale=False if candle_age is None else candle_age > max_candle_age_ms,
                funding_count=len(rates),
                has_funding=last_rate is not None,
                last_funding_time_ms=None if last_rate is None else last_rate.funding_time_ms,
                funding_age_ms=funding_age,
                funding_stale=False if funding_age is None else funding_age > max_funding_age_ms,
                requires_market=symbol in required_market,
                requires_funding=symbol in required_funding,
                unsupported_remote=remote is None,
            )
        )

    missing_market = tuple(sorted(a.symbol for a in assets if a.requires_market and not a.has_candles))
    missing_funding = tuple(sorted(a.symbol for a in assets if a.requires_funding and not a.has_funding))
    stale_market = tuple(sorted(a.symbol for a in assets if a.requires_market and a.has_candles and a.candle_stale))
    stale_funding = tuple(sorted(a.symbol for a in assets if a.requires_funding and a.has_funding and a.funding_stale))
    unsupported = tuple(sorted(a.symbol for a in assets if a.unsupported_remote))
    market_total = sum(1 for a in assets if a.requires_market)
    funding_total = sum(1 for a in assets if a.requires_funding)
    market_ok = sum(1 for a in assets if a.requires_market and a.market_ok)
    funding_ok = sum(1 for a in assets if a.requires_funding and a.funding_ok)
    mapped_total = len(assets)
    mapped_ok = sum(1 for a in assets if not a.unsupported_remote)
    ok = not missing_market and not missing_funding and not stale_market and not stale_funding
    return DataCoverageReport(
        ok=ok,
        as_of_ms=as_of_ms,
        interval_ms=interval_ms,
        market_coverage=_coverage(market_ok, market_total),
        funding_coverage=_coverage(funding_ok, funding_total),
        mapped_remote_coverage=_coverage(mapped_ok, mapped_total),
        row_counts=cache.row_counts(),
        stale_market_symbols=stale_market,
        stale_funding_symbols=stale_funding,
        missing_market_symbols=missing_market,
        missing_funding_symbols=missing_funding,
        unsupported_remote_symbols=unsupported,
        assets=tuple(assets),
    )

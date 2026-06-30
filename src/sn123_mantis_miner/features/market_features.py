from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Iterable, Mapping, Sequence

from sn123_mantis_miner.data.aligner import CausalDataAligner
from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.schemas import Candle, normalize_symbol
from sn123_mantis_miner.mantis_public import config


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, float(value)))


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def std(values: Sequence[float]) -> float:
    if len(values) < 2:
        return 0.0
    mu = mean(values)
    return math.sqrt(sum((v - mu) ** 2 for v in values) / len(values))


def _tanh_scaled(value: float, scale: float) -> float:
    if scale <= 0:
        raise ValueError("scale must be positive")
    return math.tanh(float(value) / scale)


def _safe_return(start: float, end: float) -> float:
    if start <= 0 or end <= 0:
        return 0.0
    return (end / start) - 1.0


def _log_return(start: float, end: float) -> float:
    if start <= 0 or end <= 0:
        return 0.0
    return math.log(end / start)


def _return_over(candles: Sequence[Candle], periods: int) -> float:
    if periods <= 0 or len(candles) < periods + 1:
        return 0.0
    return _safe_return(candles[-periods - 1].close, candles[-1].close)


def _log_returns(candles: Sequence[Candle]) -> list[float]:
    return [_log_return(prev.close, cur.close) for prev, cur in zip(candles, candles[1:])]


def _range_position(candles: Sequence[Candle]) -> float:
    if not candles:
        return 0.0
    high = max(c.high for c in candles)
    low = min(c.low for c in candles)
    if high <= low:
        return 0.0
    raw = ((candles[-1].close - low) / (high - low)) * 2.0 - 1.0
    return clamp(raw, -1.0, 1.0)


def _volume_pressure(candles: Sequence[Candle], window: int = 20) -> float:
    if len(candles) < 2:
        return 0.0
    hist = candles[-window:]
    avg = mean([c.volume for c in hist[:-1]]) if len(hist) > 1 else candles[-1].volume
    if avg <= 0:
        return 0.0
    return clamp((candles[-1].volume / avg) - 1.0, -3.0, 3.0)


@dataclass(frozen=True)
class SymbolMarketFeatures:
    """Causal features for one market symbol at one as_of timestamp.

    Every value is computed from candles with close_time_ms <= as_of_ms.  Missing
    history is represented by zeros instead of forward-filled future values.
    """

    symbol: str
    as_of_ms: int
    interval_ms: int
    has_market: bool
    candle_count: int
    last_close_time_ms: int | None = None
    last_close: float | None = None
    age_ms: int | None = None
    return_1: float = 0.0
    return_5: float = 0.0
    return_15: float = 0.0
    return_60: float = 0.0
    realized_vol_20: float = 0.0
    realized_vol_60: float = 0.0
    range_position_20: float = 0.0
    range_position_60: float = 0.0
    candle_range_pct: float = 0.0
    volume_pressure_20: float = 0.0
    trend_score: float = 0.0
    reversal_score: float = 0.0
    volatility_score: float = 0.0
    breakout_score: float = 0.0
    liquidity_score: float = 0.0

    @classmethod
    def missing(cls, symbol: str, *, as_of_ms: int, interval_ms: int) -> "SymbolMarketFeatures":
        return cls(
            symbol=normalize_symbol(symbol),
            as_of_ms=int(as_of_ms),
            interval_ms=int(interval_ms),
            has_market=False,
            candle_count=0,
        )


@dataclass(frozen=True)
class FundingSignalFeatures:
    """Causal funding-rate features for one symbol."""

    symbol: str
    as_of_ms: int
    has_funding: bool
    observation_count: int
    funding_time_ms: int | None = None
    age_ms: int | None = None
    funding_rate: float = 0.0
    funding_change_3: float = 0.0
    funding_z_12: float = 0.0
    funding_level_score: float = 0.0
    funding_change_score: float = 0.0
    funding_mean_reversion_score: float = 0.0

    @classmethod
    def missing(cls, symbol: str, *, as_of_ms: int) -> "FundingSignalFeatures":
        return cls(
            symbol=normalize_symbol(symbol),
            as_of_ms=int(as_of_ms),
            has_funding=False,
            observation_count=0,
        )


@dataclass(frozen=True)
class DataFeatureBundle:
    """All causal features available to Stage 6 model modules."""

    as_of_ms: int
    interval_ms: int
    market: Mapping[str, SymbolMarketFeatures]
    funding: Mapping[str, FundingSignalFeatures]
    missing_market: tuple[str, ...] = field(default_factory=tuple)
    missing_funding: tuple[str, ...] = field(default_factory=tuple)

    @property
    def market_coverage(self) -> float:
        total = len(self.market) + len(self.missing_market)
        return 1.0 if total == 0 else len(self.market) / total

    @property
    def funding_coverage(self) -> float:
        total = len(self.funding) + len(self.missing_funding)
        return 1.0 if total == 0 else len(self.funding) / total

    @property
    def has_any_market(self) -> bool:
        return any(feature.has_market for feature in self.market.values())

    @property
    def has_any_funding(self) -> bool:
        return any(feature.has_funding for feature in self.funding.values())

    def market_feature(self, symbol: str) -> SymbolMarketFeatures | None:
        return self.market.get(normalize_symbol(symbol))

    def funding_feature(self, symbol: str) -> FundingSignalFeatures | None:
        return self.funding.get(normalize_symbol(symbol))

    def require_no_future_leakage(self) -> None:
        for feature in self.market.values():
            if feature.last_close_time_ms is not None and feature.last_close_time_ms > self.as_of_ms:
                raise AssertionError(f"future market feature for {feature.symbol}")
        for feature in self.funding.values():
            if feature.funding_time_ms is not None and feature.funding_time_ms > self.as_of_ms:
                raise AssertionError(f"future funding feature for {feature.symbol}")

    def to_summary(self) -> dict[str, object]:
        return {
            "as_of_ms": self.as_of_ms,
            "interval_ms": self.interval_ms,
            "market_symbols": sorted(self.market.keys()),
            "funding_symbols": sorted(self.funding.keys()),
            "missing_market": list(self.missing_market),
            "missing_funding": list(self.missing_funding),
            "market_coverage": self.market_coverage,
            "funding_coverage": self.funding_coverage,
        }


def required_market_symbols() -> list[str]:
    """Return every symbol Stage 6 models may read from the candle cache."""
    symbols: set[str] = set()
    for spec in config.CHALLENGES:
        ticker = str(spec["ticker"])
        loss_func = str(spec.get("loss_func", ""))
        assets = spec.get("assets") or []
        if assets:
            symbols.update(normalize_symbol(asset) for asset in assets)
        elif loss_func == "lbfgs":
            symbols.add("BTC" if ticker.startswith("BTC") else "ETH")
        elif loss_func == "hitfirst":
            symbols.add("ETH")
        else:
            symbols.add(normalize_symbol(ticker))
    return sorted(symbols)


def required_funding_symbols() -> list[str]:
    """Return symbols Stage 6 funding-aware models may read from funding cache."""
    symbols: set[str] = set()
    for spec in config.CHALLENGES:
        if spec.get("loss_func") in {"funding_xsec", "trade_mix", "range_breakout_multi", "xsec_rank"}:
            symbols.update(normalize_symbol(asset) for asset in (spec.get("assets") or []))
    return sorted(symbols)


def build_symbol_market_features(
    symbol: str,
    candles: Sequence[Candle],
    *,
    as_of_ms: int,
    interval_ms: int,
) -> SymbolMarketFeatures:
    symbol = normalize_symbol(symbol)
    candles = [c for c in sorted(candles, key=lambda c: c.close_time_ms) if c.close_time_ms <= as_of_ms]
    if not candles:
        return SymbolMarketFeatures.missing(symbol, as_of_ms=as_of_ms, interval_ms=interval_ms)

    last = candles[-1]
    one_period_rets = _log_returns(candles[-61:])
    vol20 = std(one_period_rets[-20:]) if len(one_period_rets) >= 2 else 0.0
    vol60 = std(one_period_rets[-60:]) if len(one_period_rets) >= 2 else vol20
    r1 = _return_over(candles, 1)
    r5 = _return_over(candles, 5)
    r15 = _return_over(candles, 15)
    r60 = _return_over(candles, 60)
    range20 = _range_position(candles[-20:])
    range60 = _range_position(candles[-60:])
    candle_range_pct = (last.high - last.low) / last.close if last.close > 0 else 0.0
    volume_pressure = _volume_pressure(candles, window=20)

    # Scores are bounded feature summaries, not predictions.  The scales are
    # deliberately conservative and work for both crypto and lower-vol FX/metals
    # if those candle series are imported.
    trend_score = clamp(
        0.55 * _tanh_scaled(r5, 0.012)
        + 0.35 * _tanh_scaled(r15, 0.025)
        + 0.10 * _tanh_scaled(r60, 0.055),
        -1.0,
        1.0,
    )
    reversal_score = clamp(-_tanh_scaled(r1, 0.006), -1.0, 1.0)
    volatility_score = clamp(vol20 / 0.012, 0.0, 3.0)
    breakout_score = clamp(0.65 * range20 + 0.25 * _tanh_scaled(volume_pressure, 0.75) + 0.10 * trend_score, -1.0, 1.0)
    liquidity_score = clamp(_tanh_scaled(volume_pressure, 0.75), -1.0, 1.0)

    return SymbolMarketFeatures(
        symbol=symbol,
        as_of_ms=int(as_of_ms),
        interval_ms=int(interval_ms),
        has_market=True,
        candle_count=len(candles),
        last_close_time_ms=last.close_time_ms,
        last_close=last.close,
        age_ms=int(as_of_ms) - last.close_time_ms,
        return_1=r1,
        return_5=r5,
        return_15=r15,
        return_60=r60,
        realized_vol_20=vol20,
        realized_vol_60=vol60,
        range_position_20=range20,
        range_position_60=range60,
        candle_range_pct=candle_range_pct,
        volume_pressure_20=volume_pressure,
        trend_score=trend_score,
        reversal_score=reversal_score,
        volatility_score=volatility_score,
        breakout_score=breakout_score,
        liquidity_score=liquidity_score,
    )


def build_funding_signal_features(symbol: str, rates, *, as_of_ms: int) -> FundingSignalFeatures:
    symbol = normalize_symbol(symbol)
    rates = [r for r in sorted(rates, key=lambda r: r.funding_time_ms) if r.funding_time_ms <= as_of_ms]
    if not rates:
        return FundingSignalFeatures.missing(symbol, as_of_ms=as_of_ms)
    last = rates[-1]
    values = [r.funding_rate for r in rates[-12:]]
    mu = mean(values)
    sigma = std(values)
    z = 0.0 if sigma <= 1e-12 else (last.funding_rate - mu) / sigma
    change3 = last.funding_rate - rates[-4].funding_rate if len(rates) >= 4 else 0.0
    level_score = clamp(_tanh_scaled(last.funding_rate, 0.00035), -1.0, 1.0)
    change_score = clamp(_tanh_scaled(change3, 0.00020), -1.0, 1.0)
    mean_reversion = clamp(-_tanh_scaled(z, 1.50), -1.0, 1.0)
    return FundingSignalFeatures(
        symbol=symbol,
        as_of_ms=int(as_of_ms),
        has_funding=True,
        observation_count=len(rates),
        funding_time_ms=last.funding_time_ms,
        age_ms=int(as_of_ms) - last.funding_time_ms,
        funding_rate=last.funding_rate,
        funding_change_3=change3,
        funding_z_12=z,
        funding_level_score=level_score,
        funding_change_score=change_score,
        funding_mean_reversion_score=mean_reversion,
    )


def build_feature_bundle(
    cache: CausalDataCache,
    *,
    as_of_ms: int,
    interval_ms: int,
    market_symbols: Iterable[str] | None = None,
    funding_symbols: Iterable[str] | None = None,
    market_lookback: int = 96,
    funding_lookback: int = 16,
) -> DataFeatureBundle:
    """Build a causally safe feature bundle from the SQLite cache."""
    if market_lookback < 2:
        raise ValueError("market_lookback must be >= 2")
    if funding_lookback < 1:
        raise ValueError("funding_lookback must be >= 1")
    as_of_ms = int(as_of_ms)
    interval_ms = int(interval_ms)
    aligner = CausalDataAligner(cache)
    market_requested = [normalize_symbol(s) for s in (market_symbols or required_market_symbols())]
    funding_requested = [normalize_symbol(s) for s in (funding_symbols or required_funding_symbols())]

    market: dict[str, SymbolMarketFeatures] = {}
    missing_market: list[str] = []
    for symbol in market_requested:
        candles = aligner.trailing_candles(
            symbol,
            as_of_ms=as_of_ms,
            interval_ms=interval_ms,
            lookback=market_lookback,
        )
        feature = build_symbol_market_features(symbol, candles, as_of_ms=as_of_ms, interval_ms=interval_ms)
        if feature.has_market:
            market[symbol] = feature
        else:
            missing_market.append(symbol)

    funding: dict[str, FundingSignalFeatures] = {}
    missing_funding: list[str] = []
    for symbol in funding_requested:
        rates = cache.funding_until(symbol, as_of_ms=as_of_ms, limit=funding_lookback)
        feature = build_funding_signal_features(symbol, rates, as_of_ms=as_of_ms)
        if feature.has_funding:
            funding[symbol] = feature
        else:
            missing_funding.append(symbol)

    bundle = DataFeatureBundle(
        as_of_ms=as_of_ms,
        interval_ms=interval_ms,
        market=market,
        funding=funding,
        missing_market=tuple(sorted(missing_market)),
        missing_funding=tuple(sorted(missing_funding)),
    )
    bundle.require_no_future_leakage()
    return bundle

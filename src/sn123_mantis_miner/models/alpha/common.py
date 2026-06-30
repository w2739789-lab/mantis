from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence

from sn123_mantis_miner.features.market_features import DataFeatureBundle, FundingSignalFeatures, SymbolMarketFeatures
from sn123_mantis_miner.models.common import BaselineContext, clamp, rank_center, sigmoid, softmax, stable_signed


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def std(values: Sequence[float]) -> float:
    if len(values) < 2:
        return 0.0
    mu = mean(values)
    return math.sqrt(sum((v - mu) ** 2 for v in values) / len(values))


def zscore_map(values: Mapping[str, float], *, clip: float = 3.0) -> dict[str, float]:
    if not values:
        return {}
    vals = list(values.values())
    mu = mean(vals)
    sd = std(vals)
    if sd <= 1e-12:
        return {k: 0.0 for k in values}
    return {k: clamp((v - mu) / sd, -clip, clip) / clip for k, v in values.items()}


def probability_pair(logit: float, *, low: float = 0.02, high: float = 0.98) -> list[float]:
    p = clamp(sigmoid(logit), low, high)
    return [p, 1.0 - p]


def normalize_probabilities(values: Iterable[float], *, low: float = 1e-4) -> list[float]:
    vals = [max(low, float(v)) for v in values]
    total = sum(vals)
    if total <= 0.0:
        return [1.0 / len(vals) for _ in vals]
    out = [v / total for v in vals]
    total = sum(out)
    return [v / total for v in out]


def monotone_clip_probs(values: Iterable[float], *, low: float = 1e-4, high: float = 1.0 - 1e-4) -> list[float]:
    return [clamp(v, low, high) for v in values]


@dataclass(frozen=True)
class MarketContext:
    """Cross-sectional context used by Stage 9 alpha modules.

    It is intentionally derived only from the already causal ``DataFeatureBundle``.
    No module may query the cache directly; this helps keep no-future-leakage
    boundaries clear.
    """

    btc: SymbolMarketFeatures | None
    eth: SymbolMarketFeatures | None
    avg_trend: float
    avg_volatility: float
    risk_on: float
    funding_pressure: float

    @classmethod
    def from_bundle(cls, bundle: DataFeatureBundle) -> "MarketContext":
        markets = [f for f in bundle.market.values() if f.has_market]
        fundings = [f for f in bundle.funding.values() if f.has_funding]
        btc = bundle.market_feature("BTC")
        eth = bundle.market_feature("ETH")
        btc = btc if btc is not None and btc.has_market else None
        eth = eth if eth is not None and eth.has_market else None
        avg_trend = mean([f.trend_score for f in markets])
        avg_vol = mean([f.volatility_score for f in markets])
        btc_trend = 0.0 if btc is None else btc.trend_score
        eth_trend = 0.0 if eth is None else eth.trend_score
        risk_on = clamp(0.45 * btc_trend + 0.35 * eth_trend + 0.20 * avg_trend - 0.08 * avg_vol, -1.0, 1.0)
        funding_pressure = mean([f.funding_level_score for f in fundings])
        return cls(
            btc=btc,
            eth=eth,
            avg_trend=avg_trend,
            avg_volatility=avg_vol,
            risk_on=risk_on,
            funding_pressure=funding_pressure,
        )


def get_market(bundle: DataFeatureBundle, asset: str) -> SymbolMarketFeatures | None:
    feature = bundle.market_feature(asset)
    return feature if feature is not None and feature.has_market else None


def get_funding(bundle: DataFeatureBundle, asset: str) -> FundingSignalFeatures | None:
    feature = bundle.funding_feature(asset)
    return feature if feature is not None and feature.has_funding else None


def fallback_ranked_values(assets: Sequence[str], fallback: Mapping[str, float], *, shrink: float = 0.35) -> dict[str, float]:
    return {asset: clamp(float(fallback.get(asset, 0.0)) * shrink, -1.0, 1.0) for asset in assets}


def deterministic_tiebreak(namespace: str, asset: str, *, scale: float = 0.01, cycle_id: int = 0) -> float:
    static = stable_signed("stage9-alpha", namespace, asset)
    dynamic = stable_signed("stage9-alpha-cycle", namespace, asset, cycle_id)
    return (0.55 * static + 0.45 * dynamic) * scale


def residual_momentum(feature: SymbolMarketFeatures, ctx: MarketContext) -> float:
    btc_r15 = 0.0 if ctx.btc is None else ctx.btc.return_15
    eth_r15 = 0.0 if ctx.eth is None else ctx.eth.return_15
    market_ret = 0.55 * btc_r15 + 0.45 * eth_r15
    residual = feature.return_15 - market_ret
    return clamp(math.tanh(residual / 0.018), -1.0, 1.0)


def vol_compression(feature: SymbolMarketFeatures) -> float:
    if feature.realized_vol_60 <= 1e-12:
        return 0.0
    ratio = feature.realized_vol_20 / feature.realized_vol_60
    return clamp(math.tanh((1.0 - ratio) / 0.35), -1.0, 1.0)


def range_edge_pressure(feature: SymbolMarketFeatures) -> float:
    edge = abs(feature.range_position_60)
    return clamp(2.0 * edge - 1.0, -1.0, 1.0)


def carry_filter(funding: FundingSignalFeatures | None) -> float:
    if funding is None:
        return 0.0
    # Positive when current funding looks stretched and likely to mean-revert.
    return clamp(0.65 * funding.funding_mean_reversion_score + 0.25 * funding.funding_change_score - 0.10 * funding.funding_level_score, -1.0, 1.0)


def smooth_position(raw: float, feature: SymbolMarketFeatures | None, *, max_abs: float = 0.65) -> float:
    if feature is None:
        return 0.0
    vol = clamp(feature.volatility_score, 0.0, 4.0)
    damper = 1.0 / (1.0 + 0.55 * vol)
    return clamp(math.tanh(raw) * damper, -max_abs, max_abs)


def scale_gross_positions(positions: Mapping[str, float], *, gross_limit: float = 1.25, max_abs: float = 0.65) -> dict[str, float]:
    out = {k: clamp(v, -max_abs, max_abs) for k, v in positions.items()}
    gross = sum(abs(v) for v in out.values())
    if gross > gross_limit and gross > 1e-12:
        factor = gross_limit / gross
        out = {k: clamp(v * factor, -max_abs, max_abs) for k, v in out.items()}
    return out

from __future__ import annotations

from typing import Mapping, Sequence

from sn123_mantis_miner.features.market_features import DataFeatureBundle
from sn123_mantis_miner.models.alpha.common import (
    MarketContext,
    carry_filter,
    clamp,
    deterministic_tiebreak,
    get_funding,
    get_market,
    probability_pair,
    range_edge_pressure,
    residual_momentum,
    vol_compression,
)


def predict_multibreakout_alpha(
    assets: Sequence[str],
    bundle: DataFeatureBundle,
    fallback: Mapping[str, Sequence[float]],
    *,
    ctx: MarketContext | None = None,
    cycle_id: int = 0,
) -> dict[str, list[float]]:
    """Continuation-vs-reversal alpha for MULTIBREAKOUT.

    The local evaluator approximates this as future return sign, while validator
    scoring is event-triggered.  The signal therefore emphasizes breakout-state
    variables that remain meaningful under both views: range edge pressure,
    volatility compression, liquidity expansion, residual momentum, and funding
    stress.
    """
    ctx = ctx or MarketContext.from_bundle(bundle)
    out: dict[str, list[float]] = {}
    for asset in assets:
        feature = get_market(bundle, asset)
        if feature is None:
            vals = fallback.get(asset, [0.5, 0.5])
            p = float(vals[0]) if vals else 0.5
            out[asset] = [clamp(p, 0.02, 0.98), 1.0 - clamp(p, 0.02, 0.98)]
            continue
        funding = get_funding(bundle, asset)
        compression = vol_compression(feature)
        edge = range_edge_pressure(feature)
        carry = carry_filter(funding)
        continuation_logit = (
            0.85 * feature.breakout_score
            + 0.45 * residual_momentum(feature, ctx)
            + 0.32 * feature.liquidity_score
            + 0.26 * compression
            + 0.22 * edge * (1.0 if feature.trend_score >= 0.0 else -1.0)
            + 0.12 * ctx.risk_on
            + 0.08 * carry
            - 0.18 * feature.volatility_score
            + deterministic_tiebreak("breakout", asset, scale=0.025, cycle_id=cycle_id)
        )
        out[asset] = probability_pair(continuation_logit, low=0.025, high=0.975)
    return out

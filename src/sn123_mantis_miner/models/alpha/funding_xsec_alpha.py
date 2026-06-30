from __future__ import annotations

from typing import Mapping, Sequence

from sn123_mantis_miner.features.market_features import DataFeatureBundle
from sn123_mantis_miner.models.alpha.common import (
    MarketContext,
    carry_filter,
    clamp,
    deterministic_tiebreak,
    fallback_ranked_values,
    get_funding,
    get_market,
    rank_center,
    residual_momentum,
    zscore_map,
)


def predict_funding_xsec_alpha(
    assets: Sequence[str],
    bundle: DataFeatureBundle,
    fallback: Mapping[str, float],
    *,
    ctx: MarketContext | None = None,
    cycle_id: int = 0,
) -> dict[str, float]:
    """Predict cross-sectional funding-rate *change*, not funding level.

    Signals combine funding mean reversion, recent funding acceleration, market
    momentum, and cross-sectional z-scoring.  Missing assets use a shrunk fallback
    so the payload remains complete without fabricating data.
    """
    ctx = ctx or MarketContext.from_bundle(bundle)
    raw: dict[str, float] = {}
    missing: list[str] = []
    for asset in assets:
        funding = get_funding(bundle, asset)
        market = get_market(bundle, asset)
        if funding is None and market is None:
            missing.append(asset)
            continue
        funding_component = 0.0
        if funding is not None:
            funding_component = (
                0.50 * funding.funding_mean_reversion_score
                + 0.28 * funding.funding_change_score
                - 0.16 * funding.funding_level_score
                + 0.06 * carry_filter(funding)
            )
        market_component = 0.0
        if market is not None:
            market_component = (
                0.20 * residual_momentum(market, ctx)
                + 0.12 * market.trend_score
                + 0.08 * market.liquidity_score
                - 0.05 * market.volatility_score
            )
        raw[asset] = funding_component + market_component + deterministic_tiebreak("funding", asset, cycle_id=cycle_id)

    if not raw:
        return fallback_ranked_values(assets, fallback, shrink=1.0)

    # Blend rank and z-score because validator meta-models can benefit from both
    # stable ordering and magnitude separation.
    ranked = rank_center(raw, scale=0.86)
    z = zscore_map(raw, clip=2.5)
    out: dict[str, float] = {}
    for asset in assets:
        if asset in raw:
            out[asset] = clamp(0.70 * ranked[asset] + 0.30 * z[asset], -1.0, 1.0)
        else:
            out[asset] = clamp(float(fallback.get(asset, 0.0)) * 0.25, -1.0, 1.0)
    return out

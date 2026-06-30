from __future__ import annotations

from typing import Mapping, Sequence

from sn123_mantis_miner.features.market_features import DataFeatureBundle
from sn123_mantis_miner.models.alpha.common import (
    MarketContext,
    clamp,
    deterministic_tiebreak,
    fallback_ranked_values,
    get_funding,
    get_market,
    rank_center,
    residual_momentum,
    vol_compression,
    zscore_map,
)


def predict_xsec_rank_alpha(
    assets: Sequence[str],
    bundle: DataFeatureBundle,
    fallback: Mapping[str, float],
    *,
    ctx: MarketContext | None = None,
    cycle_id: int = 0,
) -> dict[str, float]:
    """Cross-sectional return rank alpha for MULTIXSEC.

    This favors assets with relative momentum versus BTC/ETH, volume expansion,
    constructive breakout pressure, and manageable volatility.  It is deliberately
    cross-sectional: values are ranked across assets before submission.
    """
    ctx = ctx or MarketContext.from_bundle(bundle)
    raw: dict[str, float] = {}
    for asset in assets:
        feature = get_market(bundle, asset)
        if feature is None:
            continue
        funding = get_funding(bundle, asset)
        funding_carry = 0.0 if funding is None else 0.06 * funding.funding_mean_reversion_score
        raw[asset] = (
            0.32 * residual_momentum(feature, ctx)
            + 0.24 * feature.trend_score
            + 0.15 * feature.reversal_score
            + 0.11 * feature.breakout_score
            + 0.08 * feature.liquidity_score
            + 0.07 * vol_compression(feature)
            - 0.05 * feature.volatility_score
            + funding_carry
            + deterministic_tiebreak("xsec", asset, cycle_id=cycle_id)
        )

    if not raw:
        return fallback_ranked_values(assets, fallback, shrink=1.0)

    ranked = rank_center(raw, scale=0.88)
    z = zscore_map(raw, clip=2.75)
    return {
        asset: clamp(0.74 * ranked.get(asset, 0.0) + 0.26 * z.get(asset, float(fallback.get(asset, 0.0)) * 0.20), -1.0, 1.0)
        for asset in assets
    }

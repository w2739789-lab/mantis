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
    residual_momentum,
    scale_gross_positions,
    smooth_position,
    vol_compression,
)


def predict_trade_mix_alpha(
    assets: Sequence[str],
    bundle: DataFeatureBundle,
    fallback: Mapping[str, float],
    *,
    ctx: MarketContext | None = None,
    cycle_id: int = 0,
    gross_limit: float = 1.20,
    max_abs: float = 0.62,
) -> dict[str, float]:
    """Fee-aware signed position alpha for TRADEMIX.

    Positions blend trend, residual momentum, reversal, funding mean reversion,
    volatility targeting, and a gross-exposure cap.  Missing assets use a
    shrunk Stage 6 fallback rather than zeroing the challenge.
    """
    ctx = ctx or MarketContext.from_bundle(bundle)
    raw_positions: dict[str, float] = {}
    for asset in assets:
        feature = get_market(bundle, asset)
        if feature is None:
            raw_positions[asset] = clamp(float(fallback.get(asset, 0.0)) * 0.35, -max_abs, max_abs)
            continue
        funding = get_funding(bundle, asset)
        carry = carry_filter(funding)
        raw_alpha = (
            0.46 * feature.trend_score
            + 0.28 * residual_momentum(feature, ctx)
            + 0.15 * feature.reversal_score
            + 0.13 * feature.breakout_score
            + 0.11 * carry
            + 0.07 * vol_compression(feature)
            + 0.06 * ctx.risk_on
            - 0.04 * feature.volatility_score
            + deterministic_tiebreak("trade", asset, scale=0.012, cycle_id=cycle_id)
        )
        raw_positions[asset] = smooth_position(raw_alpha, feature, max_abs=max_abs)
    return scale_gross_positions(raw_positions, gross_limit=gross_limit, max_abs=max_abs)

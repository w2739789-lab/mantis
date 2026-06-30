from __future__ import annotations

import math
from typing import Sequence

from sn123_mantis_miner.features.market_features import DataFeatureBundle
from sn123_mantis_miner.models.alpha.common import (
    MarketContext,
    clamp,
    get_funding,
    get_market,
    monotone_clip_probs,
    normalize_probabilities,
    range_edge_pressure,
    residual_momentum,
    sigmoid,
    softmax,
    vol_compression,
)
from sn123_mantis_miner.models.common import stable_signed


def _fallback_lbfgs(fallback: Sequence[float]) -> list[float]:
    vals = list(float(v) for v in fallback[:17])
    if len(vals) < 17:
        vals += [0.5] * (17 - len(vals))
    p = normalize_probabilities(vals[:5])
    q = monotone_clip_probs(vals[5:17])
    return p + q


def predict_lbfgs_alpha(
    ticker: str,
    symbol: str,
    bundle: DataFeatureBundle,
    fallback: Sequence[float],
    *,
    ctx: MarketContext | None = None,
    cycle_id: int = 0,
) -> list[float]:
    """Volatility-regime and tail-probability alpha for ETH/BTC LBFGS."""
    ctx = ctx or MarketContext.from_bundle(bundle)
    feature = get_market(bundle, symbol)
    if feature is None:
        return _fallback_lbfgs(fallback)

    funding = get_funding(bundle, symbol)
    carry = 0.0 if funding is None else funding.funding_mean_reversion_score
    rel = residual_momentum(feature, ctx)
    comp = vol_compression(feature)
    edge = range_edge_pressure(feature)
    vol = clamp(feature.volatility_score, 0.0, 4.0)
    vol_regime = math.tanh((vol - 1.0) / 0.75)
    direction = clamp(0.55 * feature.trend_score + 0.25 * rel + 0.12 * feature.range_position_20 + 0.08 * carry, -1.0, 1.0)
    jump_pressure = clamp(0.38 * edge + 0.30 * feature.liquidity_score + 0.24 * max(vol_regime, 0.0) - 0.18 * comp, -1.0, 1.0)

    directional_strength = abs(direction)
    logits = [
        -1.18 + 1.55 * max(-direction, 0.0) + 0.62 * max(vol_regime, 0.0) + 0.24 * jump_pressure,
        -0.34 + 0.82 * max(-direction, 0.0) - 0.10 * max(vol_regime, 0.0),
        0.74 - 0.92 * directional_strength - 0.34 * max(vol_regime, 0.0) + 0.16 * comp,
        -0.34 + 0.82 * max(direction, 0.0) - 0.10 * max(vol_regime, 0.0),
        -1.18 + 1.55 * max(direction, 0.0) + 0.62 * max(vol_regime, 0.0) + 0.24 * jump_pressure,
    ]
    p = softmax(logits)

    # q-values are calibrated exceedance-style probabilities.  They vary by
    # threshold index and side while staying away from exact 0/1 values.
    q: list[float] = []
    for idx in range(12):
        side = -1.0 if idx < 6 else 1.0
        distance = abs(idx - 5.5) / 5.5
        base = -1.85 + 0.22 * idx
        if idx >= 6:
            base = -1.85 + 0.22 * (11 - idx)
        tail_logit = (
            base
            + 0.70 * vol_regime
            + 0.34 * jump_pressure
            + 0.30 * side * direction
            + 0.18 * distance * vol
            + stable_signed("stage9-lbfgs-q", ticker, idx, cycle_id) * 0.035
        )
        q.append(sigmoid(tail_logit))
    return normalize_probabilities(p) + monotone_clip_probs(q)

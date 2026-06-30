from __future__ import annotations

from sn123_mantis_miner.models.common import BaselineContext, softmax, stable_signed


class HitFirstBaselineModel:
    """Baseline for ETHHITFIRST [up first, down first, neither]."""

    def __init__(self, context: BaselineContext) -> None:
        self.context = context

    def predict(self, ticker: str = "ETHHITFIRST") -> list[float]:
        trend = self.context.low_amplitude_score("hitfirst", ticker, "trend", scale=2.0, period=71.0)
        range_pressure = self.context.low_amplitude_score("hitfirst", ticker, "range", scale=1.4, period=173.0)
        neutral_bias = 0.15 + stable_signed("hitfirst-neutral", ticker) * 0.03
        logits = [
            trend + 0.25 * range_pressure,
            -trend + 0.25 * range_pressure,
            neutral_bias - 0.45 * abs(trend) - 0.15 * range_pressure,
        ]
        probs = softmax(logits)
        # Keep probabilities away from exact 0/1, then renormalize.
        clipped = [self.context.bounded_probability(p) for p in probs]
        total = sum(clipped)
        return [p / total for p in clipped]

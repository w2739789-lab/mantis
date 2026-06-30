from __future__ import annotations

from sn123_mantis_miner.models.common import BaselineContext, clamp, sigmoid, softmax, stable_signed


class LbfgsBaselineModel:
    """Baseline for 17-dim LBFGS challenges.

    The first five values are a regime probability distribution.  The remaining
    twelve values are calibrated probability-like q values.  This module uses a
    smooth synthetic volatility pulse so the vector evolves over time while
    staying stable and valid.
    """

    def __init__(self, context: BaselineContext) -> None:
        self.context = context

    def predict(self, ticker: str) -> list[float]:
        vol = self.context.low_amplitude_score("lbfgs", ticker, "vol", scale=2.0, period=113.0)
        skew = self.context.low_amplitude_score("lbfgs", ticker, "skew", scale=1.2, period=191.0)
        # Center bucket remains dominant, but tails breathe with synthetic vol.
        logits = [
            -1.45 + 1.10 * max(-skew, 0.0) + 0.45 * abs(vol),
            -0.55 + 0.35 * max(-skew, 0.0),
            1.15 - 0.25 * abs(vol),
            -0.55 + 0.35 * max(skew, 0.0),
            -1.45 + 1.10 * max(skew, 0.0) + 0.45 * abs(vol),
        ]
        p = softmax(logits)

        q: list[float] = []
        for idx in range(12):
            base = -1.35 + 0.18 * idx
            pulse = self.context.low_amplitude_score("lbfgs", ticker, "q", idx, scale=2.4, period=137.0 + idx)
            tilt = stable_signed("lbfgs-q-static", ticker, idx) * 0.03
            q.append(clamp(sigmoid(base + pulse + tilt), 1e-4, 1.0 - 1e-4))
        return p + q

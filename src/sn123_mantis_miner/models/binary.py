from __future__ import annotations

from sn123_mantis_miner.models.common import BaselineContext, clamp, stable_signed


class BinaryBaselineModel:
    """Data-independent baseline for 2-dim binary feature challenges.

    MANTIS binary entries are feature vectors, not probability vectors.  We keep
    both dimensions bounded, low-amplitude, and opposite enough to avoid all-zero
    or stale submissions.
    """

    def __init__(self, context: BaselineContext) -> None:
        self.context = context

    def predict(self, ticker: str) -> list[float]:
        directional = self.context.low_amplitude_score("binary", ticker, "direction", scale=0.85, period=83.0)
        regime = self.context.low_amplitude_score("binary", ticker, "regime", scale=0.65, period=149.0)
        static_tilt = stable_signed("binary-static", ticker) * self.context.amplitude * 0.15
        first = clamp(directional + 0.25 * regime + static_tilt, -1.0, 1.0)
        second = clamp(-0.65 * directional + 0.35 * regime - static_tilt, -1.0, 1.0)
        return [first, second]

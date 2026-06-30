from __future__ import annotations

from sn123_mantis_miner.models.common import BaselineContext, clamp, rank_center, stable_signed


class FundingXsecBaselineModel:
    """Data-independent baseline for funding-rate change ranking.

    This does not use real funding data yet.  It provides a separate deterministic
    asset-rotation structure from MULTIXSEC so future funding alpha can be added
    without touching the submitter.
    """

    def __init__(self, context: BaselineContext) -> None:
        self.context = context

    def predict(self, ticker: str, assets: list[str]) -> dict[str, float]:
        raw: dict[str, float] = {}
        risk = self.context.risk_pulse
        for asset in assets:
            mean_reversion_pulse = self.context.low_amplitude_score("funding", ticker, asset, "mr", scale=2.8, period=157.0)
            dispersion_pulse = self.context.low_amplitude_score("funding", ticker, asset, "disp", scale=2.0, period=311.0)
            static = stable_signed("funding-static", asset) * 0.04
            raw[asset] = mean_reversion_pulse - 0.20 * dispersion_pulse + 0.15 * risk + static
        ranked = rank_center(raw, scale=0.70)
        return {asset: clamp(ranked[asset], -1.0, 1.0) for asset in assets}

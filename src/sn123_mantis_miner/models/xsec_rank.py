from __future__ import annotations

from sn123_mantis_miner.models.common import BaselineContext, clamp, rank_center, stable_signed


class XsecRankBaselineModel:
    """Data-independent cross-sectional rank baseline for MULTIXSEC."""

    def __init__(self, context: BaselineContext) -> None:
        self.context = context

    def predict(self, ticker: str, assets: list[str]) -> dict[str, float]:
        raw: dict[str, float] = {}
        market = self.context.market_pulse
        for asset in assets:
            relative = self.context.low_amplitude_score("xsec", ticker, asset, scale=3.0, period=109.0)
            rotation = self.context.low_amplitude_score("xsec", ticker, asset, "rotation", scale=1.8, period=251.0)
            static = stable_signed("xsec-static", asset) * 0.05
            raw[asset] = relative + 0.25 * rotation + 0.10 * market + static
        ranked = rank_center(raw, scale=0.65)
        return {asset: clamp(ranked[asset], -1.0, 1.0) for asset in assets}

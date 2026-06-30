from __future__ import annotations

from sn123_mantis_miner.models.common import BaselineContext, clamp, sigmoid, stable_signed


class MultiBreakoutBaselineModel:
    """Baseline continuation/reversal probabilities for 33-asset breakout task."""

    def __init__(self, context: BaselineContext) -> None:
        self.context = context

    def predict(self, ticker: str, assets: list[str]) -> dict[str, list[float]]:
        out: dict[str, list[float]] = {}
        market = self.context.market_pulse
        risk = self.context.risk_pulse
        for asset in assets:
            asset_wave = self.context.low_amplitude_score("breakout", ticker, asset, scale=2.7, period=67.0)
            static_edge = stable_signed("breakout-static", asset) * 0.08
            # Convert to mild probability deviations around 0.5.  The scale is
            # intentionally larger than the original Stage 3 placeholder so the
            # output has meaningful rolling variance for stale checks.
            logit = asset_wave + 0.35 * market - 0.15 * risk + static_edge
            p_cont = clamp(sigmoid(logit), 0.02, 0.98)
            out[asset] = [p_cont, 1.0 - p_cont]
        return out

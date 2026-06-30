from __future__ import annotations

from sn123_mantis_miner.models.common import BaselineContext, clamp, stable_signed


class TradeMixBaselineModel:
    """Low-turnover signed-position baseline for BTC/ETH/TAO/SOL."""

    def __init__(self, context: BaselineContext) -> None:
        self.context = context

    def predict(self, ticker: str, assets: list[str]) -> dict[str, float]:
        out: dict[str, float] = {}
        market = self.context.market_pulse
        risk = self.context.risk_pulse
        for asset in assets:
            trend = self.context.low_amplitude_score("trade_mix", ticker, asset, "trend", scale=1.7, period=193.0)
            reversal = self.context.low_amplitude_score("trade_mix", ticker, asset, "reversal", scale=0.9, period=421.0)
            static = stable_signed("trade-mix-static", asset) * 0.025
            # Low amplitude by design: this is a submitter baseline, not a risk-
            # seeking trading model.  Keep positions distinct and nonconstant.
            position = 0.85 * trend - 0.35 * reversal + 0.20 * market - 0.10 * risk + static
            out[asset] = clamp(position, -0.35, 0.35)
        return out

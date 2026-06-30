from __future__ import annotations

import math
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.features.market_features import (
    DataFeatureBundle,
    FundingSignalFeatures,
    SymbolMarketFeatures,
    build_feature_bundle,
)
from sn123_mantis_miner.mantis_public import config
from sn123_mantis_miner.models.common import BaselineContext, clamp, rank_center, sigmoid, softmax, stable_signed, std
from sn123_mantis_miner.models.engine import BaselineSignalEngine, SignalSummary, flatten_numeric_values


@dataclass(frozen=True)
class DataDrivenSummary:
    ticker: str
    scalar_count: int
    min_value: float
    max_value: float
    mean_value: float
    std_value: float
    data_driven: bool
    fallback_used: bool


class DataDrivenSignalEngine:
    """Stage 6 causal-data baseline router.

    The engine reads only features from ``DataFeatureBundle``.  If the cache is
    missing a symbol, the corresponding value falls back to the Stage 4
    data-independent baseline instead of producing zeros.  This keeps the live
    submitter valid while gradually introducing causal market/funding signal.
    """

    def __init__(self, context: BaselineContext, bundle: DataFeatureBundle) -> None:
        self.context = context
        self.bundle = bundle
        self.fallback = BaselineSignalEngine(context)
        self._fallback_used: set[str] = set()

    @classmethod
    def from_cache(
        cls,
        cache: CausalDataCache,
        *,
        as_of_ms: int | None = None,
        interval_ms: int = 60_000,
        cycle_id: int | None = None,
        amplitude: float = 0.12,
        market_lookback: int = 96,
        funding_lookback: int = 16,
    ) -> "DataDrivenSignalEngine":
        if as_of_ms is None:
            as_of_ms = int(time.time() * 1000)
        if cycle_id is None:
            cycle_id = int(as_of_ms // 60_000)
        bundle = build_feature_bundle(
            cache,
            as_of_ms=as_of_ms,
            interval_ms=interval_ms,
            market_lookback=market_lookback,
            funding_lookback=funding_lookback,
        )
        return cls(BaselineContext(cycle_id=cycle_id, amplitude=amplitude), bundle)

    @classmethod
    def from_cache_path(
        cls,
        path: str | Path,
        *,
        as_of_ms: int | None = None,
        interval_ms: int = 60_000,
        cycle_id: int | None = None,
        amplitude: float = 0.12,
        market_lookback: int = 96,
        funding_lookback: int = 16,
    ) -> "DataDrivenSignalEngine":
        with CausalDataCache(path) as cache:
            return cls.from_cache(
                cache,
                as_of_ms=as_of_ms,
                interval_ms=interval_ms,
                cycle_id=cycle_id,
                amplitude=amplitude,
                market_lookback=market_lookback,
                funding_lookback=funding_lookback,
            )

    @property
    def fallback_tickers(self) -> list[str]:
        return sorted(self._fallback_used)

    def _market(self, symbol: str) -> SymbolMarketFeatures | None:
        feature = self.bundle.market_feature(symbol)
        return feature if feature is not None and feature.has_market else None

    def _funding(self, symbol: str) -> FundingSignalFeatures | None:
        feature = self.bundle.funding_feature(symbol)
        return feature if feature is not None and feature.has_funding else None

    def _fallback_for(self, spec: Mapping[str, Any]) -> Any:
        ticker = str(spec["ticker"])
        self._fallback_used.add(ticker)
        return self.fallback.predict_challenge(spec)

    def predict_challenge(self, spec: Mapping[str, Any]) -> Any:
        ticker = str(spec["ticker"])
        loss_func = str(spec.get("loss_func", ""))
        assets = list(spec.get("assets") or [])

        if loss_func == "binary":
            return self._predict_binary(spec)
        if loss_func == "hitfirst":
            return self._predict_hitfirst(spec)
        if loss_func == "lbfgs":
            return self._predict_lbfgs(spec)
        if loss_func == "range_breakout_multi":
            return self._predict_breakout(ticker, assets, spec)
        if loss_func == "xsec_rank":
            return self._predict_xsec(ticker, assets, spec)
        if loss_func == "funding_xsec":
            return self._predict_funding_xsec(ticker, assets, spec)
        if loss_func == "trade_mix":
            return self._predict_trade_mix(ticker, assets, spec)
        return self._fallback_for(spec)

    def predict_all(self) -> dict[str, Any]:
        return {spec["ticker"]: self.predict_challenge(spec) for spec in config.CHALLENGES}

    def _predict_binary(self, spec: Mapping[str, Any]) -> list[float]:
        ticker = str(spec["ticker"])
        feature = self._market(ticker)
        if feature is None:
            return self._fallback_for(spec)
        pulse = self.context.low_amplitude_score("data-binary", ticker, scale=0.20, period=211.0)
        directional = clamp(
            0.62 * feature.trend_score
            + 0.23 * feature.reversal_score
            + 0.15 * feature.breakout_score
            + pulse,
            -0.95,
            0.95,
        )
        regime = clamp(
            0.45 * math.tanh(feature.volatility_score - 0.75)
            + 0.30 * feature.liquidity_score
            - 0.25 * feature.range_position_20
            + 0.5 * pulse,
            -0.95,
            0.95,
        )
        return [directional, regime]

    def _predict_hitfirst(self, spec: Mapping[str, Any]) -> list[float]:
        feature = self._market("ETH")
        if feature is None:
            return self._fallback_for(spec)
        vol = clamp(feature.volatility_score, 0.0, 3.0)
        trend = feature.trend_score + 0.25 * feature.breakout_score
        range_pressure = abs(feature.range_position_20)
        pulse = self.context.low_amplitude_score("data-hitfirst", "ETH", scale=0.35, period=181.0)
        cycle_pulse = self.context.low_amplitude_score("data-hitfirst-cycle", "ETH", scale=0.28, period=53.0)
        pulse = 0.55 * pulse + 0.45 * cycle_pulse
        logits = [
            1.25 * trend + 0.35 * vol + 0.10 * pulse,
            -1.25 * trend + 0.35 * vol - 0.10 * pulse,
            0.55 - 0.55 * vol - 0.35 * range_pressure,
        ]
        probs = softmax(logits)
        clipped = [self.context.bounded_probability(p) for p in probs]
        total = sum(clipped)
        return [p / total for p in clipped]

    def _predict_lbfgs(self, spec: Mapping[str, Any]) -> list[float]:
        ticker = str(spec["ticker"])
        symbol = "BTC" if ticker.startswith("BTC") else "ETH"
        feature = self._market(symbol)
        if feature is None:
            return self._fallback_for(spec)
        vol = clamp(feature.volatility_score, 0.0, 3.5)
        skew = clamp(feature.trend_score + 0.30 * feature.range_position_20, -1.0, 1.0)
        high_vol = math.tanh(vol - 1.0)
        logits = [
            -1.35 + 0.85 * max(-skew, 0.0) + 0.45 * max(high_vol, 0.0),
            -0.45 + 0.30 * max(-skew, 0.0) - 0.10 * max(high_vol, 0.0),
            1.20 - 0.45 * max(high_vol, 0.0),
            -0.45 + 0.30 * max(skew, 0.0) - 0.10 * max(high_vol, 0.0),
            -1.35 + 0.85 * max(skew, 0.0) + 0.45 * max(high_vol, 0.0),
        ]
        p = softmax(logits)

        q: list[float] = []
        for idx in range(12):
            threshold = -1.70 + idx * 0.23
            tail_side = -1.0 if idx < 6 else 1.0
            tail_rank = abs(idx - 5.5) / 5.5
            pulse = self.context.low_amplitude_score("data-lbfgs-q", ticker, idx, scale=0.15, period=257.0 + idx)
            logit = threshold + 0.65 * high_vol + 0.25 * tail_side * skew + 0.20 * tail_rank * vol + pulse
            q.append(clamp(sigmoid(logit), 1e-4, 1.0 - 1e-4))
        return p + q

    def _predict_breakout(self, ticker: str, assets: list[str], spec: Mapping[str, Any]) -> dict[str, list[float]]:
        fallback = self.fallback.predict_challenge(spec)
        out: dict[str, list[float]] = {}
        used_any = False
        market_pulse = self.context.market_pulse
        for asset in assets:
            feature = self._market(asset)
            if feature is None:
                out[asset] = fallback[asset]
                self._fallback_used.add(ticker)
                continue
            used_any = True
            cycle_pulse = self.context.low_amplitude_score("data-breakout-cycle", asset, scale=0.20, period=67.0)
            logit = (
                1.10 * feature.trend_score
                + 0.80 * feature.breakout_score
                + 0.35 * feature.liquidity_score
                - 0.18 * feature.volatility_score
                + 0.12 * market_pulse
                + 0.10 * cycle_pulse
                + stable_signed("data-breakout-tiebreak", asset, self.context.cycle_id) * 0.02
            )
            p_cont = clamp(sigmoid(logit), 0.02, 0.98)
            out[asset] = [p_cont, 1.0 - p_cont]
        if not used_any:
            self._fallback_used.add(ticker)
        return out

    def _predict_xsec(self, ticker: str, assets: list[str], spec: Mapping[str, Any]) -> dict[str, float]:
        fallback = self.fallback.predict_challenge(spec)
        raw: dict[str, float] = {}
        used_any = False
        for asset in assets:
            feature = self._market(asset)
            if feature is None:
                raw[asset] = float(fallback[asset]) * 0.30
                self._fallback_used.add(ticker)
                continue
            used_any = True
            raw[asset] = (
                0.58 * feature.trend_score
                + 0.20 * feature.reversal_score
                + 0.14 * feature.liquidity_score
                + 0.08 * feature.breakout_score
                + stable_signed("data-xsec-tiebreak", asset) * 0.015
            )
        if not used_any:
            self._fallback_used.add(ticker)
            return fallback
        ranked = rank_center(raw, scale=0.82)
        return {asset: clamp(ranked[asset], -1.0, 1.0) for asset in assets}

    def _predict_funding_xsec(self, ticker: str, assets: list[str], spec: Mapping[str, Any]) -> dict[str, float]:
        fallback = self.fallback.predict_challenge(spec)
        raw: dict[str, float] = {}
        used_any = False
        for asset in assets:
            funding = self._funding(asset)
            market = self._market(asset)
            if funding is None and market is None:
                raw[asset] = float(fallback[asset]) * 0.25
                self._fallback_used.add(ticker)
                continue
            used_any = True
            funding_score = 0.0
            if funding is not None:
                # Target is funding-rate change, so combine mean reversion and
                # recent change; high absolute funding alone is not treated as a
                # directional edge.
                funding_score = (
                    0.55 * funding.funding_mean_reversion_score
                    + 0.30 * funding.funding_change_score
                    - 0.15 * funding.funding_level_score
                )
            market_score = 0.0 if market is None else 0.25 * market.trend_score + 0.10 * market.liquidity_score
            raw[asset] = funding_score + market_score + stable_signed("data-funding-tiebreak", asset) * 0.012
        if not used_any:
            self._fallback_used.add(ticker)
            return fallback
        ranked = rank_center(raw, scale=0.88)
        return {asset: clamp(ranked[asset], -1.0, 1.0) for asset in assets}

    def _predict_trade_mix(self, ticker: str, assets: list[str], spec: Mapping[str, Any]) -> dict[str, float]:
        fallback = self.fallback.predict_challenge(spec)
        out: dict[str, float] = {}
        used_any = False
        for asset in assets:
            feature = self._market(asset)
            if feature is None:
                out[asset] = fallback[asset]
                self._fallback_used.add(ticker)
                continue
            used_any = True
            funding = self._funding(asset)
            funding_filter = 0.0 if funding is None else 0.12 * funding.funding_mean_reversion_score
            raw_alpha = (
                0.70 * feature.trend_score
                + 0.25 * feature.reversal_score
                + 0.15 * feature.breakout_score
                + funding_filter
                + stable_signed("data-trade-tiebreak", asset) * 0.015
            )
            vol_damper = 1.0 / (1.0 + 0.55 * clamp(feature.volatility_score, 0.0, 3.0))
            out[asset] = clamp(raw_alpha * vol_damper, -0.55, 0.55)
        if not used_any:
            self._fallback_used.add(ticker)
        return out


def build_data_driven_embeddings_from_cache(
    cache: CausalDataCache,
    *,
    as_of_ms: int | None = None,
    cycle_id: int | None = None,
    interval_ms: int = 60_000,
    amplitude: float = 0.12,
    market_lookback: int = 96,
    funding_lookback: int = 16,
) -> tuple[dict[str, Any], DataFeatureBundle, list[str]]:
    engine = DataDrivenSignalEngine.from_cache(
        cache,
        as_of_ms=as_of_ms,
        cycle_id=cycle_id,
        interval_ms=interval_ms,
        amplitude=amplitude,
        market_lookback=market_lookback,
        funding_lookback=funding_lookback,
    )
    embeddings = engine.predict_all()
    return embeddings, engine.bundle, engine.fallback_tickers


def build_data_driven_embeddings_from_cache_path(
    path: str | Path,
    *,
    as_of_ms: int | None = None,
    cycle_id: int | None = None,
    interval_ms: int = 60_000,
    amplitude: float = 0.12,
    market_lookback: int = 96,
    funding_lookback: int = 16,
) -> tuple[dict[str, Any], DataFeatureBundle, list[str]]:
    with CausalDataCache(path) as cache:
        return build_data_driven_embeddings_from_cache(
            cache,
            as_of_ms=as_of_ms,
            cycle_id=cycle_id,
            interval_ms=interval_ms,
            amplitude=amplitude,
            market_lookback=market_lookback,
            funding_lookback=funding_lookback,
        )


def summarize_data_driven_embeddings(
    embeddings: Mapping[str, Any],
    *,
    fallback_tickers: list[str] | tuple[str, ...] = (),
) -> list[DataDrivenSummary]:
    fallback_set = set(fallback_tickers)
    summaries: list[DataDrivenSummary] = []
    for spec in config.CHALLENGES:
        ticker = str(spec["ticker"])
        vals = flatten_numeric_values(embeddings[ticker])
        summaries.append(
            DataDrivenSummary(
                ticker=ticker,
                scalar_count=len(vals),
                min_value=min(vals),
                max_value=max(vals),
                mean_value=sum(vals) / len(vals),
                std_value=std(vals),
                data_driven=ticker not in fallback_set,
                fallback_used=ticker in fallback_set,
            )
        )
    return summaries

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.features.market_features import DataFeatureBundle, build_feature_bundle
from sn123_mantis_miner.mantis_public import config
from sn123_mantis_miner.models.alpha.common import MarketContext
from sn123_mantis_miner.models.alpha.funding_xsec_alpha import predict_funding_xsec_alpha
from sn123_mantis_miner.models.alpha.lbfgs_alpha import predict_lbfgs_alpha
from sn123_mantis_miner.models.alpha.multibreakout_alpha import predict_multibreakout_alpha
from sn123_mantis_miner.models.alpha.trade_mix_alpha import predict_trade_mix_alpha
from sn123_mantis_miner.models.alpha.xsec_rank_alpha import predict_xsec_rank_alpha
from sn123_mantis_miner.models.common import BaselineContext, std
from sn123_mantis_miner.models.data_engine import DataDrivenSignalEngine
from sn123_mantis_miner.models.engine import flatten_numeric_values

ALPHA_TICKERS = frozenset({"FUNDINGXSEC", "MULTIXSEC", "MULTIBREAKOUT", "ETHLBFGS", "BTCLBFGS", "TRADEMIX"})


@dataclass(frozen=True)
class AlphaSummary:
    ticker: str
    scalar_count: int
    min_value: float
    max_value: float
    mean_value: float
    std_value: float
    alpha_enabled: bool
    fallback_used: bool


class AlphaSignalEngine:
    """Stage 9 high-priority alpha router.

    Alpha is intentionally limited to the highest-weight challenge families.
    All other challenges route through the Stage 6 data-driven baseline.  If an
    alpha lane lacks enough causal data, the Stage 6 output is used as a safe
    fallback.
    """

    def __init__(self, context: BaselineContext, bundle: DataFeatureBundle, *, enabled_tickers: Iterable[str] | None = None) -> None:
        self.context = context
        self.bundle = bundle
        self.data_engine = DataDrivenSignalEngine(context, bundle)
        self.market_context = MarketContext.from_bundle(bundle)
        self.enabled_tickers = frozenset(ALPHA_TICKERS if enabled_tickers is None else {str(t).upper() for t in enabled_tickers})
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
        market_lookback: int = 240,
        funding_lookback: int = 48,
        enabled_tickers: Iterable[str] | None = None,
    ) -> "AlphaSignalEngine":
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
        return cls(BaselineContext(cycle_id=cycle_id, amplitude=amplitude), bundle, enabled_tickers=enabled_tickers)

    @classmethod
    def from_cache_path(
        cls,
        path: str | Path,
        *,
        as_of_ms: int | None = None,
        interval_ms: int = 60_000,
        cycle_id: int | None = None,
        amplitude: float = 0.12,
        market_lookback: int = 240,
        funding_lookback: int = 48,
        enabled_tickers: Iterable[str] | None = None,
    ) -> "AlphaSignalEngine":
        with CausalDataCache(path) as cache:
            return cls.from_cache(
                cache,
                as_of_ms=as_of_ms,
                cycle_id=cycle_id,
                interval_ms=interval_ms,
                amplitude=amplitude,
                market_lookback=market_lookback,
                funding_lookback=funding_lookback,
                enabled_tickers=enabled_tickers,
            )

    @property
    def fallback_tickers(self) -> list[str]:
        return sorted(set(self._fallback_used) | set(self.data_engine.fallback_tickers))

    def predict_challenge(self, spec: Mapping[str, Any]) -> Any:
        ticker = str(spec["ticker"])
        loss_func = str(spec.get("loss_func", ""))
        assets = list(spec.get("assets") or [])
        data_pred = self.data_engine.predict_challenge(spec)

        if ticker in ALPHA_TICKERS and ticker not in self.enabled_tickers:
            return data_pred

        # Require at least some market coverage for alpha lanes.  Funding alpha
        # can run with funding-only coverage, but most lanes need candle data.
        if ticker in {"MULTIXSEC", "MULTIBREAKOUT", "TRADEMIX", "ETHLBFGS", "BTCLBFGS"} and not self.bundle.has_any_market:
            self._fallback_used.add(ticker)
            return data_pred
        if ticker == "FUNDINGXSEC" and not (self.bundle.has_any_funding or self.bundle.has_any_market):
            self._fallback_used.add(ticker)
            return data_pred

        if loss_func == "funding_xsec":
            return predict_funding_xsec_alpha(assets, self.bundle, data_pred, ctx=self.market_context, cycle_id=self.context.cycle_id)
        if loss_func == "xsec_rank":
            return predict_xsec_rank_alpha(assets, self.bundle, data_pred, ctx=self.market_context, cycle_id=self.context.cycle_id)
        if loss_func == "range_breakout_multi":
            return predict_multibreakout_alpha(assets, self.bundle, data_pred, ctx=self.market_context, cycle_id=self.context.cycle_id)
        if loss_func == "lbfgs":
            symbol = str(spec.get("price_key") or ("BTC" if ticker.startswith("BTC") else "ETH"))
            return predict_lbfgs_alpha(ticker, symbol, self.bundle, data_pred, ctx=self.market_context, cycle_id=self.context.cycle_id)
        if loss_func == "trade_mix":
            return predict_trade_mix_alpha(assets, self.bundle, data_pred, ctx=self.market_context, cycle_id=self.context.cycle_id)
        return data_pred

    def predict_all(self) -> dict[str, Any]:
        return {spec["ticker"]: self.predict_challenge(spec) for spec in config.CHALLENGES}


def build_alpha_embeddings_from_cache(
    cache: CausalDataCache,
    *,
    as_of_ms: int | None = None,
    cycle_id: int | None = None,
    interval_ms: int = 60_000,
    amplitude: float = 0.12,
    market_lookback: int = 240,
    funding_lookback: int = 48,
    enabled_tickers: Iterable[str] | None = None,
) -> tuple[dict[str, Any], DataFeatureBundle, list[str]]:
    engine = AlphaSignalEngine.from_cache(
        cache,
        as_of_ms=as_of_ms,
        cycle_id=cycle_id,
        interval_ms=interval_ms,
        amplitude=amplitude,
        market_lookback=market_lookback,
        funding_lookback=funding_lookback,
        enabled_tickers=enabled_tickers,
    )
    embeddings = engine.predict_all()
    return embeddings, engine.bundle, engine.fallback_tickers


def build_alpha_embeddings_from_cache_path(
    path: str | Path,
    *,
    as_of_ms: int | None = None,
    cycle_id: int | None = None,
    interval_ms: int = 60_000,
    amplitude: float = 0.12,
    market_lookback: int = 240,
    funding_lookback: int = 48,
    enabled_tickers: Iterable[str] | None = None,
) -> tuple[dict[str, Any], DataFeatureBundle, list[str]]:
    with CausalDataCache(path) as cache:
        return build_alpha_embeddings_from_cache(
            cache,
            as_of_ms=as_of_ms,
            cycle_id=cycle_id,
            interval_ms=interval_ms,
            amplitude=amplitude,
            market_lookback=market_lookback,
            funding_lookback=funding_lookback,
            enabled_tickers=enabled_tickers,
        )


def summarize_alpha_embeddings(embeddings: Mapping[str, Any], *, fallback_tickers: Sequence[str] = (), enabled_tickers: Iterable[str] | None = None) -> list[AlphaSummary]:
    fallback_set = set(fallback_tickers)
    enabled_set = set(ALPHA_TICKERS if enabled_tickers is None else {str(t).upper() for t in enabled_tickers})
    summaries: list[AlphaSummary] = []
    for spec in config.CHALLENGES:
        ticker = str(spec["ticker"])
        vals = flatten_numeric_values(embeddings[ticker])
        summaries.append(
            AlphaSummary(
                ticker=ticker,
                scalar_count=len(vals),
                min_value=min(vals),
                max_value=max(vals),
                mean_value=sum(vals) / len(vals),
                std_value=std(vals),
                alpha_enabled=ticker in enabled_set,
                fallback_used=ticker in fallback_set,
            )
        )
    return summaries

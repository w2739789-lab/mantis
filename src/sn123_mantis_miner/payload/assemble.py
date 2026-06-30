from __future__ import annotations

import time
from typing import Any, Dict, Iterable, List, Mapping, Optional

from sn123_mantis_miner.mantis_public import config
from sn123_mantis_miner.models.alpha import build_alpha_embeddings_from_cache_path, summarize_alpha_embeddings
from sn123_mantis_miner.models.data_engine import build_data_driven_embeddings_from_cache_path, summarize_data_driven_embeddings
from sn123_mantis_miner.models.engine import BaselineSignalEngine, summarize_embeddings

EmbeddingsDict = Dict[str, Any]
EmbeddingsList = List[Any]


def challenge_tickers() -> List[str]:
    return [c["ticker"] for c in config.CHALLENGES]


def build_baseline_embeddings_dict(
    *,
    cycle_id: Optional[int] = None,
    amplitude: float = 0.12,
) -> EmbeddingsDict:
    """Build a valid Stage 4 baseline prediction payload.

    Stage 4 replaces the single placeholder function from earlier stages with a
    model-driven all-challenge baseline.  The models are still data-independent:
    they use deterministic cycle/asset/ticker oscillators rather than live price
    or funding feeds.  This makes the submitter non-constant and protocol-safe
    while keeping alpha research separated for later stages.
    """
    if cycle_id is None:
        cycle_id = int(time.time() // 60)
    engine = BaselineSignalEngine.for_cycle(cycle_id=cycle_id, amplitude=amplitude)
    return engine.predict_all()


def build_baseline_signal_report(
    *,
    cycle_id: Optional[int] = None,
    amplitude: float = 0.12,
) -> list[dict[str, float | int | str]]:
    """Return lightweight per-challenge stats for logs/scripts."""
    embeddings = build_baseline_embeddings_dict(cycle_id=cycle_id, amplitude=amplitude)
    return [summary.__dict__ for summary in summarize_embeddings(embeddings)]


def build_data_driven_embeddings_dict(
    *,
    cache_path: str | None = None,
    as_of_ms: Optional[int] = None,
    cycle_id: Optional[int] = None,
    interval_ms: int = 60_000,
    amplitude: float = 0.12,
    market_lookback: int = 96,
    funding_lookback: int = 16,
) -> EmbeddingsDict:
    """Build Stage 6 data-driven baseline embeddings from the causal cache.

    The model reads only as-of-safe candles/funding observations.  If the cache
    is empty or a symbol is missing, the data-driven engine falls back by ticker
    to the Stage 4 deterministic baseline so the payload remains complete and
    valid.
    """
    path = cache_path or "artifacts/mantis_data.sqlite3"
    embeddings, _bundle, _fallback_tickers = build_data_driven_embeddings_from_cache_path(
        path,
        as_of_ms=as_of_ms,
        cycle_id=cycle_id,
        interval_ms=interval_ms,
        amplitude=amplitude,
        market_lookback=market_lookback,
        funding_lookback=funding_lookback,
    )
    return embeddings


def build_data_driven_signal_report(
    *,
    cache_path: str | None = None,
    as_of_ms: Optional[int] = None,
    cycle_id: Optional[int] = None,
    interval_ms: int = 60_000,
    amplitude: float = 0.12,
    market_lookback: int = 96,
    funding_lookback: int = 16,
) -> dict[str, object]:
    path = cache_path or "artifacts/mantis_data.sqlite3"
    embeddings, bundle, fallback_tickers = build_data_driven_embeddings_from_cache_path(
        path,
        as_of_ms=as_of_ms,
        cycle_id=cycle_id,
        interval_ms=interval_ms,
        amplitude=amplitude,
        market_lookback=market_lookback,
        funding_lookback=funding_lookback,
    )
    return {
        "feature_bundle": bundle.to_summary(),
        "fallback_tickers": fallback_tickers,
        "signals": [s.__dict__ for s in summarize_data_driven_embeddings(embeddings, fallback_tickers=fallback_tickers)],
    }


def build_alpha_embeddings_dict(
    *,
    cache_path: str | None = None,
    as_of_ms: Optional[int] = None,
    cycle_id: Optional[int] = None,
    interval_ms: int = 60_000,
    amplitude: float = 0.12,
    market_lookback: int = 240,
    funding_lookback: int = 48,
    enabled_tickers: Iterable[str] | None = None,
) -> EmbeddingsDict:
    """Build Stage 9 high-priority alpha embeddings from the causal cache.

    Alpha modules are limited to FUNDINGXSEC, MULTIXSEC, MULTIBREAKOUT,
    ETHLBFGS, BTCLBFGS, and TRADEMIX.  Other challenges route through the
    Stage 6 data-driven baseline.
    """
    path = cache_path or "artifacts/mantis_data.sqlite3"
    embeddings, _bundle, _fallback_tickers = build_alpha_embeddings_from_cache_path(
        path,
        as_of_ms=as_of_ms,
        cycle_id=cycle_id,
        interval_ms=interval_ms,
        amplitude=amplitude,
        market_lookback=market_lookback,
        funding_lookback=funding_lookback,
        enabled_tickers=enabled_tickers,
    )
    return embeddings


def build_alpha_signal_report(
    *,
    cache_path: str | None = None,
    as_of_ms: Optional[int] = None,
    cycle_id: Optional[int] = None,
    interval_ms: int = 60_000,
    amplitude: float = 0.12,
    market_lookback: int = 240,
    funding_lookback: int = 48,
    enabled_tickers: Iterable[str] | None = None,
) -> dict[str, object]:
    path = cache_path or "artifacts/mantis_data.sqlite3"
    embeddings, bundle, fallback_tickers = build_alpha_embeddings_from_cache_path(
        path,
        as_of_ms=as_of_ms,
        cycle_id=cycle_id,
        interval_ms=interval_ms,
        amplitude=amplitude,
        market_lookback=market_lookback,
        funding_lookback=funding_lookback,
    )
    return {
        "feature_bundle": bundle.to_summary(),
        "fallback_tickers": fallback_tickers,
        "enabled_tickers": sorted(enabled_tickers) if enabled_tickers is not None else None,
        "signals": [s.__dict__ for s in summarize_alpha_embeddings(embeddings, fallback_tickers=fallback_tickers, enabled_tickers=enabled_tickers)],
    }


def build_live_embeddings_dict(
    *,
    use_data_models: bool,
    use_alpha_models: bool = False,
    cache_path: str | None = None,
    as_of_ms: Optional[int] = None,
    cycle_id: Optional[int] = None,
    interval_ms: int = 60_000,
    amplitude: float = 0.12,
    market_lookback: int = 96,
    funding_lookback: int = 16,
    alpha_enabled_tickers: Iterable[str] | None = None,
) -> EmbeddingsDict:
    if use_alpha_models:
        return build_alpha_embeddings_dict(
            cache_path=cache_path,
            as_of_ms=as_of_ms,
            cycle_id=cycle_id,
            interval_ms=interval_ms,
            amplitude=amplitude,
            market_lookback=max(market_lookback, 240),
            funding_lookback=max(funding_lookback, 48),
            enabled_tickers=alpha_enabled_tickers,
        )
    if use_data_models:
        return build_data_driven_embeddings_dict(
            cache_path=cache_path,
            as_of_ms=as_of_ms,
            cycle_id=cycle_id,
            interval_ms=interval_ms,
            amplitude=amplitude,
            market_lookback=market_lookback,
            funding_lookback=funding_lookback,
        )
    return build_baseline_embeddings_dict(cycle_id=cycle_id, amplitude=amplitude)


def embeddings_dict_to_ordered_list(embeddings: Mapping[str, Any]) -> EmbeddingsList:
    """Convert ticker-keyed embeddings into official config.CHALLENGES order."""
    return [embeddings[c["ticker"]] for c in config.CHALLENGES]


def ordered_list_to_embeddings_dict(embeddings: List[Any]) -> EmbeddingsDict:
    """Convert official ordered-list embeddings into ticker-keyed dict."""
    if len(embeddings) != len(config.CHALLENGES):
        raise ValueError(
            f"Expected {len(config.CHALLENGES)} challenge entries, got {len(embeddings)}"
        )
    return {spec["ticker"]: value for spec, value in zip(config.CHALLENGES, embeddings)}

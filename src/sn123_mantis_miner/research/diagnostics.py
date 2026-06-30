from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Sequence

from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.coverage import DataCoverageReport, build_data_coverage_report
from sn123_mantis_miner.data.schemas import MS_PER_MINUTE
from sn123_mantis_miner.features.market_features import DataFeatureBundle, build_feature_bundle
from sn123_mantis_miner.models.alpha import build_alpha_embeddings_from_cache
from sn123_mantis_miner.models.data_engine import build_data_driven_embeddings_from_cache
from sn123_mantis_miner.models.engine import flatten_numeric_values
from sn123_mantis_miner.payload.validate import validate_embeddings


@dataclass(frozen=True)
class FeatureDiagnosticReport:
    ok: bool
    as_of_ms: int
    coverage: dict[str, object]
    feature_summary: dict[str, object]
    warnings: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, object]:
        return {
            "ok": self.ok,
            "as_of_ms": self.as_of_ms,
            "coverage": self.coverage,
            "feature_summary": self.feature_summary,
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class SignalDiagnosticReport:
    ok: bool
    model_mode: str
    evaluation_times_ms: tuple[int, ...]
    payload_valid_rate: float
    challenge_stats: tuple[dict[str, object], ...]
    warnings: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, object]:
        return {
            "ok": self.ok,
            "model_mode": self.model_mode,
            "evaluation_times_ms": list(self.evaluation_times_ms),
            "payload_valid_rate": self.payload_valid_rate,
            "challenge_stats": list(self.challenge_stats),
            "warnings": list(self.warnings),
        }


def _stats(values: Sequence[float]) -> dict[str, float | int | None]:
    if not values:
        return {"count": 0, "mean": None, "std": None, "min": None, "max": None}
    return {
        "count": len(values),
        "mean": sum(values) / len(values),
        "std": statistics.pstdev(values) if len(values) > 1 else 0.0,
        "min": min(values),
        "max": max(values),
    }


def diagnose_features(
    cache: CausalDataCache,
    *,
    as_of_ms: int,
    interval_ms: int = MS_PER_MINUTE,
    market_lookback: int = 240,
    funding_lookback: int = 48,
    max_candle_age_ms: int = 180_000,
    max_funding_age_ms: int = 86_400_000,
) -> FeatureDiagnosticReport:
    coverage: DataCoverageReport = build_data_coverage_report(
        cache,
        as_of_ms=as_of_ms,
        interval_ms=interval_ms,
        max_candle_age_ms=max_candle_age_ms,
        max_funding_age_ms=max_funding_age_ms,
    )
    bundle: DataFeatureBundle = build_feature_bundle(
        cache,
        as_of_ms=as_of_ms,
        interval_ms=interval_ms,
        market_lookback=market_lookback,
        funding_lookback=funding_lookback,
    )
    market_trend = [f.trend_score for f in bundle.market.values()]
    market_vol = [f.volatility_score for f in bundle.market.values()]
    market_age = [float(f.age_ms or 0) for f in bundle.market.values()]
    funding_level = [f.funding_level_score for f in bundle.funding.values()]
    funding_age = [float(f.age_ms or 0) for f in bundle.funding.values()]
    warnings: list[str] = []
    if coverage.market_coverage < 0.80:
        warnings.append(f"low market coverage: {coverage.market_coverage:.3f}")
    if coverage.funding_coverage < 0.50:
        warnings.append(f"low funding coverage: {coverage.funding_coverage:.3f}")
    return FeatureDiagnosticReport(
        ok=coverage.ok,
        as_of_ms=as_of_ms,
        coverage=coverage.to_dict(),
        feature_summary={
            "market_count": len(bundle.market),
            "funding_count": len(bundle.funding),
            "market_trend_score": _stats(market_trend),
            "market_volatility_score": _stats(market_vol),
            "market_age_ms": _stats(market_age),
            "funding_level_score": _stats(funding_level),
            "funding_age_ms": _stats(funding_age),
        },
        warnings=tuple(warnings),
    )


def diagnose_signals(
    cache: CausalDataCache,
    *,
    evaluation_times_ms: Sequence[int],
    model_mode: str = "alpha",
    interval_ms: int = MS_PER_MINUTE,
    amplitude: float = 0.12,
    market_lookback: int = 240,
    funding_lookback: int = 48,
    enabled_alpha_tickers: Iterable[str] | None = None,
    min_std: float = 1e-8,
) -> SignalDiagnosticReport:
    by_ticker: dict[str, list[float]] = {}
    valid = 0
    warnings: list[str] = []
    builder = build_alpha_embeddings_from_cache if model_mode == "alpha" else build_data_driven_embeddings_from_cache
    for as_of_ms in evaluation_times_ms:
        if model_mode == "alpha":
            payload, _bundle, _fallback = builder(
                cache,
                as_of_ms=as_of_ms,
                cycle_id=int(as_of_ms // interval_ms),
                interval_ms=interval_ms,
                amplitude=amplitude,
                market_lookback=market_lookback,
                funding_lookback=funding_lookback,
                enabled_tickers=enabled_alpha_tickers,
            )
        else:
            payload, _bundle, _fallback = builder(
                cache,
                as_of_ms=as_of_ms,
                cycle_id=int(as_of_ms // interval_ms),
                interval_ms=interval_ms,
                amplitude=amplitude,
                market_lookback=market_lookback,
                funding_lookback=funding_lookback,
            )
        validation = validate_embeddings(payload)
        if validation.ok:
            valid += 1
        else:
            warnings.extend(validation.errors[:3])
        for ticker, value in payload.items():
            by_ticker.setdefault(ticker, []).extend(flatten_numeric_values(value))
    rows: list[dict[str, object]] = []
    for ticker, values in sorted(by_ticker.items()):
        s = _stats(values)
        low_var = bool((s["std"] or 0.0) < min_std)
        if low_var:
            warnings.append(f"{ticker} low diagnostic std")
        rows.append({"ticker": ticker, **s, "low_variance": low_var})
    payload_valid_rate = 1.0 if not evaluation_times_ms else valid / len(evaluation_times_ms)
    return SignalDiagnosticReport(
        ok=payload_valid_rate == 1.0 and not any(row["low_variance"] for row in rows),
        model_mode=model_mode,
        evaluation_times_ms=tuple(int(t) for t in evaluation_times_ms),
        payload_valid_rate=payload_valid_rate,
        challenge_stats=tuple(rows),
        warnings=tuple(warnings[:100]),
    )

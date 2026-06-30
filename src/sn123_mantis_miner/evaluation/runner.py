from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.schemas import MS_PER_MINUTE
from sn123_mantis_miner.evaluation.cache_depth import adaptive_backtest_times
from sn123_mantis_miner.evaluation.labels import LabeledPrediction, build_challenge_examples, max_horizon_bars
from sn123_mantis_miner.evaluation.metrics import (
    MetricSummary,
    accuracy_from_scores,
    binary_auc,
    binary_log_loss,
    mean,
    multiclass_accuracy,
    multiclass_log_loss,
    sharpe,
    spearman,
    std,
)
from sn123_mantis_miner.evaluation.windows import build_walk_forward_windows
from sn123_mantis_miner.mantis_public import config
from sn123_mantis_miner.models.alpha import build_alpha_embeddings_from_cache
from sn123_mantis_miner.models.data_engine import build_data_driven_embeddings_from_cache
from sn123_mantis_miner.payload.validate import validate_embeddings


@dataclass(frozen=True)
class BacktestConfig:
    cache_path: Path
    interval_ms: int = MS_PER_MINUTE
    anchor_symbol: str = "BTC"
    max_samples: int = 48
    stride_bars: int = 10
    warmup_bars: int = 120
    start_ms: int | None = None
    end_ms: int | None = None
    amplitude: float = 0.12
    market_lookback: int = 96
    funding_lookback: int = 16
    model_name: str = "stage6_data_baseline"
    model_version: str = "local"
    model_mode: str = "data"  # data | alpha


@dataclass(frozen=True)
class ChallengeResult:
    ticker: str
    loss_func: str
    weight: float
    samples: int
    metric: MetricSummary
    windows_with_samples: int
    fallback_used: bool = False

    def to_dict(self) -> dict[str, object]:
        return {
            "ticker": self.ticker,
            "loss_func": self.loss_func,
            "weight": self.weight,
            "samples": self.samples,
            "windows_with_samples": self.windows_with_samples,
            "fallback_used": self.fallback_used,
            "metric": self.metric.to_dict(),
            "main_score": self.metric.main_score(),
        }


@dataclass(frozen=True)
class BacktestReport:
    created_at_ms: int
    model_name: str
    model_version: str
    cache_path: str
    config: dict[str, object]
    evaluation_times_ms: tuple[int, ...]
    windows: tuple[dict[str, object], ...]
    challenge_results: tuple[ChallengeResult, ...]
    payload_valid_rate: float
    validation_errors: tuple[str, ...] = field(default_factory=tuple)

    @property
    def challenge_map(self) -> dict[str, ChallengeResult]:
        return {r.ticker: r for r in self.challenge_results}

    def aggregate_score(self) -> float | None:
        total_weight = 0.0
        total = 0.0
        for result in self.challenge_results:
            score = result.metric.main_score()
            if score is None or result.samples <= 0:
                continue
            weight = max(0.0, result.weight)
            total += weight * score
            total_weight += weight
        if total_weight <= 0:
            return None
        return total / total_weight

    def to_dict(self) -> dict[str, object]:
        return {
            "created_at_ms": self.created_at_ms,
            "model_name": self.model_name,
            "model_version": self.model_version,
            "cache_path": self.cache_path,
            "config": self.config,
            "evaluation_times_ms": list(self.evaluation_times_ms),
            "windows": list(self.windows),
            "payload_valid_rate": self.payload_valid_rate,
            "validation_errors": list(self.validation_errors),
            "aggregate_score": self.aggregate_score(),
            "challenge_results": [r.to_dict() for r in self.challenge_results],
        }

    def write_json(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2, sort_keys=True), encoding="utf-8")

    @classmethod
    def from_json(cls, path: str | Path) -> "BacktestReport":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        results = []
        for item in raw.get("challenge_results", []):
            metric_raw = item.get("metric", {})
            metric = MetricSummary(
                samples=int(metric_raw.get("samples") or item.get("samples") or 0),
                auc=metric_raw.get("auc"),
                accuracy=metric_raw.get("accuracy"),
                log_loss=metric_raw.get("log_loss"),
                spearman=metric_raw.get("spearman"),
                mean_pnl=metric_raw.get("mean_pnl"),
                sharpe=metric_raw.get("sharpe"),
                mean_score=metric_raw.get("mean_score"),
                score_std=metric_raw.get("score_std"),
            )
            results.append(
                ChallengeResult(
                    ticker=str(item["ticker"]),
                    loss_func=str(item.get("loss_func") or ""),
                    weight=float(item.get("weight") or 0.0),
                    samples=int(item.get("samples") or metric.samples),
                    windows_with_samples=int(item.get("windows_with_samples") or 0),
                    fallback_used=bool(item.get("fallback_used") or False),
                    metric=metric,
                )
            )
        return cls(
            created_at_ms=int(raw.get("created_at_ms") or 0),
            model_name=str(raw.get("model_name") or "unknown"),
            model_version=str(raw.get("model_version") or "unknown"),
            cache_path=str(raw.get("cache_path") or path),
            config=dict(raw.get("config") or {}),
            evaluation_times_ms=tuple(int(t) for t in raw.get("evaluation_times_ms") or []),
            windows=tuple(dict(w) for w in raw.get("windows") or []),
            challenge_results=tuple(results),
            payload_valid_rate=float(raw.get("payload_valid_rate") or 0.0),
            validation_errors=tuple(str(e) for e in raw.get("validation_errors") or []),
        )


def _metric_for_examples(loss_func: str, examples: Sequence[LabeledPrediction]) -> MetricSummary:
    samples = len(examples)
    scores = [float(e.score) for e in examples if e.score is not None]
    labels = [int(e.label) for e in examples if e.score is not None]
    probs = [e.probabilities for e in examples if e.probabilities is not None]
    class_labels = [int(e.label) for e in examples if e.probabilities is not None]
    pnl = [float(e.pnl) for e in examples if e.pnl is not None]
    returns = [float(e.future_return) for e in examples if e.future_return is not None]

    auc = accuracy = log_loss = rank_corr = mean_pnl = pnl_sharpe = None
    if loss_func in {"binary", "range_breakout_multi", "xsec_rank", "funding_xsec"} and scores and labels:
        auc = binary_auc(scores, labels)
        accuracy = accuracy_from_scores(scores, labels, threshold=0.5 if loss_func == "range_breakout_multi" else 0.0)
        if loss_func == "range_breakout_multi":
            log_loss = binary_log_loss(scores, labels)
        if loss_func in {"xsec_rank", "funding_xsec"} and returns:
            rank_corr = spearman(scores, returns)
    elif loss_func in {"hitfirst", "lbfgs"} and probs and class_labels:
        accuracy = multiclass_accuracy(probs, class_labels)
        log_loss = multiclass_log_loss(probs, class_labels)
    elif loss_func == "trade_mix" and pnl:
        mean_pnl = mean(pnl)
        pnl_sharpe = sharpe(pnl)
        rank_corr = spearman(scores, returns) if scores and returns else None

    return MetricSummary(
        samples=samples,
        auc=auc,
        accuracy=accuracy,
        log_loss=log_loss,
        spearman=rank_corr,
        mean_pnl=mean_pnl,
        sharpe=pnl_sharpe,
        mean_score=mean(scores) if scores else None,
        score_std=std(scores) if scores else None,
    )


def run_backtest(cfg: BacktestConfig) -> BacktestReport:
    with CausalDataCache(cfg.cache_path) as cache:
        warmup_bars, horizon, eval_times = adaptive_backtest_times(
            cache,
            anchor_symbol=cfg.anchor_symbol,
            interval_ms=cfg.interval_ms,
            warmup_bars=cfg.warmup_bars,
            horizon_bars=max_horizon_bars(),
            max_samples=cfg.max_samples,
            stride_bars=cfg.stride_bars,
        )
        windows = build_walk_forward_windows(eval_times, train_points=max(2, min(24, len(eval_times) // 2 or 1)), test_points=max(1, min(8, len(eval_times) or 1)))
        examples_by_ticker: dict[str, list[LabeledPrediction]] = {str(spec["ticker"]): [] for spec in config.CHALLENGES}
        fallback_tickers: set[str] = set()
        valid_payloads = 0
        validation_errors: list[str] = []

        for idx, as_of_ms in enumerate(eval_times):
            builder = build_alpha_embeddings_from_cache if cfg.model_mode == "alpha" else build_data_driven_embeddings_from_cache
            payload, bundle, fallback = builder(
                cache,
                as_of_ms=as_of_ms,
                cycle_id=int(as_of_ms // cfg.interval_ms),
                interval_ms=cfg.interval_ms,
                amplitude=cfg.amplitude,
                market_lookback=cfg.market_lookback,
                funding_lookback=cfg.funding_lookback,
            )
            bundle.require_no_future_leakage()
            fallback_tickers.update(fallback)
            validation = validate_embeddings(payload)
            if validation.ok:
                valid_payloads += 1
            else:
                validation_errors.extend(f"{as_of_ms}: {err}" for err in validation.errors)
                continue
            for spec in config.CHALLENGES:
                ticker = str(spec["ticker"])
                examples = build_challenge_examples(
                    cache,
                    spec,
                    payload[ticker],
                    as_of_ms=as_of_ms,
                    interval_ms=cfg.interval_ms,
                )
                examples_by_ticker[ticker].extend(examples)

        challenge_results: list[ChallengeResult] = []
        for spec in config.CHALLENGES:
            ticker = str(spec["ticker"])
            examples = examples_by_ticker[ticker]
            metric = _metric_for_examples(str(spec.get("loss_func") or ""), examples)
            windows_with_samples = sum(
                1
                for window in windows
                if any(window.test_start_ms <= e.as_of_ms <= window.test_end_ms for e in examples)
            )
            challenge_results.append(
                ChallengeResult(
                    ticker=ticker,
                    loss_func=str(spec.get("loss_func") or ""),
                    weight=float(spec.get("weight") or 0.0),
                    samples=len(examples),
                    metric=metric,
                    windows_with_samples=windows_with_samples,
                    fallback_used=ticker in fallback_tickers,
                )
            )

    return BacktestReport(
        created_at_ms=int(time.time() * 1000),
        model_name=cfg.model_name,
        model_version=cfg.model_version,
        cache_path=str(cfg.cache_path),
        config={
            "interval_ms": cfg.interval_ms,
            "anchor_symbol": cfg.anchor_symbol,
            "max_samples": cfg.max_samples,
            "stride_bars": cfg.stride_bars,
            "warmup_bars": warmup_bars,
            "horizon_bars": horizon,
            "amplitude": cfg.amplitude,
            "market_lookback": cfg.market_lookback,
            "funding_lookback": cfg.funding_lookback,
            "model_mode": cfg.model_mode,
        },
        evaluation_times_ms=tuple(eval_times),
        windows=tuple(w.to_dict() for w in windows),
        challenge_results=tuple(challenge_results),
        payload_valid_rate=1.0 if not eval_times else valid_payloads / len(eval_times),
        validation_errors=tuple(validation_errors[:100]),
    )

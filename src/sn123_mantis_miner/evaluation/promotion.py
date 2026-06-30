from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from sn123_mantis_miner.evaluation.registry import compare_reports
from sn123_mantis_miner.evaluation.runner import BacktestReport


@dataclass(frozen=True)
class PromotionRules:
    min_payload_valid_rate: float = 1.0
    min_total_eval_times: int = 8
    min_samples_per_challenge: int = 4
    max_fallback_challenges: int = 4
    min_aggregate_delta: float = -0.01
    max_regressed_challenges: int = 4
    min_auc_for_binary: float = 0.45
    min_accuracy_for_multiclass: float = 0.18


@dataclass(frozen=True)
class PromotionDecision:
    ok: bool
    reasons: tuple[str, ...]
    comparison: dict[str, object] | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "ok": self.ok,
            "reasons": list(self.reasons),
            "comparison": self.comparison,
        }


def evaluate_promotion(
    candidate: BacktestReport,
    *,
    baseline: BacktestReport | None = None,
    rules: PromotionRules = PromotionRules(),
) -> PromotionDecision:
    reasons: list[str] = []
    if candidate.payload_valid_rate < rules.min_payload_valid_rate:
        reasons.append(f"payload_valid_rate {candidate.payload_valid_rate:.3f} < {rules.min_payload_valid_rate:.3f}")
    if len(candidate.evaluation_times_ms) < rules.min_total_eval_times:
        reasons.append(f"evaluation_times {len(candidate.evaluation_times_ms)} < {rules.min_total_eval_times}")
    fallback_count = sum(1 for result in candidate.challenge_results if result.fallback_used)
    if fallback_count > rules.max_fallback_challenges:
        reasons.append(f"fallback_challenges {fallback_count} > {rules.max_fallback_challenges}")
    for result in candidate.challenge_results:
        # Funding can be unavailable in short test caches; require all others by default.
        if result.loss_func != "funding_xsec" and result.samples < rules.min_samples_per_challenge:
            reasons.append(f"{result.ticker} samples {result.samples} < {rules.min_samples_per_challenge}")
        if result.loss_func in {"binary", "range_breakout_multi", "xsec_rank"}:
            if result.metric.auc is not None and result.metric.auc < rules.min_auc_for_binary:
                reasons.append(f"{result.ticker} auc {result.metric.auc:.3f} < {rules.min_auc_for_binary:.3f}")
        if result.loss_func in {"hitfirst", "lbfgs"}:
            if result.metric.accuracy is not None and result.metric.accuracy < rules.min_accuracy_for_multiclass:
                reasons.append(f"{result.ticker} accuracy {result.metric.accuracy:.3f} < {rules.min_accuracy_for_multiclass:.3f}")

    comparison = None
    if baseline is not None:
        comparison = compare_reports(candidate, baseline)
        delta = comparison.get("aggregate_delta")
        if delta is not None and float(delta) < rules.min_aggregate_delta:
            reasons.append(f"aggregate_delta {float(delta):.4f} < {rules.min_aggregate_delta:.4f}")
        regressed = int(comparison.get("regressed_challenges") or 0)
        if regressed > rules.max_regressed_challenges:
            reasons.append(f"regressed_challenges {regressed} > {rules.max_regressed_challenges}")

    return PromotionDecision(ok=not reasons, reasons=tuple(reasons), comparison=comparison)

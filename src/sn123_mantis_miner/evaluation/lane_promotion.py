from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Mapping, Sequence

from sn123_mantis_miner.evaluation.runner import BacktestReport, ChallengeResult

ALPHA_LANE_TICKERS: dict[str, tuple[str, ...]] = {
    "FUNDINGXSEC": ("FUNDINGXSEC",),
    "MULTIXSEC": ("MULTIXSEC",),
    "MULTIBREAKOUT": ("MULTIBREAKOUT",),
    "LBFGS": ("ETHLBFGS", "BTCLBFGS"),
    "TRADEMIX": ("TRADEMIX",),
}

ALPHA_TICKER_TO_LANE: dict[str, str] = {
    ticker: lane for lane, tickers in ALPHA_LANE_TICKERS.items() for ticker in tickers
}


def expand_lanes(items: Iterable[str] | None) -> tuple[str, ...]:
    """Expand lane names or ticker names into alpha ticker names."""
    if items is None:
        return tuple(sorted(ALPHA_TICKER_TO_LANE))
    tickers: set[str] = set()
    for item in items:
        name = str(item).strip().upper()
        if not name:
            continue
        if name == "ALL" or name == "AUTO":
            tickers.update(ALPHA_TICKER_TO_LANE)
        elif name in ALPHA_LANE_TICKERS:
            tickers.update(ALPHA_LANE_TICKERS[name])
        elif name in ALPHA_TICKER_TO_LANE:
            tickers.add(name)
        else:
            raise ValueError(f"Unknown alpha lane/ticker: {item!r}")
    return tuple(sorted(tickers))


def lane_names_for_tickers(tickers: Iterable[str]) -> tuple[str, ...]:
    names = {ALPHA_TICKER_TO_LANE[str(t).upper()] for t in tickers if str(t).upper() in ALPHA_TICKER_TO_LANE}
    return tuple(sorted(names))


@dataclass(frozen=True)
class LanePromotionRules:
    min_payload_valid_rate: float = 1.0
    min_samples_per_ticker: int = 4
    max_fallback_tickers_per_lane: int = 0
    min_lane_delta: float = -0.005
    min_ticker_delta: float = -0.020
    require_candidate_score: bool = True


@dataclass(frozen=True)
class LaneDecision:
    lane: str
    tickers: tuple[str, ...]
    ok: bool
    reasons: tuple[str, ...]
    candidate_score: float | None
    baseline_score: float | None
    delta: float | None
    ticker_rows: tuple[dict[str, object], ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, object]:
        return {
            "lane": self.lane,
            "tickers": list(self.tickers),
            "ok": self.ok,
            "reasons": list(self.reasons),
            "candidate_score": self.candidate_score,
            "baseline_score": self.baseline_score,
            "delta": self.delta,
            "ticker_rows": list(self.ticker_rows),
        }


@dataclass(frozen=True)
class LanePromotionReport:
    ok: bool
    created_at_ms: int
    candidate_model: str
    baseline_model: str | None
    approved_lanes: tuple[str, ...]
    approved_tickers: tuple[str, ...]
    decisions: tuple[LaneDecision, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "ok": self.ok,
            "approved": self.ok,
            "promoted": self.ok,
            "created_at_ms": self.created_at_ms,
            "candidate_model": self.candidate_model,
            "baseline_model": self.baseline_model,
            "approved_lanes": list(self.approved_lanes),
            "approved_tickers": list(self.approved_tickers),
            "decisions": [d.to_dict() for d in self.decisions],
        }

    def write_json(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2, sort_keys=True), encoding="utf-8")


def _weighted_score(results: Sequence[ChallengeResult]) -> float | None:
    total = 0.0
    weight = 0.0
    for result in results:
        score = result.metric.main_score()
        if score is None or result.samples <= 0:
            continue
        w = max(0.0, result.weight)
        total += w * score
        weight += w
    if weight <= 0:
        return None
    return total / weight


def evaluate_lane_promotions(
    candidate: BacktestReport,
    *,
    baseline: BacktestReport | None = None,
    lanes: Iterable[str] | None = None,
    rules: LanePromotionRules = LanePromotionRules(),
) -> LanePromotionReport:
    selected_tickers = set(expand_lanes(lanes))
    selected_lanes = [lane for lane, tickers in ALPHA_LANE_TICKERS.items() if selected_tickers.intersection(tickers)]
    decisions: list[LaneDecision] = []
    for lane in selected_lanes:
        tickers = tuple(t for t in ALPHA_LANE_TICKERS[lane] if t in selected_tickers)
        cand_results = [candidate.challenge_map[t] for t in tickers if t in candidate.challenge_map]
        base_results = [] if baseline is None else [baseline.challenge_map[t] for t in tickers if t in baseline.challenge_map]
        reasons: list[str] = []
        rows: list[dict[str, object]] = []
        if candidate.payload_valid_rate < rules.min_payload_valid_rate:
            reasons.append(f"candidate payload_valid_rate {candidate.payload_valid_rate:.3f} < {rules.min_payload_valid_rate:.3f}")
        if len(cand_results) != len(tickers):
            missing = sorted(set(tickers) - set(candidate.challenge_map))
            reasons.append(f"missing candidate results: {','.join(missing)}")
        fallback_count = 0
        for ticker in tickers:
            cand = candidate.challenge_map.get(ticker)
            base = baseline.challenge_map.get(ticker) if baseline is not None else None
            cand_score = None if cand is None else cand.metric.main_score()
            base_score = None if base is None else base.metric.main_score()
            delta = None if cand_score is None or base_score is None else cand_score - base_score
            rows.append(
                {
                    "ticker": ticker,
                    "candidate_score": cand_score,
                    "baseline_score": base_score,
                    "delta": delta,
                    "candidate_samples": None if cand is None else cand.samples,
                    "baseline_samples": None if base is None else base.samples,
                    "fallback_used": None if cand is None else cand.fallback_used,
                }
            )
            if cand is None:
                continue
            if cand.fallback_used:
                fallback_count += 1
            if cand.samples < rules.min_samples_per_ticker:
                reasons.append(f"{ticker} samples {cand.samples} < {rules.min_samples_per_ticker}")
            if rules.require_candidate_score and cand_score is None:
                reasons.append(f"{ticker} candidate_score is None")
            if delta is not None and delta < rules.min_ticker_delta:
                reasons.append(f"{ticker} delta {delta:.4f} < {rules.min_ticker_delta:.4f}")
        if fallback_count > rules.max_fallback_tickers_per_lane:
            reasons.append(f"fallback_tickers {fallback_count} > {rules.max_fallback_tickers_per_lane}")

        cand_lane_score = _weighted_score(cand_results)
        base_lane_score = _weighted_score(base_results) if baseline is not None else None
        lane_delta = None if cand_lane_score is None or base_lane_score is None else cand_lane_score - base_lane_score
        if lane_delta is not None and lane_delta < rules.min_lane_delta:
            reasons.append(f"lane_delta {lane_delta:.4f} < {rules.min_lane_delta:.4f}")
        decisions.append(
            LaneDecision(
                lane=lane,
                tickers=tickers,
                ok=not reasons,
                reasons=tuple(reasons),
                candidate_score=cand_lane_score,
                baseline_score=base_lane_score,
                delta=lane_delta,
                ticker_rows=tuple(rows),
            )
        )

    approved_tickers = tuple(sorted(t for d in decisions if d.ok for t in d.tickers))
    approved_lanes = lane_names_for_tickers(approved_tickers)
    return LanePromotionReport(
        ok=bool(approved_tickers),
        created_at_ms=int(time.time() * 1000),
        candidate_model=candidate.model_version,
        baseline_model=None if baseline is None else baseline.model_version,
        approved_lanes=approved_lanes,
        approved_tickers=approved_tickers,
        decisions=tuple(decisions),
    )

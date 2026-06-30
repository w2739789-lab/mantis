from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.evaluation.cache_depth import assess_cache_depth
from sn123_mantis_miner.evaluation.lane_promotion import ALPHA_TICKER_TO_LANE, LanePromotionReport
from sn123_mantis_miner.evaluation.research_backlog import build_research_backlog
from sn123_mantis_miner.evaluation.runner import BacktestReport
from sn123_mantis_miner.mantis_public import config as mantis_config
from sn123_mantis_miner.settings import Settings


@dataclass(frozen=True)
class CompetitiveReadinessReport:
    ok: bool
    score: int
    competitive: bool
    generated_at_ms: int
    hotkey: str | None
    blockers: tuple[str, ...]
    recommendations: tuple[str, ...]
    cache_depth: dict[str, Any]
    backtest: dict[str, Any]
    alpha_promotion: dict[str, Any] | None
    backlog: dict[str, Any]
    datalog: dict[str, Any]

    def to_dict(self) -> dict[str, object]:
        return {
            "ok": self.ok,
            "score": self.score,
            "competitive": self.competitive,
            "generated_at_ms": self.generated_at_ms,
            "hotkey": self.hotkey,
            "blockers": list(self.blockers),
            "recommendations": list(self.recommendations),
            "cache_depth": self.cache_depth,
            "backtest": self.backtest,
            "alpha_promotion": self.alpha_promotion,
            "backlog": self.backlog,
            "datalog": self.datalog,
        }

    def write_json(self, path: str | Path) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(self.to_dict(), indent=2, sort_keys=True), encoding="utf-8")


def _load_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def _p0_alpha_weight_share() -> float:
    total = float(sum(c["weight"] for c in mantis_config.CHALLENGES))
    p0 = 0.0
    for spec in mantis_config.CHALLENGES:
        ticker = str(spec["ticker"])
        if ticker in ALPHA_TICKER_TO_LANE:
            share = 100.0 * float(spec["weight"]) / total
            if share >= 12.0:
                p0 += float(spec["weight"])
    return 100.0 * p0 / total if total > 0 else 0.0


def _datalog_competitive(datalog: Mapping[str, Any] | None, *, min_delta: float = 0.0) -> bool:
    if not datalog:
        return False
    comparison = datalog.get("comparison") or {}
    delta = comparison.get("delta_general")
    if delta is None:
        return False
    return float(delta) > min_delta


def build_competitive_readiness_report(
    settings: Settings,
    *,
    data_backtest: BacktestReport | None = None,
    alpha_backtest: BacktestReport | None = None,
    alpha_promotion: LanePromotionReport | None = None,
    observe_replay_path: Path | None = None,
    data_replay_path: Path | None = None,
    alpha_replay_path: Path | None = None,
    min_datalog_delta: float = 0.0,
    min_competitive_score: int = 70,
) -> CompetitiveReadinessReport:
    blockers: list[str] = []
    recommendations: list[str] = []
    score = 0

    with CausalDataCache(settings.data_cache_path) as cache:
        depth = assess_cache_depth(cache, anchor_symbol="BTC", interval_ms=settings.market_candle_interval_ms)
    cache_depth = depth.to_dict()

    if depth.candle_count == 0:
        blockers.append("Data cache is empty; start mantis-data-worker.service on Linux VPS.")
    elif not depth.sufficient_for_backtest:
        blockers.append(
            f"Cache too shallow for backtests ({depth.candle_count} BTC candles). "
            "Run data worker until >=12h of 1m candles are available."
        )
        recommendations.append("On VPS: systemctl start mantis-data-worker.service and wait for cache growth.")
    else:
        score += 15
    if depth.sufficient_for_competitive_backtest:
        score += 10

    backtest_info: dict[str, Any] = {
        "data_aggregate_score": None if data_backtest is None else data_backtest.aggregate_score(),
        "alpha_aggregate_score": None if alpha_backtest is None else alpha_backtest.aggregate_score(),
        "data_eval_times": 0 if data_backtest is None else len(data_backtest.evaluation_times_ms),
        "alpha_eval_times": 0 if alpha_backtest is None else len(alpha_backtest.evaluation_times_ms),
    }
    if data_backtest is not None and len(data_backtest.evaluation_times_ms) > 0:
        score += 15
        if data_backtest.aggregate_score() is not None:
            score += 10
    if alpha_backtest is not None and len(alpha_backtest.evaluation_times_ms) > 0:
        score += 10
        if alpha_backtest.aggregate_score() is not None:
            score += 5

    promotion_info: dict[str, Any] | None = None
    if alpha_promotion is not None:
        promotion_info = alpha_promotion.to_dict()
        if alpha_promotion.ok and alpha_promotion.approved_lanes:
            score += 20
        else:
            blockers.append("Alpha lanes are not promoted; enable only gated alpha after positive backtest deltas.")
            recommendations.append(
                "Run: ./scripts/promote_competitive_profile.sh after cache is fresh on VPS."
            )

    gate_path = Path(settings.alpha_gate_path)
    gate_data = _load_json(gate_path)
    gate_approved = bool(gate_data and (gate_data.get("ok") or gate_data.get("approved")))
    if gate_approved:
        score += 10
    elif gate_path.is_file():
        recommendations.append("Alpha gate exists but no lanes approved; improve alpha signals before enabling live alpha.")
    else:
        recommendations.append("Write artifacts/alpha_deployment_gate.json via promote_competitive_profile.sh.")

    observe = _load_json(observe_replay_path) if observe_replay_path else None
    data_cf = _load_json(data_replay_path) if data_replay_path else None
    alpha_cf = _load_json(alpha_replay_path) if alpha_replay_path else None
    datalog_info = {
        "observe_available": observe is not None and bool(observe.get("ok")),
        "data_counterfactual_available": data_cf is not None and bool(data_cf.get("ok")),
        "alpha_counterfactual_available": alpha_cf is not None and bool(alpha_cf.get("ok")),
        "data_delta_general": None if not data_cf else (data_cf.get("comparison") or {}).get("delta_general"),
        "alpha_delta_general": None if not alpha_cf else (alpha_cf.get("comparison") or {}).get("delta_general"),
    }
    if observe and observe.get("ok"):
        score += 10
    if _datalog_competitive(data_cf, min_delta=min_datalog_delta):
        score += 10
    if _datalog_competitive(alpha_cf, min_delta=min_datalog_delta):
        score += 15
    else:
        recommendations.append(
            "Run competitiveness_checklist.sh on VPS for validator-aligned datalog counterfactual replays."
        )

    backlog = build_research_backlog(
        hotkey=settings.hotkey,
        cache_path=settings.data_cache_path,
        data_worker_heartbeat_path=settings.data_worker_heartbeat_path,
        alpha_gate_path=gate_path,
        datalog_replay_path=observe_replay_path or Path("artifacts/datalog_replay_report.json"),
        data_replay_path=data_replay_path,
        alpha_replay_path=alpha_replay_path,
    )
    improving = sum(1 for item in backlog.items if item.status == "improving")
    if improving > 0:
        score += min(15, improving * 3)

    if settings.use_alpha_models and settings.alpha_require_gate and gate_path.is_file():
        score += 5
    elif settings.use_alpha_models and not gate_approved:
        blockers.append("MANTIS_USE_ALPHA_MODELS=true without an approved alpha gate is unsafe for competitiveness.")

    score = max(0, min(100, score))
    p0_share = _p0_alpha_weight_share()
    competitive = (
        score >= min_competitive_score
        and not blockers
        and depth.sufficient_for_competitive_backtest
        and (alpha_promotion is not None and alpha_promotion.ok or gate_approved)
        and (_datalog_competitive(alpha_cf, min_delta=min_datalog_delta) or _datalog_competitive(data_cf, min_delta=min_datalog_delta))
    )

    if not competitive and p0_share >= 60.0:
        recommendations.append(
            f"~{p0_share:.0f}% of emissions weight is on alpha lanes; prioritize MULTIBREAKOUT, TRADEMIX, FUNDINGXSEC."
        )

    return CompetitiveReadinessReport(
        ok=score >= min_competitive_score and not blockers,
        score=score,
        competitive=competitive,
        generated_at_ms=int(time.time() * 1000),
        hotkey=settings.hotkey or None,
        blockers=tuple(blockers),
        recommendations=tuple(dict.fromkeys(recommendations)),
        cache_depth=cache_depth,
        backtest=backtest_info,
        alpha_promotion=promotion_info,
        backlog=backlog.to_dict(),
        datalog=datalog_info,
    )

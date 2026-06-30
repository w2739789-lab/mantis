from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from sn123_mantis_miner.evaluation.lane_promotion import ALPHA_TICKER_TO_LANE
from sn123_mantis_miner.mantis_public import config as mantis_config


@dataclass(frozen=True)
class LaneResearchItem:
    rank: int
    ticker: str
    lane: str | None
    emission_share_pct: float
    weight: float
    priority: str
    model_track: str
    status: str
    actions: tuple[str, ...]
    observed_salience: float | None = None
    counterfactual_delta: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "rank": self.rank,
            "ticker": self.ticker,
            "lane": self.lane,
            "emission_share_pct": self.emission_share_pct,
            "weight": self.weight,
            "priority": self.priority,
            "model_track": self.model_track,
            "status": self.status,
            "actions": list(self.actions),
            "observed_salience": self.observed_salience,
            "counterfactual_delta": self.counterfactual_delta,
        }


@dataclass(frozen=True)
class ResearchBacklogReport:
    generated_at_ms: int
    hotkey: str | None
    total_weight: float
    cache_row_counts: dict[str, int]
    data_worker_ok: bool | None
    alpha_gate_ok: bool
    datalog_replay_available: bool
    items: tuple[LaneResearchItem, ...]
    blockers: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return {
            "generated_at_ms": self.generated_at_ms,
            "hotkey": self.hotkey,
            "total_weight": self.total_weight,
            "cache_row_counts": self.cache_row_counts,
            "data_worker_ok": self.data_worker_ok,
            "alpha_gate_ok": self.alpha_gate_ok,
            "datalog_replay_available": self.datalog_replay_available,
            "blockers": list(self.blockers),
            "items": [item.to_dict() for item in self.items],
        }

    def write_json(self, path: str | Path) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(self.to_dict(), indent=2, sort_keys=True), encoding="utf-8")


def _cache_row_counts(path: Path) -> dict[str, int]:
    if not path.is_file():
        return {"candles": 0, "funding_rates": 0}
    try:
        conn = sqlite3.connect(str(path))
        try:
            candles = int(conn.execute("SELECT COUNT(*) FROM candles").fetchone()[0])
            funding = int(conn.execute("SELECT COUNT(*) FROM funding_rates").fetchone()[0])
            return {"candles": candles, "funding_rates": funding}
        finally:
            conn.close()
    except sqlite3.Error:
        return {"candles": 0, "funding_rates": 0}


def _heartbeat_ok(path: Path, *, max_age_seconds: float = 180.0) -> bool | None:
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return False
    if not payload.get("ok"):
        return False
    updated_ms = payload.get("updated_at_ms")
    if updated_ms is None:
        return bool(payload.get("ok"))
    age_seconds = max(0.0, (time.time() * 1000 - float(updated_ms)) / 1000.0)
    return age_seconds <= max_age_seconds


def _load_replay(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def _priority_for_share(share_pct: float) -> str:
    if share_pct >= 12.0:
        return "P0"
    if share_pct >= 8.0:
        return "P1"
    if share_pct >= 4.0:
        return "P2"
    return "P3"


def _model_track(ticker: str) -> str:
    if ticker in ALPHA_TICKER_TO_LANE:
        return "alpha"
    if ticker in {"ETH", "ETHHITFIRST", "ETHLBFGS", "BTCLBFGS"}:
        return "data_market"
    if ticker in {"CADUSD", "NZDUSD", "CHFUSD", "XAGUSD"}:
        return "forex_baseline"
    return "data"


def _lane_status(
    *,
    ticker: str,
    cache_counts: Mapping[str, int],
    alpha_gate_ok: bool,
    observed_salience: float | None,
    counterfactual_delta: float | None,
) -> str:
    if cache_counts.get("candles", 0) == 0:
        return "blocked_no_cache"
    track = _model_track(ticker)
    if track == "alpha" and not alpha_gate_ok:
        return "alpha_not_promoted"
    if observed_salience is None:
        return "unmeasured"
    if counterfactual_delta is not None and counterfactual_delta > 0.0:
        return "improving"
    if counterfactual_delta is not None and counterfactual_delta < 0.0:
        return "regressing"
    return "measured"


def _actions_for_item(
    *,
    ticker: str,
    model_track: str,
    observed_salience: float | None,
    cache_empty: bool,
) -> tuple[str, ...]:
    actions: list[str] = []
    if cache_empty:
        actions.append("Start mantis-data-worker.service and populate artifacts/mantis_data.sqlite3")
    if model_track == "alpha":
        actions.append("Run counterfactual datalog replay for model-mode alpha")
        actions.append("Run walk-forward backtest and write_lane_alpha_gate.py before live enable")
    elif model_track == "data_market":
        actions.append("Ensure ETH/BTC candles in cache; tune data_engine heuristics or train lane model")
    elif model_track == "forex_baseline":
        actions.append("Deprioritize unless FX feed is added; keep valid baseline output")
    else:
        actions.append("Run counterfactual datalog replay for model-mode data")
    if observed_salience is None:
        actions.append("Run datalog observe mode to capture baseline salience")
    return tuple(dict.fromkeys(actions))


def build_research_backlog(
    *,
    hotkey: str | None = None,
    cache_path: Path,
    data_worker_heartbeat_path: Path,
    alpha_gate_path: Path,
    datalog_replay_path: Path,
    data_replay_path: Path | None = None,
    alpha_replay_path: Path | None = None,
) -> ResearchBacklogReport:
    cache_counts = _cache_row_counts(cache_path)
    cache_empty = cache_counts.get("candles", 0) == 0
    data_worker_ok = _heartbeat_ok(data_worker_heartbeat_path)
    alpha_gate_ok = alpha_gate_path.is_file()
    observe_report = _load_replay(datalog_replay_path)
    data_cf = _load_replay(data_replay_path) if data_replay_path else None
    alpha_cf = _load_replay(alpha_replay_path) if alpha_replay_path else None

    observed_by_ticker: dict[str, float] = {}
    if observe_report and observe_report.get("observed"):
        observed_by_ticker = dict(observe_report["observed"].get("challenge_salience") or {})

    data_delta_by_ticker: dict[str, float] = {}
    if data_cf and data_cf.get("comparison"):
        data_delta_by_ticker = dict(data_cf["comparison"].get("delta_by_challenge") or {})

    alpha_delta_by_ticker: dict[str, float] = {}
    if alpha_cf and alpha_cf.get("comparison"):
        alpha_delta_by_ticker = dict(alpha_cf["comparison"].get("delta_by_challenge") or {})

    total_weight = float(sum(c["weight"] for c in mantis_config.CHALLENGES))
    challenges = sorted(mantis_config.CHALLENGES, key=lambda c: (-float(c["weight"]), str(c["ticker"])))

    items: list[LaneResearchItem] = []
    for idx, spec in enumerate(challenges, start=1):
        ticker = str(spec["ticker"])
        weight = float(spec["weight"])
        share = 100.0 * weight / total_weight
        lane = ALPHA_TICKER_TO_LANE.get(ticker)
        track = _model_track(ticker)
        cf_delta = None
        if track == "alpha":
            cf_delta = alpha_delta_by_ticker.get(ticker)
            if cf_delta is None:
                cf_delta = data_delta_by_ticker.get(ticker)
        else:
            cf_delta = data_delta_by_ticker.get(ticker)
        status = _lane_status(
            ticker=ticker,
            cache_counts=cache_counts,
            alpha_gate_ok=alpha_gate_ok,
            observed_salience=observed_by_ticker.get(ticker),
            counterfactual_delta=cf_delta,
        )
        item = LaneResearchItem(
            rank=idx,
            ticker=ticker,
            lane=lane,
            emission_share_pct=round(share, 2),
            weight=weight,
            priority=_priority_for_share(share),
            model_track=track,
            status=status,
            actions=_actions_for_item(
                ticker=ticker,
                model_track=track,
                observed_salience=observed_by_ticker.get(ticker),
                cache_empty=cache_empty,
            ),
            observed_salience=observed_by_ticker.get(ticker),
            counterfactual_delta=cf_delta,
        )
        items.append(item)

    blockers: list[str] = []
    if cache_empty:
        blockers.append("Data cache is empty; live data-driven and alpha signals are falling back to baseline.")
    if data_worker_ok is False or data_worker_ok is None:
        blockers.append("Data worker heartbeat missing or stale.")
    if not alpha_gate_ok:
        blockers.append("No alpha deployment gate; high-weight alpha lanes are not promoted for live use.")
    if observe_report is None:
        blockers.append("No datalog observe report; salience is unmeasured.")
    if data_cf is None:
        blockers.append("No data-mode counterfactual replay; cannot quantify data-model uplift.")
    if alpha_cf is None:
        blockers.append("No alpha-mode counterfactual replay; cannot quantify alpha uplift.")

    return ResearchBacklogReport(
        generated_at_ms=int(time.time() * 1000),
        hotkey=hotkey,
        total_weight=total_weight,
        cache_row_counts=cache_counts,
        data_worker_ok=data_worker_ok,
        alpha_gate_ok=alpha_gate_ok,
        datalog_replay_available=observe_report is not None,
        items=tuple(items),
        blockers=tuple(blockers),
    )

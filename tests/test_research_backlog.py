from __future__ import annotations

from pathlib import Path

from sn123_mantis_miner.evaluation.research_backlog import build_research_backlog
from sn123_mantis_miner.settings import Settings


def test_research_backlog_prioritizes_high_weight_lanes(tmp_path) -> None:
    cache = tmp_path / "cache.sqlite3"
    cache.write_bytes(b"")
    report = build_research_backlog(
        hotkey="5FakeHotkeyStage11Production123456789",
        cache_path=cache,
        data_worker_heartbeat_path=tmp_path / "missing.json",
        alpha_gate_path=tmp_path / "missing_gate.json",
        datalog_replay_path=tmp_path / "missing_replay.json",
    )
    assert report.items[0].ticker == "MULTIBREAKOUT"
    assert report.items[0].priority == "P0"
    assert "blocked_no_cache" in report.items[0].status
    assert report.blockers


def test_research_backlog_uses_observe_and_counterfactual_reports(tmp_path) -> None:
    observe = tmp_path / "observe.json"
    data_cf = tmp_path / "data.json"
    observe.write_text(
        '{"observed":{"challenge_salience":{"MULTIBREAKOUT":0.01,"ETH":0.02}}}',
        encoding="utf-8",
    )
    data_cf.write_text(
        '{"comparison":{"delta_by_challenge":{"MULTIBREAKOUT":0.005,"ETH":-0.001}}}',
        encoding="utf-8",
    )
    report = build_research_backlog(
        hotkey="hk",
        cache_path=tmp_path / "nodb.sqlite3",
        data_worker_heartbeat_path=tmp_path / "hb.json",
        alpha_gate_path=tmp_path / "gate.json",
        datalog_replay_path=observe,
        data_replay_path=data_cf,
        alpha_replay_path=tmp_path / "alpha.json",
    )
    multibreakout = next(item for item in report.items if item.ticker == "MULTIBREAKOUT")
    assert multibreakout.observed_salience == 0.01
    assert multibreakout.counterfactual_delta == 0.005

from __future__ import annotations

from pathlib import Path

from sn123_mantis_miner.evaluation.competitive_readiness import build_competitive_readiness_report
from sn123_mantis_miner.settings import Settings


def test_competitive_readiness_reports_blockers_for_empty_cache(tmp_path, monkeypatch) -> None:
    cache = tmp_path / "cache.sqlite3"
    cache.write_bytes(b"")
    monkeypatch.setenv("MANTIS_DATA_CACHE_PATH", str(cache))
    monkeypatch.setenv("MANTIS_DATA_WORKER_HEARTBEAT_PATH", str(tmp_path / "hb.json"))
    monkeypatch.setenv("MANTIS_ALPHA_GATE_PATH", str(tmp_path / "gate.json"))
    settings = Settings.from_env()
    report = build_competitive_readiness_report(settings)
    assert report.score < 70
    assert not report.competitive
    assert any("cache" in b.lower() for b in report.blockers)


def test_competitive_readiness_detects_positive_datalog_delta(tmp_path, monkeypatch) -> None:
    cache = tmp_path / "cache.sqlite3"
    cache.write_bytes(b"")
    observe = tmp_path / "observe.json"
    data_cf = tmp_path / "data_cf.json"
    observe.write_text('{"ok": true, "observed": {"challenge_salience": {"MULTIBREAKOUT": 0.01}}}', encoding="utf-8")
    data_cf.write_text('{"ok": true, "comparison": {"delta_general": 0.002, "delta_by_challenge": {"MULTIBREAKOUT": 0.002}}}', encoding="utf-8")
    gate = tmp_path / "gate.json"
    gate.write_text('{"ok": true, "approved_lanes": ["MULTIBREAKOUT"]}', encoding="utf-8")
    monkeypatch.setenv("MANTIS_DATA_CACHE_PATH", str(cache))
    monkeypatch.setenv("MANTIS_DATA_WORKER_HEARTBEAT_PATH", str(tmp_path / "hb.json"))
    monkeypatch.setenv("MANTIS_ALPHA_GATE_PATH", str(gate))
    settings = Settings.from_env()
    report = build_competitive_readiness_report(
        settings,
        observe_replay_path=observe,
        data_replay_path=data_cf,
    )
    assert report.datalog["data_delta_general"] == 0.002
    assert report.score > 0

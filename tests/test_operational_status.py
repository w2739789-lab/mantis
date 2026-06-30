from __future__ import annotations

import json
import time
from pathlib import Path

from sn123_mantis_miner.ops.heartbeat import HeartbeatSnapshot, write_heartbeat
from sn123_mantis_miner.ops.operational_status import (
    build_operational_status,
    summarize_operational_status,
    write_operational_status,
)
from sn123_mantis_miner.settings import Settings


def _settings(tmp_path: Path) -> Settings:
    log_dir = tmp_path / "logs"
    return Settings(
        hotkey="5TestHotkey",
        owner_hpke_public_key_hex="aa" * 32,
        lock_seconds=30,
        dry_run=True,
        encrypted_payload_out=tmp_path / "payload.json",
        log_dir=log_dir,
        heartbeat_path=tmp_path / "heartbeat.json",
        data_worker_heartbeat_path=tmp_path / "data_worker_heartbeat.json",
        operational_status_path=tmp_path / "operational_status.json",
    )


def test_build_operational_status_with_miner_heartbeat(tmp_path):
    settings = _settings(tmp_path)
    write_heartbeat(
        settings.heartbeat_path,
        HeartbeatSnapshot(
            ok=True,
            mode="live-upload",
            cycle_id=42,
            status="ok",
            uploaded=True,
            public_verified=True,
        ),
    )
    report = build_operational_status(settings, tail_log_lines=0)
    assert report["ok"] is True
    assert report["miner"]["ok"] is True
    assert report["miner"]["snapshot"]["cycle_id"] == 42
    assert "data worker heartbeat missing" in report["warnings"]


def test_write_operational_status_persists_json(tmp_path):
    settings = _settings(tmp_path)
    write_heartbeat(
        settings.heartbeat_path,
        HeartbeatSnapshot(ok=True, mode="dry-run", cycle_id=1, status="ok"),
    )
    path = write_operational_status(settings)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["ok"] is True
    assert path == settings.operational_status_path


def test_summarize_operational_status(tmp_path):
    settings = _settings(tmp_path)
    write_heartbeat(
        settings.heartbeat_path,
        HeartbeatSnapshot(
            ok=True,
            mode="live-upload",
            cycle_id=99,
            status="ok",
            uploaded=True,
            public_verified=True,
        ),
    )
    report = build_operational_status(settings, tail_log_lines=0)
    text = summarize_operational_status(report)
    assert "overall_ok=True" in text
    assert "cycle_id=99" in text


def test_tail_jsonl_reads_recent_log_lines(tmp_path):
    settings = _settings(tmp_path)
    settings.log_dir.mkdir(parents=True, exist_ok=True)
    log_path = settings.log_dir / settings.log_file_miner
    log_path.write_text(
        "\n".join(
            [
                json.dumps({"message": "old"}),
                json.dumps({"message": "new", "event": "cycle_complete"}),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    write_heartbeat(
        settings.heartbeat_path,
        HeartbeatSnapshot(ok=True, mode="dry-run", cycle_id=1, status="ok"),
    )
    report = build_operational_status(settings, tail_log_lines=1)
    tail = report["logs"]["miner_tail"]
    assert len(tail) == 1
    assert tail[0]["event"] == "cycle_complete"


def test_stale_miner_heartbeat_marks_overall_not_ok(tmp_path):
    settings = _settings(tmp_path)
    snap = HeartbeatSnapshot(ok=True, mode="dry-run", cycle_id=1, status="ok")
    # Force stale timestamp.
    write_heartbeat(settings.heartbeat_path, snap)
    stale_path = settings.heartbeat_path
    data = json.loads(stale_path.read_text(encoding="utf-8"))
    data["timestamp"] = time.time() - 10_000
    stale_path.write_text(json.dumps(data), encoding="utf-8")

    report = build_operational_status(settings, tail_log_lines=0)
    assert report["ok"] is False
    assert report["miner"]["status"] == "stale"

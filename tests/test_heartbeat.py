import time

from sn123_mantis_miner.ops.heartbeat import HeartbeatSnapshot, heartbeat_status, read_heartbeat, write_heartbeat


def test_write_read_heartbeat(tmp_path):
    path = tmp_path / "heartbeat.json"
    snap = HeartbeatSnapshot(ok=True, mode="dry-run", cycle_id=7, status="ok", warnings=["w"])
    write_heartbeat(path, snap)
    loaded = read_heartbeat(path)
    assert loaded.ok is True
    assert loaded.cycle_id == 7
    assert loaded.warnings == ["w"]
    status = heartbeat_status(path, max_age_seconds=60)
    assert status["ok"] is True


def test_heartbeat_stale_detection(tmp_path):
    path = tmp_path / "heartbeat.json"
    snap = HeartbeatSnapshot(ok=True, mode="dry-run", cycle_id=7, status="ok", timestamp=time.time() - 999)
    write_heartbeat(path, snap)
    status = heartbeat_status(path, max_age_seconds=1)
    assert status["ok"] is False
    assert status["status"] == "stale"

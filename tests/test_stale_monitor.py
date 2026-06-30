from sn123_mantis_miner.ops.stale_monitor import PersistentStaleMonitor
from sn123_mantis_miner.payload.assemble import build_baseline_embeddings_dict


def test_repeated_payload_warning(tmp_path):
    monitor = PersistentStaleMonitor(tmp_path / "fresh.json", repeated_lookback=3)
    emb = build_baseline_embeddings_dict(cycle_id=1)
    assert monitor.check_and_update(emb).repeated_payload is False
    assert monitor.check_and_update(emb).repeated_payload is False
    result = monitor.check_and_update(emb)
    assert result.repeated_payload is True
    assert result.ok is True
    assert any("repeated" in w for w in result.warnings)


def test_repeated_payload_can_be_hard_fail(tmp_path):
    monitor = PersistentStaleMonitor(tmp_path / "fresh.json", repeated_lookback=2, fail_repeated=True)
    emb = build_baseline_embeddings_dict(cycle_id=1)
    monitor.check_and_update(emb)
    result = monitor.check_and_update(emb)
    assert result.ok is False
    assert any("repeated" in e for e in result.errors)


def test_monitor_state_persists(tmp_path):
    path = tmp_path / "fresh.json"
    emb = build_baseline_embeddings_dict(cycle_id=1)
    PersistentStaleMonitor(path, repeated_lookback=2).check_and_update(emb)
    result = PersistentStaleMonitor(path, repeated_lookback=2).check_and_update(emb)
    assert result.repeated_payload is True

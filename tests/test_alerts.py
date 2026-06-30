import json

from sn123_mantis_miner.ops.alerts import AlertConfig, AlertManager


def test_file_alert_sink_writes_jsonl(tmp_path):
    path = tmp_path / "alerts.jsonl"
    mgr = AlertManager(AlertConfig(file_path=path, webhook_url=None, enabled=True))
    mgr.send(severity="error", title="x", message="y", fields={"a": 1})
    line = path.read_text().strip()
    payload = json.loads(line)
    assert payload["severity"] == "error"
    assert payload["fields"]["a"] == 1


def test_disabled_alert_sink_is_noop(tmp_path):
    path = tmp_path / "alerts.jsonl"
    mgr = AlertManager(AlertConfig(file_path=path, enabled=False))
    mgr.send(severity="error", title="x", message="y")
    assert not path.exists()

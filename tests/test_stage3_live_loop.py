import json
from pathlib import Path

from sn123_mantis_miner.mantis_public import config
from sn123_mantis_miner.live_loop import run_once
from sn123_mantis_miner.settings import Settings


def fake_generate_v2(hotkey, lock_seconds, owner_pk_hex, payload_text, embeddings):
    return {
        "v": 2,
        "round": 100,
        "hk": hotkey,
        "owner_pk": owner_pk_hex,
        "C": {"nonce": "00" * 12, "ct": "11"},
        "W_owner": {"pke": "22" * 32, "nonce": "33" * 12, "ct": "44"},
        "W_time": {"ct": "55"},
        "binding": "66" * 32,
        "alg": config.ALG_LABEL_V2,
    }


def test_run_once_writes_heartbeat(tmp_path):
    settings = Settings(
        hotkey="hotkey123",
        owner_hpke_public_key_hex="00" * 32,
        lock_seconds=30,
        dry_run=True,
        encrypted_payload_out=tmp_path / "encrypted.json",
        heartbeat_path=tmp_path / "heartbeat.json",
        stale_state_path=tmp_path / "freshness.json",
        alert_file_path=tmp_path / "alerts.jsonl",
    )
    result = run_once(settings, cycle_id=1, generator=fake_generate_v2)
    assert result.ok is True
    assert result.heartbeat_path == str(tmp_path / "heartbeat.json")
    heartbeat = json.loads(Path(result.heartbeat_path).read_text())
    assert heartbeat["ok"] is True
    assert heartbeat["cycle_id"] == 1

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


def test_run_once_dry_run_writes_encrypted_payload(tmp_path):
    settings = Settings(
        hotkey="hotkey123",
        owner_hpke_public_key_hex="00" * 32,
        lock_seconds=30,
        dry_run=True,
        encrypted_payload_out=tmp_path / "encrypted.json",
    )
    result = run_once(settings, cycle_id=1, generator=fake_generate_v2)
    assert result.ok is True
    assert result.mode == "dry-run"
    assert result.uploaded is False
    path = Path(result.encrypted_payload_path)
    payload = json.loads(path.read_text())
    assert payload["v"] == 2
    assert payload["hk"] == "hotkey123"

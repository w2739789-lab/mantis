import json
from pathlib import Path

from sn123_mantis_miner.deployment.rehearsal import run_deployment_rehearsal
from sn123_mantis_miner.mantis_public import config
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


def test_deployment_rehearsal_non_destructive_dry_run(tmp_path):
    hotkey = "5FakeHotkeyStage11Production123456789"
    settings = Settings(
        hotkey=hotkey,
        owner_hpke_public_key_hex="00" * 32,
        lock_seconds=30,
        dry_run=True,
        encrypted_payload_out=tmp_path / "encrypted.json",
        r2_public_url=f"https://pub.r2.dev/{hotkey}",
        heartbeat_path=tmp_path / "heartbeat.json",
        data_worker_heartbeat_path=tmp_path / "data_worker.json",
        stale_state_path=tmp_path / "freshness.json",
        log_dir=tmp_path / "logs",
        alert_enabled=False,
    )
    out = tmp_path / "rehearsal.json"
    report = run_deployment_rehearsal(
        settings,
        output_path=out,
        include_data_coverage=False,
        include_data_worker_health=False,
        include_alpha_preview=True,
        generator=fake_generate_v2,
    )
    assert report.ok is True
    assert out.exists()
    data = json.loads(out.read_text())
    assert data["ok"] is True
    assert any(step["name"] == "dry_run_encrypted_payload" for step in data["steps"])
    assert (tmp_path / "encrypted.json").exists()


def test_controlled_live_upload_requires_hotkey_confirmation(tmp_path):
    hotkey = "5FakeHotkeyStage11Production123456789"
    settings = Settings(
        hotkey=hotkey,
        owner_hpke_public_key_hex="00" * 32,
        lock_seconds=30,
        dry_run=True,
        encrypted_payload_out=tmp_path / "encrypted.json",
        r2_public_url=f"https://pub.r2.dev/{hotkey}",
        r2_bucket_name="bucket",
        r2_endpoint_url="https://acct.r2.cloudflarestorage.com",
        r2_access_key_id="access",
        r2_secret_access_key="secret",
        heartbeat_path=tmp_path / "heartbeat.json",
        data_worker_heartbeat_path=tmp_path / "data_worker.json",
        stale_state_path=tmp_path / "freshness.json",
        log_dir=tmp_path / "logs",
        alert_enabled=False,
    )
    report = run_deployment_rehearsal(
        settings,
        include_data_coverage=False,
        include_data_worker_health=False,
        include_alpha_preview=False,
        controlled_live_upload=True,
        confirm_hotkey="wrong",
        generator=fake_generate_v2,
    )
    assert report.ok is False
    assert report.controlled_live_uploaded is False
    assert any(step.name == "controlled_live_upload" for step in report.steps)

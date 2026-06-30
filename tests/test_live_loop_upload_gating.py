from __future__ import annotations

from sn123_mantis_miner.live_loop import run_once
from sn123_mantis_miner.mantis_public import config
from sn123_mantis_miner.settings import Settings
from tests.test_r2_upload import FakeS3Client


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


def _live_settings(tmp_path) -> Settings:
    return Settings(
        hotkey="hotkey123",
        owner_hpke_public_key_hex="00" * 32,
        lock_seconds=30,
        dry_run=False,
        encrypted_payload_out=tmp_path / "encrypted.json",
        r2_bucket_name="bucket",
        r2_endpoint_url="https://acct.r2.cloudflarestorage.com",
        r2_access_key_id="access",
        r2_secret_access_key="secret",
        r2_public_url="https://pub.r2.dev/hotkey123",
        heartbeat_path=tmp_path / "heartbeat.json",
        stale_state_path=tmp_path / "freshness.json",
        alert_file_path=tmp_path / "alerts.jsonl",
        stale_repeated_lookback=2,
        stale_fail_repeated=True,
        public_verify_after_upload=False,
        cache_freshness_check=False,
    )


def test_stale_hard_fail_skips_upload(tmp_path) -> None:
    settings = _live_settings(tmp_path)
    client = FakeS3Client()

    first = run_once(settings, cycle_id=1, generator=fake_generate_v2, client=client)
    assert first.ok is True
    assert first.uploaded is True
    assert len(client.put_calls) == 1

    second = run_once(settings, cycle_id=1, generator=fake_generate_v2, client=client)
    assert second.ok is False
    assert second.uploaded is False
    assert second.repeated_payload is True
    assert len(client.put_calls) == 1


def test_stale_hard_fail_skips_dry_run_write(tmp_path) -> None:
    settings = Settings(
        hotkey="hotkey123",
        owner_hpke_public_key_hex="00" * 32,
        lock_seconds=30,
        dry_run=True,
        encrypted_payload_out=tmp_path / "encrypted.json",
        heartbeat_path=tmp_path / "heartbeat.json",
        stale_state_path=tmp_path / "freshness.json",
        stale_repeated_lookback=2,
        stale_fail_repeated=True,
    )

    first = run_once(settings, cycle_id=1, generator=fake_generate_v2)
    assert first.ok is True
    payload_path = tmp_path / "encrypted.json"
    first_mtime = payload_path.stat().st_mtime

    result = run_once(settings, cycle_id=1, generator=fake_generate_v2)

    assert result.ok is False
    assert result.encrypted_payload_path is None
    assert payload_path.stat().st_mtime == first_mtime

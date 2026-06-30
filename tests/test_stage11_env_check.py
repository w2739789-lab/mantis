from pathlib import Path

from sn123_mantis_miner.deployment.env_check import build_env_check_report
from sn123_mantis_miner.settings import Settings


def _settings(tmp_path, *, hotkey="5FakeHotkeyStage11Production123456789"):
    return Settings(
        hotkey=hotkey,
        owner_hpke_public_key_hex="00" * 32,
        lock_seconds=30,
        dry_run=True,
        encrypted_payload_out=tmp_path / "encrypted.json",
        r2_public_url=f"https://pub.r2.dev/{hotkey}",
        data_cache_path=tmp_path / "data.sqlite3",
        heartbeat_path=tmp_path / "heartbeat.json",
        data_worker_heartbeat_path=tmp_path / "data_worker.json",
        log_dir=tmp_path / "logs",
    )


def test_env_check_dry_run_ready_with_valid_core_settings(tmp_path):
    report = build_env_check_report(
        _settings(tmp_path),
        require_live=False,
        check_optional_dependencies=False,
    )
    assert report.dry_run_ready is True
    assert report.ok is True
    assert report.errors == []


def test_env_check_live_requires_r2_credentials(tmp_path):
    report = build_env_check_report(
        _settings(tmp_path),
        require_live=True,
        check_optional_dependencies=False,
    )
    assert report.live_ready is False
    assert any("MANTIS_R2_BUCKET_NAME" in item.name for item in report.items if not item.ok)
    assert report.errors


def test_env_check_rejects_bad_r2_public_path(tmp_path):
    settings = _settings(tmp_path, hotkey="5FakeHotkeyStage11Production123456789")
    settings = Settings(
        hotkey=settings.hotkey,
        owner_hpke_public_key_hex=settings.owner_hpke_public_key_hex,
        lock_seconds=settings.lock_seconds,
        dry_run=True,
        encrypted_payload_out=settings.encrypted_payload_out,
        r2_public_url="https://pub.r2.dev/folder/5FakeHotkeyStage11Production123456789",
        heartbeat_path=settings.heartbeat_path,
        data_worker_heartbeat_path=settings.data_worker_heartbeat_path,
        log_dir=settings.log_dir,
    )
    report = build_env_check_report(settings, require_public_r2=True, check_optional_dependencies=False)
    assert report.ok is False
    assert any("R2 public URL invalid" in err for err in report.errors)

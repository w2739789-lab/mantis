from __future__ import annotations

from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.market_data import SyntheticCandleSource
from sn123_mantis_miner.data.schemas import MS_PER_MINUTE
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


def _live_settings(tmp_path, *, cache_path) -> Settings:
    return Settings(
        hotkey="hotkey123",
        owner_hpke_public_key_hex="00" * 32,
        lock_seconds=30,
        dry_run=False,
        encrypted_payload_out=tmp_path / "encrypted.json",
        data_cache_path=cache_path,
        use_data_models=True,
        data_feed_assets="BTC",
        data_feed_funding_assets="",
        r2_bucket_name="bucket",
        r2_endpoint_url="https://acct.r2.cloudflarestorage.com",
        r2_access_key_id="access",
        r2_secret_access_key="secret",
        r2_public_url="https://pub.r2.dev/hotkey123",
        heartbeat_path=tmp_path / "heartbeat.json",
        stale_state_path=tmp_path / "freshness.json",
        alert_file_path=tmp_path / "alerts.jsonl",
        public_verify_after_upload=False,
        cache_freshness_check=True,
        cache_freshness_fail_hard=True,
        cache_freshness_require_all_candles=True,
    )


def test_live_upload_blocked_when_cache_is_empty(tmp_path) -> None:
    cache_path = tmp_path / "empty.sqlite3"
    settings = _live_settings(tmp_path, cache_path=cache_path)
    client = FakeS3Client()

    result = run_once(settings, cycle_id=1, generator=fake_generate_v2, client=client)

    assert result.ok is False
    assert result.uploaded is False
    assert result.cache_freshness_result is not None
    assert result.cache_freshness_result["ok"] is False
    assert len(client.put_calls) == 0


def test_live_upload_proceeds_when_cache_is_fresh(tmp_path) -> None:
    cache_path = tmp_path / "fresh.sqlite3"
    candles = SyntheticCandleSource(symbols=["BTC"], start_ms=0, periods=3, interval_ms=MS_PER_MINUTE).load_candles()
    with CausalDataCache(cache_path) as cache:
        cache.upsert_candles(candles)

    settings = _live_settings(tmp_path, cache_path=cache_path)
    client = FakeS3Client()
    result = run_once(settings, cycle_id=1, generator=fake_generate_v2, client=client)

    assert result.ok is True
    assert result.uploaded is True
    assert result.cache_freshness_result is not None
    assert result.cache_freshness_result["ok"] is True
    assert len(client.put_calls) == 1

import json

from sn123_mantis_miner.mantis_public import config
from sn123_mantis_miner.ops.public_r2_verify import verify_public_r2_payload


def valid_payload(hotkey="hotkey123", owner="00" * 32):
    return {
        "v": 2,
        "round": 100,
        "hk": hotkey,
        "owner_pk": owner,
        "C": {"nonce": "00" * 12, "ct": "11"},
        "W_owner": {"pke": "22" * 32, "nonce": "33" * 12, "ct": "44"},
        "W_time": {"ct": "55"},
        "binding": "66" * 32,
        "alg": config.ALG_LABEL_V2,
    }


def fake_fetcher(payload, status=200, headers=None):
    body = json.dumps(payload).encode("utf-8")

    def _fetch(url, timeout):
        return status, headers or {"content-type": "application/json"}, body

    return _fetch


def test_public_r2_verify_valid_payload():
    result = verify_public_r2_payload(
        "https://bucket.r2.dev/hotkey123",
        expected_hotkey="hotkey123",
        expected_owner_pk_hex="00" * 32,
        fetcher=fake_fetcher(valid_payload()),
    )
    assert result.ok is True
    assert result.status_code == 200
    assert result.bytes_read > 0


def test_public_r2_verify_rejects_wrong_hotkey_in_payload():
    result = verify_public_r2_payload(
        "https://bucket.r2.dev/hotkey123",
        expected_hotkey="hotkey123",
        fetcher=fake_fetcher(valid_payload(hotkey="other")),
    )
    assert result.ok is False
    assert any("hotkey" in err for err in result.errors)


def test_public_r2_verify_rejects_bad_url_shape_before_fetch():
    result = verify_public_r2_payload(
        "https://bucket.r2.dev/folder/hotkey123",
        expected_hotkey="hotkey123",
        fetcher=fake_fetcher(valid_payload()),
    )
    assert result.ok is False
    assert any("one segment" in err for err in result.errors)


def test_public_r2_verify_retries_transient_failure():
    calls = {"count": 0}

    def flaky_fetch(url, timeout):
        calls["count"] += 1
        if calls["count"] == 1:
            return 503, {"content-type": "application/json"}, b""
        return fake_fetcher(valid_payload())(url, timeout)

    from sn123_mantis_miner.ops.public_r2_verify import verify_public_r2_payload_with_retry

    result = verify_public_r2_payload_with_retry(
        "https://bucket.r2.dev/hotkey123",
        expected_hotkey="hotkey123",
        expected_owner_pk_hex="00" * 32,
        fetcher=flaky_fetch,
        attempts=3,
        retry_sleep_seconds=0.0,
    )
    assert result.ok is True
    assert result.attempts == 2
    assert calls["count"] == 2

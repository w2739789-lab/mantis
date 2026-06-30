from sn123_mantis_miner.mantis_public import config
from sn123_mantis_miner.payload.v2_schema import payload_json_bytes, validate_v2_payload


def valid_encrypted_payload(hotkey="hotkey123", owner="00" * 32):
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


def test_valid_v2_payload_schema():
    payload = valid_encrypted_payload()
    result = validate_v2_payload(payload, expected_hotkey="hotkey123", expected_owner_pk_hex="00" * 32)
    assert result.ok, result.errors
    assert len(payload_json_bytes(payload)) > 0


def test_rejects_wrong_hotkey():
    payload = valid_encrypted_payload(hotkey="other")
    result = validate_v2_payload(payload, expected_hotkey="hotkey123")
    assert not result.ok
    assert any("hotkey" in err for err in result.errors)


def test_rejects_missing_nested_ciphertext_field():
    payload = valid_encrypted_payload()
    payload["C"].pop("ct")
    result = validate_v2_payload(payload)
    assert not result.ok
    assert any("C" in err and "missing" in err for err in result.errors)


def test_rejects_non_hex_binding():
    payload = valid_encrypted_payload()
    payload["binding"] = "not-hex"
    result = validate_v2_payload(payload)
    assert not result.ok
    assert any("binding" in err for err in result.errors)

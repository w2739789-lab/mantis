from sn123_mantis_miner.mantis_public import config
from sn123_mantis_miner.payload.assemble import build_baseline_embeddings_dict
from sn123_mantis_miner.payload.encrypt import generate_encrypted_payload


def fake_v2_payload(hotkey, owner_pk_hex):
    return {
        "v": 2,
        "round": 123456,
        "hk": hotkey,
        "owner_pk": owner_pk_hex,
        "C": {"nonce": "00" * 12, "ct": "11"},
        "W_owner": {"pke": "22" * 32, "nonce": "33" * 12, "ct": "44"},
        "W_time": {"ct": "55"},
        "binding": "66" * 32,
        "alg": config.ALG_LABEL_V2,
    }


def test_generate_encrypted_payload_passes_payload_text_none_and_ordered_list():
    calls = {}

    def fake_generate_v2(hotkey, lock_seconds, owner_pk_hex, payload_text, embeddings):
        calls["hotkey"] = hotkey
        calls["lock_seconds"] = lock_seconds
        calls["owner_pk_hex"] = owner_pk_hex
        calls["payload_text"] = payload_text
        calls["embeddings"] = embeddings
        return fake_v2_payload(hotkey, owner_pk_hex)

    embeddings = build_baseline_embeddings_dict(cycle_id=123)
    payload = generate_encrypted_payload(
        hotkey="fake_hotkey",
        embeddings=embeddings,
        lock_seconds=30,
        owner_pk_hex="00" * 32,
        generator=fake_generate_v2,
    )

    assert payload["v"] == 2
    assert payload["hk"] == "fake_hotkey"
    assert calls["payload_text"] is None
    assert isinstance(calls["embeddings"], list)
    assert len(calls["embeddings"]) == 12

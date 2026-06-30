import json

import pytest

from sn123_mantis_miner.mantis_public import config
from sn123_mantis_miner.payload.upload_r2 import R2UploadConfig, upload_payload_json, write_payload_file


def encrypted_payload(hotkey="hotkey123"):
    return {
        "v": 2,
        "round": 100,
        "hk": hotkey,
        "owner_pk": "00" * 32,
        "C": {"nonce": "00" * 12, "ct": "11"},
        "W_owner": {"pke": "22" * 32, "nonce": "33" * 12, "ct": "44"},
        "W_time": {"ct": "55"},
        "binding": "66" * 32,
        "alg": config.ALG_LABEL_V2,
    }


class FakeS3Client:
    def __init__(self):
        self.put_calls = []
        self.objects = {}

    def put_object(self, **kwargs):
        self.put_calls.append(kwargs)
        self.objects[(kwargs["Bucket"], kwargs["Key"])] = kwargs
        return {"ETag": '"abc123"'}

    def head_object(self, **kwargs):
        obj = self.objects[(kwargs["Bucket"], kwargs["Key"])]
        return {"ContentLength": len(obj["Body"]), "Metadata": obj.get("Metadata", {})}


def cfg():
    return R2UploadConfig(
        bucket_name="bucket",
        endpoint_url="https://acct.r2.cloudflarestorage.com",
        access_key_id="access",
        secret_access_key="secret",
        public_url="https://pub.r2.dev/hotkey123",
    )


def test_write_payload_file_is_valid_json(tmp_path):
    target = write_payload_file(encrypted_payload(), tmp_path / "payload.json")
    loaded = json.loads(target.read_text())
    assert loaded["v"] == 2


def test_upload_uses_hotkey_as_object_key_and_verifies():
    client = FakeS3Client()
    result = upload_payload_json(encrypted_payload(), cfg(), hotkey="hotkey123", client=client)
    assert result.key == "hotkey123"
    assert result.verified is True
    assert result.etag == "abc123"
    call = client.put_calls[0]
    assert call["Key"] == "hotkey123"
    assert call["ContentType"] == "application/json"
    assert call["CacheControl"] == "no-store"
    assert call["Metadata"]["mantis-hotkey"] == "hotkey123"


def test_upload_rejects_bad_public_path():
    bad = R2UploadConfig(
        bucket_name="bucket",
        endpoint_url="https://acct.r2.cloudflarestorage.com",
        access_key_id="access",
        secret_access_key="secret",
        public_url="https://pub.r2.dev/wrong",
    )
    with pytest.raises(ValueError):
        upload_payload_json(encrypted_payload(), bad, hotkey="hotkey123", client=FakeS3Client())

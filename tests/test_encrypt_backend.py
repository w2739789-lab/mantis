from __future__ import annotations

from unittest import mock

from sn123_mantis_miner.payload import encrypt_backend
from sn123_mantis_miner.payload.encrypt_backend import encryption_backend_name
from sn123_mantis_miner.payload.encrypt_types import EncryptionDependencyError


def test_encryption_backend_name_prefers_native(monkeypatch):
    with mock.patch("importlib.util.find_spec", return_value=object()):
        monkeypatch.setattr(encrypt_backend, "native_generate_v2_available", lambda: True)
        assert encryption_backend_name() == "native"


def test_encryption_backend_name_unavailable_without_timelock(monkeypatch):
    monkeypatch.setattr(encrypt_backend, "native_generate_v2_available", lambda: False)
    assert encryption_backend_name() == "unavailable"


def test_resolve_generate_v2_raises_without_native(monkeypatch):
    monkeypatch.setattr(encrypt_backend, "native_generate_v2_available", lambda: False)
    try:
        encrypt_backend.resolve_generate_v2_generator()
    except EncryptionDependencyError as exc:
        assert "timelock" in str(exc).lower()
    else:
        raise AssertionError("expected EncryptionDependencyError")

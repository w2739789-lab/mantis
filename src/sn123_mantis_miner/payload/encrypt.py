from __future__ import annotations

from typing import Any, Callable, Dict, Mapping, Optional

from sn123_mantis_miner.mantis_public import config
from sn123_mantis_miner.payload.assemble import embeddings_dict_to_ordered_list
from sn123_mantis_miner.payload.encrypt_backend import resolve_generate_v2_generator
from sn123_mantis_miner.payload.encrypt_types import EncryptionDependencyError, GenerateV2Callable
from sn123_mantis_miner.payload.validate import validate_embeddings
from sn123_mantis_miner.payload.v2_schema import assert_valid_v2_payload

__all__ = ["EncryptionDependencyError", "GenerateV2Callable", "generate_encrypted_payload"]


def generate_encrypted_payload(
    *,
    hotkey: str,
    embeddings: Mapping[str, Any],
    lock_seconds: int | None = None,
    owner_pk_hex: str | None = None,
    validate_plaintext: bool = True,
    validate_encrypted: bool = True,
    max_payload_bytes: int = 25 * 1024 * 1024,
    generator: GenerateV2Callable | None = None,
) -> Dict[str, Any]:
    """Validate and encrypt embeddings with official MANTIS generate_v2.

    The current public helper signature is:
        generate_v2(hotkey, lock_seconds, owner_pk_hex, payload_text, embeddings)

    Therefore this wrapper always passes payload_text=None explicitly.
    """
    if not hotkey:
        raise ValueError("hotkey is required")
    if validate_plaintext:
        validate_embeddings(embeddings).raise_for_errors()

    if lock_seconds is None:
        lock_seconds = int(getattr(config, "TLOCK_DEFAULT_LOCK_SECONDS", 30))
    if owner_pk_hex is None:
        owner_pk_hex = getattr(config, "OWNER_HPKE_PUBLIC_KEY_HEX", "")
    if not owner_pk_hex:
        raise ValueError("owner_pk_hex is required")

    ordered_embeddings = embeddings_dict_to_ordered_list(embeddings)

    if generator is None:
        try:
            generator = resolve_generate_v2_generator()
        except EncryptionDependencyError:
            raise
        except Exception as exc:  # pragma: no cover - depends on optional deps
            raise EncryptionDependencyError(
                "Could not resolve generate_v2. Install live deps with "
                "pip install -e '.[live,linux,dev]' on Ubuntu 22.04 amd64."
            ) from exc

    payload = generator(hotkey, lock_seconds, owner_pk_hex, None, ordered_embeddings)
    if validate_encrypted:
        assert_valid_v2_payload(
            payload,
            expected_hotkey=hotkey,
            expected_owner_pk_hex=owner_pk_hex,
            max_payload_bytes=max_payload_bytes,
        )
    return payload

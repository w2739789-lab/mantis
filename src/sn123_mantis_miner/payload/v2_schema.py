from __future__ import annotations

import json
from typing import Any, Mapping

from sn123_mantis_miner.mantis_public import config
from sn123_mantis_miner.payload.validate import ValidationResult

REQUIRED_V2_FIELDS = {
    "v",
    "round",
    "hk",
    "owner_pk",
    "C",
    "W_owner",
    "W_time",
    "binding",
    "alg",
}
DEFAULT_MAX_PAYLOAD_BYTES = 25 * 1024 * 1024


class V2PayloadValidationError(ValueError):
    pass


def payload_json_bytes(payload: Mapping[str, Any]) -> bytes:
    """Return canonical compact JSON bytes for upload/storage."""
    return json.dumps(payload, separators=(",", ":"), allow_nan=False).encode("utf-8")


def validate_v2_payload(
    payload: Mapping[str, Any],
    *,
    expected_hotkey: str | None = None,
    expected_owner_pk_hex: str | None = None,
    max_payload_bytes: int = DEFAULT_MAX_PAYLOAD_BYTES,
) -> ValidationResult:
    """Validate the outer encrypted MANTIS V2 payload contract.

    This is intentionally a local pre-upload check. It cannot prove that the
    ciphertext decrypts, but it catches missing fields, wrong hotkey, malformed
    hex strings, wrong algorithm label, and excessive payload size before R2.
    """
    errors: list[str] = []
    warnings: list[str] = []

    if not isinstance(payload, Mapping):
        return ValidationResult(False, ["encrypted payload must be a JSON object"], [])

    missing = sorted(REQUIRED_V2_FIELDS - set(payload.keys()))
    if missing:
        errors.append(f"encrypted payload missing required fields: {missing}")

    extra = sorted(set(payload.keys()) - REQUIRED_V2_FIELDS)
    if extra:
        warnings.append(f"encrypted payload contains extra fields: {extra}")

    if payload.get("v") != 2:
        errors.append(f"encrypted payload v must be 2, got {payload.get('v')!r}")

    rnd = payload.get("round")
    if not isinstance(rnd, int) or isinstance(rnd, bool) or rnd <= 0:
        errors.append(f"encrypted payload round must be a positive integer, got {rnd!r}")

    hk = payload.get("hk")
    if not isinstance(hk, str) or not hk:
        errors.append("encrypted payload hk must be a non-empty string")
    elif expected_hotkey is not None and hk != expected_hotkey:
        errors.append(f"encrypted payload hk {hk!r} does not match expected hotkey")

    owner_pk = payload.get("owner_pk")
    if not _is_hex_string(owner_pk):
        errors.append("encrypted payload owner_pk must be non-empty hex")
    elif expected_owner_pk_hex is not None and owner_pk.lower() != expected_owner_pk_hex.lower():
        errors.append("encrypted payload owner_pk does not match expected owner public key")

    alg = payload.get("alg")
    expected_alg = getattr(config, "ALG_LABEL_V2", None)
    if not isinstance(alg, str) or not alg:
        errors.append("encrypted payload alg must be a non-empty string")
    elif expected_alg and alg != expected_alg:
        errors.append(f"encrypted payload alg must be {expected_alg!r}, got {alg!r}")

    _validate_hex_map("C", payload.get("C"), ["nonce", "ct"], errors)
    _validate_hex_map("W_owner", payload.get("W_owner"), ["pke", "nonce", "ct"], errors)
    _validate_hex_map("W_time", payload.get("W_time"), ["ct"], errors)

    if not _is_hex_string(payload.get("binding")):
        errors.append("encrypted payload binding must be non-empty hex")

    try:
        byte_len = len(payload_json_bytes(payload))
    except Exception as exc:
        errors.append(f"encrypted payload cannot be serialized to JSON: {exc}")
    else:
        if byte_len > max_payload_bytes:
            errors.append(
                f"encrypted payload size {byte_len} bytes exceeds limit {max_payload_bytes} bytes"
            )

    return ValidationResult(ok=not errors, errors=errors, warnings=warnings)


def assert_valid_v2_payload(payload: Mapping[str, Any], **kwargs: Any) -> None:
    result = validate_v2_payload(payload, **kwargs)
    if not result.ok:
        joined = "\n".join(f"- {err}" for err in result.errors)
        raise V2PayloadValidationError(f"Encrypted V2 payload validation failed:\n{joined}")


def _validate_hex_map(label: str, value: Any, required_keys: list[str], errors: list[str]) -> None:
    if not isinstance(value, Mapping):
        errors.append(f"encrypted payload {label} must be an object")
        return
    missing = sorted(set(required_keys) - set(value.keys()))
    if missing:
        errors.append(f"encrypted payload {label} missing keys: {missing}")
    for key in required_keys:
        if key in value and not _is_hex_string(value[key]):
            errors.append(f"encrypted payload {label}.{key} must be non-empty hex")


def _is_hex_string(value: Any) -> bool:
    if not isinstance(value, str) or not value or len(value) % 2 != 0:
        return False
    try:
        bytes.fromhex(value)
    except ValueError:
        return False
    return True

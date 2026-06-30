from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Sequence, Tuple

from sn123_mantis_miner.mantis_public import config


@dataclass(frozen=True)
class ValidationPolicy:
    """Local validation policy stricter than validator-side zeroing.

    Validator code may silently coerce bad challenges into zeros. This policy is
    designed to fail locally first, before encryption/upload.
    """

    min_probability: float = 1e-6
    max_probability: float = 1.0 - 1e-6
    probability_sum_tolerance: float = 1e-4
    require_breakout_sum_to_one: bool = True
    reject_all_zero_challenge: bool = True
    reject_unknown_tickers: bool = True


@dataclass
class ValidationResult:
    ok: bool
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def raise_for_errors(self) -> None:
        if not self.ok:
            joined = "\n".join(f"- {err}" for err in self.errors)
            raise PayloadValidationError(f"Payload validation failed:\n{joined}")


class PayloadValidationError(ValueError):
    pass


def validate_embeddings(
    embeddings: Mapping[str, Any],
    *,
    policy: ValidationPolicy | None = None,
) -> ValidationResult:
    if policy is None:
        policy = ValidationPolicy()

    errors: List[str] = []
    warnings: List[str] = []

    if not isinstance(embeddings, Mapping):
        return ValidationResult(False, ["embeddings must be a ticker-keyed mapping"], [])

    expected = {c["ticker"] for c in config.CHALLENGES}
    actual = set(embeddings.keys())

    missing = sorted(expected - actual)
    extra = sorted(actual - expected - {"hotkey"})

    if missing:
        errors.append(f"missing challenge tickers: {missing}")
    if extra and policy.reject_unknown_tickers:
        errors.append(f"unknown challenge tickers: {extra}")
    elif extra:
        warnings.append(f"unknown challenge tickers ignored by policy: {extra}")

    for spec in config.CHALLENGES:
        ticker = spec["ticker"]
        if ticker not in embeddings:
            continue
        _validate_challenge(ticker, spec, embeddings[ticker], policy, errors, warnings)

    return ValidationResult(ok=not errors, errors=errors, warnings=warnings)


def normalize_and_validate_embeddings(
    embeddings: Mapping[str, Any],
    *,
    policy: ValidationPolicy | None = None,
) -> Dict[str, Any]:
    """Return a JSON-roundtrippable copy after strict validation."""
    result = json.loads(json.dumps(embeddings, allow_nan=False))
    validate_embeddings(result, policy=policy).raise_for_errors()
    return result


def _validate_challenge(
    ticker: str,
    spec: Mapping[str, Any],
    value: Any,
    policy: ValidationPolicy,
    errors: List[str],
    warnings: List[str],
) -> None:
    assets = spec.get("assets")
    dim = int(spec["dim"])
    loss_func = spec.get("loss_func", "")

    if assets:
        if not isinstance(value, Mapping):
            errors.append(f"{ticker}: expected asset-keyed dict, got {type(value).__name__}")
            return
        _validate_asset_coverage(ticker, value, list(assets), errors)
        if dim == 2:
            for asset in assets:
                if asset in value:
                    _validate_probability_vector(
                        f"{ticker}.{asset}",
                        value[asset],
                        dim=2,
                        policy=policy,
                        errors=errors,
                        require_sum=policy.require_breakout_sum_to_one,
                    )
        elif dim == 1:
            for asset in assets:
                if asset in value:
                    _validate_scalar(f"{ticker}.{asset}", value[asset], -1.0, 1.0, errors)
        else:
            errors.append(f"{ticker}: unsupported asset challenge dim={dim}")
        if policy.reject_all_zero_challenge and _all_numeric_zero(value):
            errors.append(f"{ticker}: challenge output is all zero")
        return

    if loss_func == "binary":
        _validate_numeric_vector(f"{ticker}", value, dim=dim, low=-1.0, high=1.0, errors=errors)

    elif loss_func == "hitfirst":
        _validate_probability_vector(
            ticker,
            value,
            dim=3,
            policy=policy,
            errors=errors,
            require_sum=True,
        )

    elif loss_func == "lbfgs":
        if not _is_sequence(value):
            errors.append(f"{ticker}: expected list[17], got {type(value).__name__}")
            return
        if len(value) != 17:
            errors.append(f"{ticker}: expected length 17, got {len(value)}")
            return
        _validate_probability_vector(
            f"{ticker}[0:5]",
            value[:5],
            dim=5,
            policy=policy,
            errors=errors,
            require_sum=True,
        )
        _validate_probability_vector(
            f"{ticker}[5:17]",
            value[5:17],
            dim=12,
            policy=policy,
            errors=errors,
            require_sum=False,
        )

    else:
        _validate_numeric_vector(f"{ticker}", value, dim=dim, low=-1.0, high=1.0, errors=errors)

    if policy.reject_all_zero_challenge and _all_numeric_zero(value):
        errors.append(f"{ticker}: challenge output is all zero")


def _validate_asset_coverage(
    ticker: str,
    value: Mapping[str, Any],
    expected_assets: List[str],
    errors: List[str],
) -> None:
    actual = set(value.keys())
    expected = set(expected_assets)
    missing = sorted(expected - actual)
    extra = sorted(actual - expected)
    if missing:
        errors.append(f"{ticker}: missing assets: {missing}")
    if extra:
        errors.append(f"{ticker}: unknown assets: {extra}")


def _validate_probability_vector(
    label: str,
    value: Any,
    *,
    dim: int,
    policy: ValidationPolicy,
    errors: List[str],
    require_sum: bool,
) -> None:
    if not _is_sequence(value):
        errors.append(f"{label}: expected list[{dim}], got {type(value).__name__}")
        return
    if len(value) != dim:
        errors.append(f"{label}: expected length {dim}, got {len(value)}")
        return
    numbers: List[float] = []
    for idx, item in enumerate(value):
        number = _to_finite_float(item)
        if number is None:
            errors.append(f"{label}[{idx}]: expected finite number, got {item!r}")
            continue
        numbers.append(number)
        if not (policy.min_probability <= number <= policy.max_probability):
            errors.append(
                f"{label}[{idx}]: probability {number} outside "
                f"[{policy.min_probability}, {policy.max_probability}]"
            )
    if require_sum and len(numbers) == dim:
        total = sum(numbers)
        if abs(total - 1.0) > policy.probability_sum_tolerance:
            errors.append(f"{label}: probabilities must sum to 1.0, got {total:.12g}")


def _validate_numeric_vector(
    label: str,
    value: Any,
    *,
    dim: int,
    low: float,
    high: float,
    errors: List[str],
) -> None:
    if not _is_sequence(value):
        errors.append(f"{label}: expected list[{dim}], got {type(value).__name__}")
        return
    if len(value) != dim:
        errors.append(f"{label}: expected length {dim}, got {len(value)}")
        return
    for idx, item in enumerate(value):
        _validate_scalar(f"{label}[{idx}]", item, low, high, errors)


def _validate_scalar(label: str, value: Any, low: float, high: float, errors: List[str]) -> None:
    number = _to_finite_float(value)
    if number is None:
        errors.append(f"{label}: expected finite number, got {value!r}")
        return
    if not (low <= number <= high):
        errors.append(f"{label}: value {number} outside [{low}, {high}]")


def _to_finite_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _is_sequence(value: Any) -> bool:
    return isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray))


def _all_numeric_zero(value: Any) -> bool:
    numbers: List[float] = []

    def walk(obj: Any) -> None:
        if isinstance(obj, Mapping):
            for v in obj.values():
                walk(v)
        elif _is_sequence(obj):
            for v in obj:
                walk(v)
        else:
            n = _to_finite_float(obj)
            if n is not None:
                numbers.append(n)

    walk(value)
    return bool(numbers) and all(abs(x) < 1e-15 for x in numbers)

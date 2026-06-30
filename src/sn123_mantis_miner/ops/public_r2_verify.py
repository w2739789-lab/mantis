from __future__ import annotations

import hashlib
import json
import time
import urllib.request
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Mapping

from sn123_mantis_miner.payload.upload_r2 import validate_r2_public_url
from sn123_mantis_miner.payload.v2_schema import validate_v2_payload

PublicFetcher = Callable[[str, float], tuple[int, Mapping[str, str], bytes]]


@dataclass(frozen=True)
class PublicFetchResult:
    ok: bool
    public_url: str
    status_code: int | None = None
    bytes_read: int = 0
    sha256: str | None = None
    elapsed_seconds: float = 0.0
    attempts: int = 1
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def default_public_fetcher(url: str, timeout_seconds: float) -> tuple[int, Mapping[str, str], bytes]:
    """Fetch the public R2 object the way validators do (requests/aiohttp), not urllib.

    Cloudflare R2 public dev URLs may return 403 for Python's default urllib user
    agent even when the object is publicly readable.
    """
    try:
        import requests  # type: ignore

        response = requests.get(
            url,
            timeout=timeout_seconds,
            headers={"Cache-Control": "no-cache", "Accept-Encoding": "identity"},
        )
        headers = {str(k).lower(): str(v) for k, v in response.headers.items()}
        return int(response.status_code), headers, response.content
    except Exception:
        req = urllib.request.Request(
            url,
            headers={
                "Cache-Control": "no-cache",
                "Accept-Encoding": "identity",
                "User-Agent": "sn123-mantis-miner/1.0",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:  # noqa: S310
            status = int(getattr(resp, "status", 200))
            headers = {str(k).lower(): str(v) for k, v in dict(resp.headers).items()}
            body = resp.read()
            return status, headers, body


def verify_public_r2_payload(
    public_url: str,
    *,
    expected_hotkey: str,
    expected_owner_pk_hex: str | None = None,
    timeout_seconds: float = 10.0,
    max_payload_bytes: int = 25 * 1024 * 1024,
    fetcher: PublicFetcher | None = None,
) -> PublicFetchResult:
    """Fetch the public R2 URL and validate that validators can see a V2 payload."""
    started = time.monotonic()
    errors: list[str] = []
    warnings: list[str] = []
    try:
        validate_r2_public_url(public_url, expected_hotkey)
        fetch = fetcher or default_public_fetcher
        status, headers, body = fetch(public_url, timeout_seconds)
        elapsed = time.monotonic() - started
        if status != 200:
            errors.append(f"public R2 fetch returned HTTP {status}")
        if len(body) > max_payload_bytes:
            errors.append(f"public payload too large: {len(body)} > {max_payload_bytes}")
        content_type = str(headers.get("content-type", "")).lower()
        if content_type and "json" not in content_type:
            warnings.append(f"public content-type is {content_type!r}, expected JSON")
        payload = json.loads(body.decode("utf-8"))
        schema = validate_v2_payload(
            payload,
            expected_hotkey=expected_hotkey,
            expected_owner_pk_hex=expected_owner_pk_hex,
            max_payload_bytes=max_payload_bytes,
        )
        errors.extend(schema.errors)
        warnings.extend(schema.warnings)
        digest = hashlib.sha256(body).hexdigest()
        return PublicFetchResult(
            ok=not errors,
            public_url=public_url,
            status_code=status,
            bytes_read=len(body),
            sha256=digest,
            elapsed_seconds=elapsed,
            attempts=1,
            errors=errors,
            warnings=warnings,
        )
    except Exception as exc:
        return PublicFetchResult(
            ok=False,
            public_url=public_url,
            elapsed_seconds=time.monotonic() - started,
            attempts=1,
            errors=[*errors, str(exc)],
            warnings=warnings,
        )


def verify_public_r2_payload_with_retry(
    public_url: str,
    *,
    expected_hotkey: str,
    expected_owner_pk_hex: str | None = None,
    timeout_seconds: float = 10.0,
    max_payload_bytes: int = 25 * 1024 * 1024,
    fetcher: PublicFetcher | None = None,
    attempts: int = 3,
    retry_sleep_seconds: float = 1.0,
) -> PublicFetchResult:
    """Fetch and validate the public R2 payload, retrying transient failures."""
    attempts = max(1, int(attempts))
    last_result: PublicFetchResult | None = None
    for attempt_idx in range(1, attempts + 1):
        result = verify_public_r2_payload(
            public_url,
            expected_hotkey=expected_hotkey,
            expected_owner_pk_hex=expected_owner_pk_hex,
            timeout_seconds=timeout_seconds,
            max_payload_bytes=max_payload_bytes,
            fetcher=fetcher,
        )
        last_result = PublicFetchResult(
            ok=result.ok,
            public_url=result.public_url,
            status_code=result.status_code,
            bytes_read=result.bytes_read,
            sha256=result.sha256,
            elapsed_seconds=result.elapsed_seconds,
            attempts=attempt_idx,
            errors=list(result.errors),
            warnings=list(result.warnings),
        )
        if result.ok:
            return last_result
        if attempt_idx < attempts:
            time.sleep(max(0.0, retry_sleep_seconds))
    assert last_result is not None
    return last_result

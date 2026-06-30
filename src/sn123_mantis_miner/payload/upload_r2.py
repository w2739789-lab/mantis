from __future__ import annotations

import hashlib
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Protocol
from urllib.parse import urlparse

from sn123_mantis_miner.payload.v2_schema import payload_json_bytes, validate_v2_payload

ALLOWED_R2_SUFFIXES = (".r2.dev", ".r2.cloudflarestorage.com")
DEFAULT_MAX_PAYLOAD_BYTES = 25 * 1024 * 1024


class S3LikeClient(Protocol):
    def put_object(self, **kwargs: Any) -> Any: ...
    def head_object(self, **kwargs: Any) -> Mapping[str, Any]: ...


@dataclass(frozen=True)
class R2UploadConfig:
    bucket_name: str
    endpoint_url: str
    access_key_id: str
    secret_access_key: str
    public_url: str
    region_name: str = "auto"
    verify_after_upload: bool = True
    max_payload_bytes: int = DEFAULT_MAX_PAYLOAD_BYTES


@dataclass(frozen=True)
class UploadResult:
    bucket_name: str
    key: str
    public_url: str
    bytes_written: int
    sha256: str
    etag: str | None = None
    verified: bool = False
    attempts: int = 1


def extract_r2_object_key(public_url: str) -> str:
    parsed = urlparse(public_url)
    return parsed.path.strip("/")


def validate_r2_public_url(public_url: str, hotkey: str) -> None:
    """Validate MANTIS's R2 URL contract before committing/uploading."""
    if not public_url:
        raise ValueError("R2 public URL is required")
    if not hotkey:
        raise ValueError("hotkey is required")

    parsed = urlparse(public_url)
    if parsed.scheme != "https":
        raise ValueError("R2 public URL must use https")
    host = (parsed.hostname or "").lower()
    if not host.endswith(ALLOWED_R2_SUFFIXES):
        raise ValueError(
            "R2 public URL host must end with .r2.dev or .r2.cloudflarestorage.com"
        )
    path = parsed.path.strip("/")
    if not path:
        raise ValueError("R2 public URL path must be exactly the hotkey")
    if "/" in path:
        raise ValueError("R2 public URL path must contain exactly one segment")
    if path != hotkey:
        raise ValueError(f"R2 object key must equal hotkey; got {path!r}")


def assert_live_upload_config(cfg: R2UploadConfig, *, hotkey: str) -> None:
    validate_r2_public_url(cfg.public_url, hotkey)
    missing = [
        name
        for name, value in {
            "bucket_name": cfg.bucket_name,
            "endpoint_url": cfg.endpoint_url,
            "access_key_id": cfg.access_key_id,
            "secret_access_key": cfg.secret_access_key,
        }.items()
        if not value
    ]
    if missing:
        raise ValueError(f"missing R2 live upload config fields: {missing}")


def write_payload_file(payload: Mapping[str, Any], path: str | Path) -> Path:
    """Atomically write compact encrypted JSON for dry-run inspection."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    body = payload_json_bytes(payload)
    with tempfile.NamedTemporaryFile(
        "wb",
        delete=False,
        dir=str(target.parent),
        prefix=f".{target.name}.",
        suffix=".tmp",
    ) as fh:
        tmp_path = Path(fh.name)
        fh.write(body)
        fh.flush()
    tmp_path.replace(target)
    return target


def create_boto3_client(cfg: R2UploadConfig) -> S3LikeClient:
    try:
        import boto3  # type: ignore
    except Exception as exc:  # pragma: no cover - optional production dependency
        raise RuntimeError("boto3 is required for live R2 upload; install with pip install -e '.[live]'" ) from exc

    return boto3.client(
        "s3",
        endpoint_url=cfg.endpoint_url,
        aws_access_key_id=cfg.access_key_id,
        aws_secret_access_key=cfg.secret_access_key,
        region_name=cfg.region_name,
    )


def upload_payload_json(
    payload: Mapping[str, Any],
    cfg: R2UploadConfig,
    *,
    hotkey: str,
    client: S3LikeClient | None = None,
    attempts: int = 3,
    retry_sleep_seconds: float = 1.0,
) -> UploadResult:
    """Upload encrypted payload JSON to Cloudflare R2 and optionally verify it.

    The object key is always the hotkey. The public URL is validated before any
    network operation so an invalid commit path fails locally.
    """
    assert_live_upload_config(cfg, hotkey=hotkey)
    validate_v2_payload(
        payload,
        expected_hotkey=hotkey,
        max_payload_bytes=cfg.max_payload_bytes,
    ).raise_for_errors()

    body = payload_json_bytes(payload)
    if len(body) > cfg.max_payload_bytes:
        raise ValueError(f"payload is {len(body)} bytes, above max {cfg.max_payload_bytes}")

    if client is None:
        client = create_boto3_client(cfg)

    sha256 = hashlib.sha256(body).hexdigest()
    last_exc: Exception | None = None
    response: Any = None
    key = hotkey
    attempts = max(1, int(attempts))

    for attempt_idx in range(1, attempts + 1):
        try:
            response = client.put_object(
                Bucket=cfg.bucket_name,
                Key=key,
                Body=body,
                ContentType="application/json",
                CacheControl="no-store",
                Metadata={"sha256": sha256, "mantis-hotkey": hotkey},
            )
            verified = False
            if cfg.verify_after_upload:
                verified = _verify_head(client, cfg.bucket_name, key, len(body), sha256)
            return UploadResult(
                bucket_name=cfg.bucket_name,
                key=key,
                public_url=cfg.public_url,
                bytes_written=len(body),
                sha256=sha256,
                etag=_extract_etag(response),
                verified=verified,
                attempts=attempt_idx,
            )
        except Exception as exc:  # pragma: no cover - retry logic exercised with fakes
            last_exc = exc
            if attempt_idx < attempts:
                time.sleep(retry_sleep_seconds)

    raise RuntimeError(f"R2 upload failed after {attempts} attempts: {last_exc}") from last_exc


def _verify_head(
    client: S3LikeClient,
    bucket_name: str,
    key: str,
    expected_len: int,
    expected_sha256: str,
) -> bool:
    head = client.head_object(Bucket=bucket_name, Key=key)
    actual_len = int(head.get("ContentLength", -1))
    if actual_len != expected_len:
        raise RuntimeError(f"R2 verification failed: ContentLength {actual_len} != {expected_len}")

    metadata = {str(k).lower(): str(v) for k, v in dict(head.get("Metadata", {})).items()}
    if metadata and "sha256" in metadata and metadata["sha256"] != expected_sha256:
        raise RuntimeError("R2 verification failed: sha256 metadata mismatch")
    return True


def _extract_etag(response: Any) -> str | None:
    if isinstance(response, Mapping):
        etag = response.get("ETag")
        if isinstance(etag, str):
            return etag.strip('"')
    return None

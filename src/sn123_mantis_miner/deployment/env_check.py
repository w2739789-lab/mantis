from __future__ import annotations

import importlib.util
import json
import re
import socket
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable

from sn123_mantis_miner.deployment.platform import (
    is_linux_vps_target,
    python_version_ok,
    recommended_pip_extras,
)
from sn123_mantis_miner.payload.encrypt_backend import encryption_backend_name
from sn123_mantis_miner.payload.upload_r2 import validate_r2_public_url
from sn123_mantis_miner.settings import Settings

_HEX_RE = re.compile(r"^[0-9a-fA-F]+$")


@dataclass(frozen=True)
class EnvCheckItem:
    name: str
    ok: bool
    severity: str
    message: str
    remediation: str | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class EnvCheckReport:
    ok: bool
    live_ready: bool
    dry_run_ready: bool
    items: tuple[EnvCheckItem, ...]

    @property
    def errors(self) -> list[str]:
        return [item.message for item in self.items if not item.ok and item.severity == "error"]

    @property
    def warnings(self) -> list[str]:
        return [item.message for item in self.items if not item.ok and item.severity == "warning"]

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "live_ready": self.live_ready,
            "dry_run_ready": self.dry_run_ready,
            "errors": self.errors,
            "warnings": self.warnings,
            "items": [item.to_dict() for item in self.items],
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, sort_keys=True)


def _check(condition: bool, name: str, message: str, *, severity: str = "error", remediation: str | None = None, details: dict[str, Any] | None = None) -> EnvCheckItem:
    return EnvCheckItem(
        name=name,
        ok=bool(condition),
        severity=severity,
        message=message if not condition else f"{name} ok",
        remediation=remediation,
        details=details or {},
    )


def _module_available(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def _path_writable(path: Path, *, directory: bool = False) -> bool:
    try:
        target_dir = path if directory else path.parent
        target_dir.mkdir(parents=True, exist_ok=True)
        probe = target_dir / ".mantis_write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except Exception:
        return False


def _valid_owner_pk_hex(owner_pk_hex: str) -> bool:
    return bool(owner_pk_hex) and len(owner_pk_hex) == 64 and bool(_HEX_RE.fullmatch(owner_pk_hex))


def _valid_hotkey(hotkey: str) -> bool:
    # Bittensor SS58 hotkeys are typically non-empty base58-like strings.  We
    # intentionally avoid over-validating because exact wallet validation
    # requires bittensor/substrate dependencies and may change.
    return bool(hotkey) and 20 <= len(hotkey.strip()) <= 80 and not any(ch.isspace() for ch in hotkey)


def build_env_check_report(
    settings: Settings,
    *,
    require_live: bool = False,
    require_public_r2: bool = True,
    require_data_cache: bool = False,
    require_fresh_cache: bool = False,
    require_alpha_gate: bool | None = None,
    check_optional_dependencies: bool = True,
    check_network_dns: bool = False,
) -> EnvCheckReport:
    """Validate the VPS/.env state before dry-run or live upload.

    This check is intentionally local and non-destructive.  It does not upload
    to R2 and does not decrypt/sign anything.  Use it before a rehearsal and
    again immediately before a controlled live upload.
    """
    items: list[EnvCheckItem] = []

    items.append(
        _check(
            python_version_ok(),
            "python_version",
            f"Python {sys.version_info.major}.{sys.version_info.minor} is below recommended 3.10+",
            severity="warning" if not require_live else "error",
            remediation="On Ubuntu 22.04 use python3.10 -m venv .venv and scripts/setup_linux.sh.",
            details={"version": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"},
        )
    )
    if is_linux_vps_target():
        items.append(
            _check(
                sys.maxsize > 2**32,
                "linux_architecture",
                "Linux VPS should be x86_64/amd64 for native timelock wheels",
                severity="error" if require_live else "warning",
                remediation="Deploy on amd64 Ubuntu 22.04; arm64 is not supported for native timelock.",
            )
        )

    hotkey = settings.hotkey.strip()
    items.append(
        _check(
            _valid_hotkey(hotkey),
            "MANTIS_HOTKEY",
            "MANTIS_HOTKEY is missing or does not look like a hotkey",
            remediation="Set MANTIS_HOTKEY to the registered SN123 miner hotkey; do not use your coldkey.",
        )
    )
    items.append(
        _check(
            _valid_owner_pk_hex(settings.owner_hpke_public_key_hex),
            "MANTIS_OWNER_HPKE_PUBLIC_KEY_HEX",
            "Owner HPKE public key must be a 64-character hex string",
            remediation="Use the current OWNER_HPKE_PUBLIC_KEY_HEX from the official MANTIS config unless validators announce a rotation.",
            details={"length": len(settings.owner_hpke_public_key_hex or "")},
        )
    )
    items.append(
        _check(
            settings.lock_seconds > 0,
            "MANTIS_LOCK_SECONDS",
            "MANTIS_LOCK_SECONDS must be positive",
            remediation="Use the default protocol lock seconds unless the public release changes it.",
            details={"lock_seconds": settings.lock_seconds},
        )
    )
    items.append(
        _check(
            settings.cycle_seconds >= 30,
            "MANTIS_CYCLE_SECONDS",
            "MANTIS_CYCLE_SECONDS is very low for a production submitter",
            severity="warning",
            remediation="Use 60 seconds for normal SN123 operation unless you have a reason to rehearse faster.",
            details={"cycle_seconds": settings.cycle_seconds},
        )
    )

    if require_public_r2 or require_live:
        try:
            validate_r2_public_url(settings.r2_public_url or "", hotkey)
            items.append(_check(True, "MANTIS_R2_PUBLIC_URL", "R2 public URL ok"))
        except Exception as exc:
            items.append(
                _check(
                    False,
                    "MANTIS_R2_PUBLIC_URL",
                    f"R2 public URL invalid: {exc}",
                    remediation="Use https://<public-r2-host>/<hotkey>; object key must equal the hotkey and contain no folders.",
                    details={"public_url": settings.r2_public_url or ""},
                )
            )

    if require_live:
        live_fields = {
            "MANTIS_R2_BUCKET_NAME": settings.r2_bucket_name,
            "MANTIS_R2_ENDPOINT_URL": settings.r2_endpoint_url,
            "AWS_ACCESS_KEY_ID": settings.r2_access_key_id,
            "AWS_SECRET_ACCESS_KEY": settings.r2_secret_access_key,
        }
        for name, value in live_fields.items():
            items.append(
                _check(
                    bool(value),
                    name,
                    f"{name} is required for live R2 upload",
                    remediation="Fill this value in .env on the VPS before --live upload.",
                )
            )
        if settings.r2_endpoint_url:
            items.append(
                _check(
                    settings.r2_endpoint_url.startswith("https://"),
                    "MANTIS_R2_ENDPOINT_URL",
                    "R2 endpoint URL must use https",
                    remediation="Use the Cloudflare R2 S3 API endpoint URL, not the public object URL.",
                    details={"endpoint_url": settings.r2_endpoint_url},
                )
            )

    if check_optional_dependencies:
        required_for_encrypt = ["requests", "cryptography"]
        required_for_upload = ["boto3"] if require_live else []
        for module_name in [*required_for_encrypt, *required_for_upload]:
            items.append(
                _check(
                    _module_available(module_name),
                    f"python_module:{module_name}",
                    f"Python module {module_name!r} is not installed",
                    severity="error" if module_name in required_for_upload or require_live else "warning",
                    remediation=f"Install dependencies with: pip install -e '.[{recommended_pip_extras()}]'.",
                )
            )

        backend = encryption_backend_name()
        if backend == "native":
            items.append(
                _check(
                    True,
                    "encryption_backend",
                    "native timelock encryption available",
                    details={"backend": "native"},
                )
            )
        else:
            items.append(
                _check(
                    False,
                    "encryption_backend",
                    "Native timelock encryption is unavailable",
                    severity="error" if require_live else "warning",
                    remediation=(
                        "Use Ubuntu 22.04 amd64 and install dependencies with: "
                        f"pip install -e '.[{recommended_pip_extras()}]'."
                    ),
                    details={"backend": "unavailable"},
                )
            )

    if require_data_cache:
        cache_exists = settings.data_cache_path.exists()
        items.append(
            _check(
                cache_exists,
                "MANTIS_DATA_CACHE_PATH",
                f"Data cache does not exist: {settings.data_cache_path}",
                remediation="Run scripts/update_data_once.py or scripts/run_data_worker.py before enabling data/alpha models.",
                details={"path": str(settings.data_cache_path)},
            )
        )

    if require_fresh_cache and settings.use_data_models:
        from sn123_mantis_miner.data.freshness import cache_freshness_messages, check_cache_freshness_for_settings

        freshness = check_cache_freshness_for_settings(settings)
        freshness_warnings, freshness_errors = cache_freshness_messages(freshness)
        message = (
            "; ".join(freshness_errors)
            if freshness_errors
            else ("; ".join(freshness_warnings) if freshness_warnings else "cache freshness ok")
        )
        items.append(
            _check(
                freshness.ok,
                "cache_freshness",
                message if not freshness.ok else "cache_freshness ok",
                remediation=(
                    "Start mantis-data-worker.service, run scripts/update_data_once.py, "
                    "then re-check with scripts/check_data_freshness.py --require-all-candles."
                ),
                details={
                    "row_counts": freshness.row_counts,
                    "quality": freshness.quality,
                },
            )
        )

    path_checks = {
        "encrypted_payload_out_parent": settings.encrypted_payload_out,
        "heartbeat_path_parent": settings.heartbeat_path,
        "data_worker_heartbeat_path_parent": settings.data_worker_heartbeat_path,
        "log_dir": settings.log_dir,
    }
    for name, path in path_checks.items():
        items.append(
            _check(
                _path_writable(Path(path), directory=name == "log_dir"),
                name,
                f"Path is not writable: {path}",
                remediation="Create the directory and ensure the miner user owns it.",
                details={"path": str(path)},
            )
        )

    alpha_required = settings.alpha_require_gate if require_alpha_gate is None else require_alpha_gate
    if alpha_required or settings.use_alpha_models:
        gate_path = settings.alpha_gate_path
        items.append(
            _check(
                gate_path.exists() or not alpha_required,
                "MANTIS_ALPHA_GATE_PATH",
                f"Alpha gate file missing: {gate_path}",
                severity="error" if alpha_required else "warning",
                remediation="Generate a passing gate with scripts/write_lane_alpha_gate.py, or disable MANTIS_ALPHA_REQUIRE_GATE.",
                details={"path": str(gate_path)},
            )
        )

    if check_network_dns:
        for name, url in {
            "binance_futures_dns": settings.binance_futures_base_url,
            "binance_spot_dns": settings.binance_spot_base_url,
        }.items():
            host = url.split("//", 1)[-1].split("/", 1)[0]
            try:
                socket.getaddrinfo(host, 443)
                ok = True
            except Exception:
                ok = False
            items.append(
                _check(
                    ok,
                    name,
                    f"DNS lookup failed for {host}",
                    severity="warning",
                    remediation="Check VPS DNS/network egress; data worker may fail without public market-data access.",
                    details={"host": host},
                )
            )

    error_free = all(item.ok or item.severity != "error" for item in items)
    dry_run_ready = error_free and _valid_hotkey(hotkey) and _valid_owner_pk_hex(settings.owner_hpke_public_key_hex)
    try:
        validate_r2_public_url(settings.r2_public_url or "", hotkey)
        r2_public_ok = True
    except Exception:
        r2_public_ok = False
    live_fields_present = all(
        bool(value)
        for value in (
            settings.r2_bucket_name,
            settings.r2_endpoint_url,
            settings.r2_access_key_id,
            settings.r2_secret_access_key,
        )
    )
    live_dependency_ok = (not check_optional_dependencies) or (
        _module_available("boto3") and encryption_backend_name() != "unavailable"
    )
    live_specific_errors = any(
        (not item.ok and item.severity == "error")
        for item in items
        if item.name.startswith("MANTIS_R2") or item.name.startswith("AWS_") or item.name == "python_module:boto3"
    )
    live_ready = bool(
        dry_run_ready
        and r2_public_ok
        and live_fields_present
        and live_dependency_ok
        and not live_specific_errors
    )
    if require_live:
        ok = live_ready and error_free
    else:
        ok = dry_run_ready and error_free
    return EnvCheckReport(ok=ok, live_ready=live_ready, dry_run_ready=dry_run_ready, items=tuple(items))


def summarize_report(report: EnvCheckReport) -> str:
    lines = [f"ok={report.ok} dry_run_ready={report.dry_run_ready} live_ready={report.live_ready}"]
    for item in report.items:
        status = "OK" if item.ok else item.severity.upper()
        lines.append(f"[{status}] {item.name}: {item.message}")
        if not item.ok and item.remediation:
            lines.append(f"  fix: {item.remediation}")
    return "\n".join(lines)

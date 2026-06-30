from __future__ import annotations

import json
import logging
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Mapping

from sn123_mantis_miner.data.freshness import (
    cache_freshness_messages,
    check_cache_freshness_for_settings,
    should_check_cache_freshness,
)
from sn123_mantis_miner.ops.alerts import AlertConfig, AlertManager
from sn123_mantis_miner.ops.alpha_gate import AlphaGateStatus, resolve_alpha_gate
from sn123_mantis_miner.ops.heartbeat import HeartbeatSnapshot, write_heartbeat
from sn123_mantis_miner.ops.component_logging import setup_component_logging
from sn123_mantis_miner.ops.logging_setup import log_event
from sn123_mantis_miner.ops.operational_status import write_operational_status
from sn123_mantis_miner.ops.public_r2_verify import PublicFetcher, verify_public_r2_payload_with_retry
from sn123_mantis_miner.ops.stale_monitor import PersistentStaleMonitor, StaleCheckResult
from sn123_mantis_miner.payload.assemble import build_live_embeddings_dict
from sn123_mantis_miner.payload.encrypt import GenerateV2Callable, generate_encrypted_payload
from sn123_mantis_miner.payload.upload_r2 import UploadResult, upload_payload_json, write_payload_file
from sn123_mantis_miner.payload.validate import validate_embeddings
from sn123_mantis_miner.payload.v2_schema import validate_v2_payload
from sn123_mantis_miner.settings import Settings

UploaderCallable = Callable[[Mapping[str, Any], Any], UploadResult]


@dataclass(frozen=True)
class RunOnceResult:
    ok: bool
    mode: str
    cycle_id: int
    challenge_count: int
    encrypted_payload_path: str | None = None
    uploaded: bool = False
    upload_result: dict[str, Any] | None = None
    public_verify_result: dict[str, Any] | None = None
    public_verified: bool = False
    repeated_payload: bool = False
    low_variance_challenges: list[str] | None = None
    heartbeat_path: str | None = None
    data_models_enabled: bool = False
    alpha_models_enabled: bool = False
    alpha_enabled_tickers: list[str] | None = None
    alpha_gate_status: dict[str, Any] | None = None
    data_cache_path: str | None = None
    cache_freshness_result: dict[str, Any] | None = None
    warnings: list[str] | None = None
    errors: list[str] | None = None


def make_stale_monitor(settings: Settings) -> PersistentStaleMonitor:
    return PersistentStaleMonitor(
        settings.stale_state_path,
        max_history=settings.stale_max_history,
        repeated_lookback=settings.stale_repeated_lookback,
        min_std=settings.stale_min_std,
        min_points=settings.stale_min_points,
        fail_repeated=settings.stale_fail_repeated,
        fail_low_variance=settings.stale_fail_low_variance,
    )


def make_alert_manager(settings: Settings) -> AlertManager:
    return AlertManager(
        AlertConfig(
            webhook_url=settings.alert_webhook_url,
            file_path=settings.alert_file_path,
            enabled=settings.alert_enabled,
        )
    )


def _resolve_alpha_gate(settings: Settings) -> AlphaGateStatus:
    return resolve_alpha_gate(
        use_alpha_models=getattr(settings, "use_alpha_models", False),
        enabled_lanes=getattr(settings, "alpha_enabled_lanes", "auto"),
        require_gate=getattr(settings, "alpha_require_gate", False),
        gate_path=getattr(settings, "alpha_gate_path", Path("artifacts/alpha_deployment_gate.json")),
        max_gate_age_seconds=getattr(settings, "alpha_gate_max_age_seconds", 7 * 24 * 3600),
    )


def build_validated_embeddings(
    settings: Settings,
    *,
    cycle_id: int | None = None,
) -> tuple[dict[str, Any], list[str], int, AlphaGateStatus]:
    """Build live embeddings and validate plaintext shape/ranges."""
    if cycle_id is None:
        cycle_id = int(time.time() // 60)

    alpha_gate = _resolve_alpha_gate(settings)

    embeddings = build_live_embeddings_dict(
        use_data_models=settings.use_data_models,
        use_alpha_models=alpha_gate.allowed,
        cache_path=str(settings.data_cache_path),
        cycle_id=cycle_id,
        interval_ms=settings.market_candle_interval_ms,
        amplitude=settings.baseline_amplitude,
        market_lookback=settings.data_market_lookback,
        funding_lookback=settings.data_funding_lookback,
        alpha_enabled_tickers=alpha_gate.approved_tickers,
    )
    plain_result = validate_embeddings(embeddings)
    plain_result.raise_for_errors()

    warnings = list(alpha_gate.warnings) + list(plain_result.warnings)
    errors = list(alpha_gate.errors)
    if errors:
        # Alpha gate failures are not fatal when alpha is disabled by the gate;
        # they are surfaced as warnings because the live payload falls back to
        # data/baseline models instead of emitting invalid alpha output.
        warnings.extend(errors)
    return embeddings, warnings, cycle_id, alpha_gate


def encrypt_validated_embeddings(
    settings: Settings,
    embeddings: Mapping[str, Any],
    *,
    generator: GenerateV2Callable | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Encrypt already-validated embeddings and validate the V2 envelope."""
    hotkey = settings.require_hotkey()
    owner_pk_hex = settings.require_owner_public_key()

    encrypted_payload = generate_encrypted_payload(
        hotkey=hotkey,
        embeddings=embeddings,
        lock_seconds=settings.lock_seconds,
        owner_pk_hex=owner_pk_hex,
        validate_plaintext=False,  # already validated above; avoids double work in live loop
        validate_encrypted=True,
        max_payload_bytes=settings.max_payload_bytes,
        generator=generator,
    )
    encrypted_result = validate_v2_payload(
        encrypted_payload,
        expected_hotkey=hotkey,
        expected_owner_pk_hex=owner_pk_hex,
        max_payload_bytes=settings.max_payload_bytes,
    )
    encrypted_result.raise_for_errors()
    return encrypted_payload, list(encrypted_result.warnings)


def build_and_encrypt_payload(
    settings: Settings,
    *,
    cycle_id: int | None = None,
    generator: GenerateV2Callable | None = None,
) -> tuple[dict[str, Any], dict[str, Any], list[str], int, AlphaGateStatus]:
    """Build live embeddings, validate them, and generate encrypted V2 JSON."""
    embeddings, warnings, resolved_cycle_id, alpha_gate = build_validated_embeddings(
        settings,
        cycle_id=cycle_id,
    )
    encrypted_payload, encrypt_warnings = encrypt_validated_embeddings(
        settings,
        embeddings,
        generator=generator,
    )
    warnings.extend(encrypt_warnings)
    return embeddings, encrypted_payload, warnings, resolved_cycle_id, alpha_gate


def run_once(
    settings: Settings,
    *,
    cycle_id: int | None = None,
    out_path: str | Path | None = None,
    generator: GenerateV2Callable | None = None,
    client: Any | None = None,
    stale_monitor: PersistentStaleMonitor | None = None,
    public_fetcher: PublicFetcher | None = None,
    alert_manager: AlertManager | None = None,
    logger: logging.Logger | None = None,
) -> RunOnceResult:
    """Run one hardened Stage 6 cycle: model, encrypt, stale-check, write/upload, verify."""
    if not logging.getLogger().handlers:
        logger = setup_component_logging(settings, component="miner")
    else:
        logger = logger or logging.getLogger("sn123_mantis_miner")
    stale_monitor = stale_monitor or make_stale_monitor(settings)
    alert_manager = alert_manager or make_alert_manager(settings)

    errors: list[str] = []
    embeddings, warnings, resolved_cycle_id, alpha_gate = build_validated_embeddings(
        settings,
        cycle_id=cycle_id,
    )

    stale_result: StaleCheckResult = stale_monitor.check_and_update(embeddings)
    warnings = [*warnings, *stale_result.warnings]
    errors.extend(stale_result.errors)

    cache_freshness_dict: dict[str, Any] | None = None
    if should_check_cache_freshness(settings):
        freshness_status = check_cache_freshness_for_settings(settings)
        cache_freshness_dict = {
            "ok": freshness_status.ok,
            "as_of_ms": freshness_status.as_of_ms,
            "row_counts": freshness_status.row_counts,
            "quality": freshness_status.quality,
        }
        freshness_warnings, freshness_errors = cache_freshness_messages(freshness_status)
        warnings.extend(freshness_warnings)
        if settings.cache_freshness_fail_hard:
            errors.extend(freshness_errors)
        else:
            warnings.extend(freshness_errors)

    encrypted_payload: dict[str, Any] | None = None
    upload_result_dict: dict[str, Any] | None = None
    public_verify_dict: dict[str, Any] | None = None
    public_verified = False
    written_path: Path | None = None
    uploaded = False
    mode = "dry-run" if settings.dry_run else "live-upload"

    if not errors:
        encrypted_payload, encrypt_warnings = encrypt_validated_embeddings(
            settings,
            embeddings,
            generator=generator,
        )
        warnings.extend(encrypt_warnings)

    if not errors and encrypted_payload is not None:
        if settings.dry_run:
            target = Path(out_path) if out_path is not None else settings.encrypted_payload_out
            written_path = write_payload_file(encrypted_payload, target)
        else:
            upload_result = upload_payload_json(
                encrypted_payload,
                settings.r2_config(),
                hotkey=settings.require_hotkey(),
                client=client,
                attempts=settings.upload_attempts,
                retry_sleep_seconds=settings.upload_retry_sleep_seconds,
            )
            uploaded = True
            upload_result_dict = asdict(upload_result)
            if settings.public_verify_after_upload:
                verification = verify_public_r2_payload_with_retry(
                    settings.r2_public_url or "",
                    expected_hotkey=settings.require_hotkey(),
                    expected_owner_pk_hex=settings.owner_hpke_public_key_hex,
                    timeout_seconds=settings.public_verify_timeout_seconds,
                    max_payload_bytes=settings.max_payload_bytes,
                    fetcher=public_fetcher,
                    attempts=settings.public_verify_attempts,
                    retry_sleep_seconds=settings.public_verify_retry_sleep_seconds,
                )
                public_verify_dict = verification.to_dict()
                public_verified = verification.ok
                warnings.extend(verification.warnings)
                errors.extend(verification.errors)

    ok = not errors
    result = RunOnceResult(
        ok=ok,
        mode=mode,
        cycle_id=resolved_cycle_id,
        challenge_count=len(embeddings),
        encrypted_payload_path=str(written_path) if written_path is not None else None,
        uploaded=uploaded,
        upload_result=upload_result_dict,
        public_verify_result=public_verify_dict,
        public_verified=public_verified,
        repeated_payload=stale_result.repeated_payload,
        low_variance_challenges=stale_result.low_variance_challenges,
        heartbeat_path=str(settings.heartbeat_path),
        data_models_enabled=settings.use_data_models,
        alpha_models_enabled=alpha_gate.allowed,
        alpha_enabled_tickers=list(alpha_gate.approved_tickers),
        alpha_gate_status=alpha_gate.to_dict(),
        data_cache_path=str(settings.data_cache_path),
        cache_freshness_result=cache_freshness_dict,
        warnings=warnings,
        errors=errors,
    )
    _write_success_heartbeat(settings, result)
    write_operational_status(settings)
    log_event(
        logger,
        "INFO" if result.ok else "ERROR",
        "cycle_complete",
        **asdict(result),
    )
    if result.ok and settings.alert_on_success:
        alert_manager.send(
            severity="info",
            title="MANTIS cycle succeeded",
            message=f"{mode} cycle {resolved_cycle_id} completed",
            fields=asdict(result),
        )
    if not result.ok:
        alert_manager.send(
            severity="error",
            title="MANTIS cycle failed checks",
            message="Cycle completed but one or more hard checks failed.",
            fields=asdict(result),
        )
    return result


def run_loop(
    settings: Settings,
    *,
    generator: GenerateV2Callable | None = None,
    client: Any | None = None,
    public_fetcher: PublicFetcher | None = None,
    max_cycles: int | None = None,
) -> int:
    """Run repeated upload cycles with failure heartbeat and alerts.

    Highest practical cadence is one per minute for MANTIS. Exceptions are
    caught per cycle so a transient R2/fetch/encryption issue does not stop the
    long-running process.
    """
    logger = setup_component_logging(settings, component="miner")
    alert_manager = make_alert_manager(settings)
    stale_monitor = make_stale_monitor(settings)

    count = 0
    limit = max_cycles if max_cycles is not None else settings.max_cycles
    exit_code = 0
    while True:
        started = time.monotonic()
        try:
            result = run_once(
                settings,
                generator=generator,
                client=client,
                public_fetcher=public_fetcher,
                stale_monitor=stale_monitor,
                alert_manager=alert_manager,
                logger=logger,
            )
            print(json.dumps(asdict(result), indent=2), flush=True)
            if not result.ok:
                exit_code = 2
        except Exception as exc:
            exit_code = 1
            result_payload = _handle_cycle_exception(settings, exc, logger, alert_manager)
            print(json.dumps(result_payload, indent=2), flush=True)
        count += 1
        if limit is not None and count >= limit:
            return exit_code
        elapsed = time.monotonic() - started
        sleep_for = max(0.0, settings.cycle_seconds - elapsed)
        time.sleep(sleep_for)


def print_result(result: RunOnceResult) -> None:
    print(json.dumps(asdict(result), indent=2))


def _write_success_heartbeat(settings: Settings, result: RunOnceResult) -> None:
    write_heartbeat(
        settings.heartbeat_path,
        HeartbeatSnapshot(
            ok=result.ok,
            mode=result.mode,
            cycle_id=result.cycle_id,
            status="ok" if result.ok else "failed_checks",
            uploaded=result.uploaded,
            public_verified=result.public_verified,
            repeated_payload=result.repeated_payload,
            low_variance_challenges=result.low_variance_challenges or [],
            warnings=result.warnings or [],
            errors=result.errors or [],
            details={
                "encrypted_payload_path": result.encrypted_payload_path,
                "upload_result": result.upload_result,
                "public_verify_result": result.public_verify_result,
                "alpha_models_enabled": result.alpha_models_enabled,
                "alpha_enabled_tickers": result.alpha_enabled_tickers,
                "alpha_gate_status": result.alpha_gate_status,
            },
        ),
    )


def _handle_cycle_exception(
    settings: Settings,
    exc: Exception,
    logger: logging.Logger,
    alert_manager: AlertManager,
) -> dict[str, Any]:
    errors = [str(exc)]
    snapshot = HeartbeatSnapshot(
        ok=False,
        mode="dry-run" if settings.dry_run else "live-upload",
        cycle_id=None,
        status="exception",
        uploaded=False,
        public_verified=False,
        errors=errors,
    )
    write_heartbeat(settings.heartbeat_path, snapshot)
    write_operational_status(settings)
    payload = asdict(snapshot)
    log_event(logger, "ERROR", "cycle_exception", errors=errors, exc_type=type(exc).__name__)
    alert_manager.send(
        severity="critical",
        title="MANTIS miner cycle exception",
        message=str(exc),
        fields=payload,
    )
    return {"ok": False, "event": "cycle_exception", "errors": errors, "heartbeat": payload}

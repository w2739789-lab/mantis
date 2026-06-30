from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Mapping

from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.coverage import build_data_coverage_report
from sn123_mantis_miner.live_loop import run_once
from sn123_mantis_miner.ops.alpha_gate import resolve_alpha_gate
from sn123_mantis_miner.ops.heartbeat import heartbeat_status
from sn123_mantis_miner.ops.public_r2_verify import PublicFetcher, verify_public_r2_payload
from sn123_mantis_miner.payload.encrypt import GenerateV2Callable
from sn123_mantis_miner.payload.upload_r2 import UploadResult
from sn123_mantis_miner.research.diagnostics import diagnose_features
from sn123_mantis_miner.settings import Settings

from .env_check import EnvCheckReport, build_env_check_report


@dataclass(frozen=True)
class RehearsalStep:
    name: str
    ok: bool
    status: str
    details: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DeploymentRehearsalReport:
    ok: bool
    created_at_ms: int
    live_upload_attempted: bool
    controlled_live_uploaded: bool
    steps: tuple[RehearsalStep, ...]
    output_path: str | None = None

    @property
    def errors(self) -> list[str]:
        out: list[str] = []
        for step in self.steps:
            out.extend(step.errors)
        return out

    @property
    def warnings(self) -> list[str]:
        out: list[str] = []
        for step in self.steps:
            out.extend(step.warnings)
        return out

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "created_at_ms": self.created_at_ms,
            "live_upload_attempted": self.live_upload_attempted,
            "controlled_live_uploaded": self.controlled_live_uploaded,
            "errors": self.errors,
            "warnings": self.warnings,
            "output_path": self.output_path,
            "steps": [step.to_dict() for step in self.steps],
        }


def _env_step(report: EnvCheckReport) -> RehearsalStep:
    return RehearsalStep(
        name="env_check",
        ok=report.ok,
        status="ok" if report.ok else "failed",
        details=report.to_dict(),
        warnings=report.warnings,
        errors=report.errors,
    )


def _write_json(path: Path | None, payload: Mapping[str, Any]) -> None:
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True, default=str), encoding="utf-8")


def run_deployment_rehearsal(
    settings: Settings,
    *,
    output_path: str | Path | None = None,
    include_public_r2: bool = False,
    include_data_coverage: bool = True,
    include_data_worker_health: bool = True,
    include_alpha_preview: bool = True,
    include_feature_diagnostics: bool = False,
    controlled_live_upload: bool = False,
    confirm_hotkey: str | None = None,
    generator: GenerateV2Callable | None = None,
    client: Any | None = None,
    public_fetcher: PublicFetcher | None = None,
    as_of_ms: int | None = None,
) -> DeploymentRehearsalReport:
    """Run the Stage 11 production rehearsal steps.

    By default this is non-destructive: it writes a dry-run encrypted payload,
    checks local env/data/gates, and does not upload.  The controlled live
    upload path requires both controlled_live_upload=True and confirm_hotkey
    equal to settings.hotkey.
    """
    steps: list[RehearsalStep] = []
    env_report = build_env_check_report(
        settings,
        require_live=controlled_live_upload,
        require_public_r2=include_public_r2 or controlled_live_upload,
        require_data_cache=include_data_coverage or include_feature_diagnostics,
        require_alpha_gate=settings.alpha_require_gate,
        check_optional_dependencies=True,
    )
    steps.append(_env_step(env_report))

    # Always try the dry-run payload path.  It exercises model assembly,
    # plaintext validation, encryption wrapper, stale monitor, and heartbeat.
    dry_settings = replace(settings, dry_run=True)
    try:
        dry_result = run_once(dry_settings, generator=generator)
        steps.append(
            RehearsalStep(
                name="dry_run_encrypted_payload",
                ok=dry_result.ok,
                status=dry_result.mode,
                details=asdict(dry_result),
                warnings=dry_result.warnings or [],
                errors=dry_result.errors or [],
            )
        )
    except Exception as exc:
        steps.append(RehearsalStep("dry_run_encrypted_payload", False, "exception", errors=[str(exc)]))

    if include_data_worker_health:
        try:
            status = heartbeat_status(
                settings.data_worker_heartbeat_path,
                max_age_seconds=settings.data_worker_heartbeat_max_age_seconds,
            )
            # Data worker health is warning-level in rehearsal because a fresh
            # VPS may run update_data_once first before enabling the worker.
            steps.append(
                RehearsalStep(
                    name="data_worker_heartbeat",
                    ok=bool(status.get("ok")),
                    status=str(status.get("status")),
                    details=status,
                    warnings=[] if status.get("ok") else list(status.get("errors", [])),
                )
            )
        except Exception as exc:
            steps.append(RehearsalStep("data_worker_heartbeat", False, "exception", warnings=[str(exc)]))

    if include_data_coverage:
        try:
            with CausalDataCache(settings.data_cache_path) as cache:
                report = build_data_coverage_report(
                    cache,
                    as_of_ms=as_of_ms,
                    interval_ms=settings.market_candle_interval_ms,
                    max_candle_age_ms=settings.max_candle_age_ms,
                    max_funding_age_ms=settings.max_funding_age_ms,
                )
            steps.append(
                RehearsalStep(
                    name="data_coverage",
                    ok=report.ok,
                    status="ok" if report.ok else "incomplete_or_stale",
                    details=report.to_dict(),
                    warnings=[] if report.ok else ["data coverage incomplete or stale; live models will fall back where needed"],
                )
            )
        except Exception as exc:
            steps.append(RehearsalStep("data_coverage", False, "exception", warnings=[str(exc)]))

    if include_feature_diagnostics:
        try:
            
            with CausalDataCache(settings.data_cache_path) as cache:
                diagnostics = diagnose_features(
                    cache,
                    as_of_ms=as_of_ms or int(time.time() * 1000),
                    interval_ms=settings.market_candle_interval_ms,
                    market_lookback=settings.data_market_lookback,
                    funding_lookback=settings.data_funding_lookback,
                    max_candle_age_ms=settings.max_candle_age_ms,
                    max_funding_age_ms=settings.max_funding_age_ms,
                )
            steps.append(
                RehearsalStep(
                    name="feature_diagnostics",
                    ok=diagnostics.ok,
                    status="ok" if diagnostics.ok else "warning",
                    details=diagnostics.to_dict(),
                    warnings=[] if diagnostics.ok else ["feature diagnostics found coverage or variance risks"],
                )
            )
        except Exception as exc:
            steps.append(RehearsalStep("feature_diagnostics", False, "exception", warnings=[str(exc)]))

    if include_alpha_preview:
        try:
            gate = resolve_alpha_gate(
                use_alpha_models=settings.use_alpha_models,
                enabled_lanes=settings.alpha_enabled_lanes,
                require_gate=settings.alpha_require_gate,
                gate_path=settings.alpha_gate_path,
                max_gate_age_seconds=settings.alpha_gate_max_age_seconds,
            )
            # Alpha not allowed is not a rehearsal failure if alpha is disabled;
            # it just means production will use data baseline.
            alpha_ok = gate.allowed or not settings.use_alpha_models
            steps.append(
                RehearsalStep(
                    name="alpha_gate_preview",
                    ok=alpha_ok,
                    status="allowed" if gate.allowed else "baseline_fallback",
                    details=gate.to_dict(),
                    warnings=list(gate.warnings),
                    errors=list(gate.errors) if settings.use_alpha_models and settings.alpha_require_gate else [],
                )
            )
        except Exception as exc:
            steps.append(RehearsalStep("alpha_gate_preview", False, "exception", errors=[str(exc)]))

    if include_public_r2:
        try:
            public_result = verify_public_r2_payload(
                settings.r2_public_url or "",
                expected_hotkey=settings.require_hotkey(),
                expected_owner_pk_hex=settings.owner_hpke_public_key_hex,
                timeout_seconds=settings.public_verify_timeout_seconds,
                max_payload_bytes=settings.max_payload_bytes,
                fetcher=public_fetcher,
            )
            steps.append(
                RehearsalStep(
                    name="public_r2_fetch_verify",
                    ok=public_result.ok,
                    status="ok" if public_result.ok else "failed",
                    details=public_result.to_dict(),
                    warnings=public_result.warnings,
                    errors=public_result.errors,
                )
            )
        except Exception as exc:
            steps.append(RehearsalStep("public_r2_fetch_verify", False, "exception", errors=[str(exc)]))

    live_uploaded = False
    live_attempted = bool(controlled_live_upload)
    if controlled_live_upload:
        if confirm_hotkey != settings.hotkey:
            steps.append(
                RehearsalStep(
                    name="controlled_live_upload",
                    ok=False,
                    status="confirmation_failed",
                    errors=["controlled live upload requires --confirm-hotkey equal to MANTIS_HOTKEY"],
                )
            )
        elif not env_report.live_ready or not env_report.ok:
            steps.append(
                RehearsalStep(
                    name="controlled_live_upload",
                    ok=False,
                    status="preflight_failed",
                    errors=["environment preflight is not clean; live upload skipped"],
                )
            )
        else:
            try:
                live_settings = replace(settings, dry_run=False, max_cycles=1)
                live_result = run_once(live_settings, generator=generator, client=client, public_fetcher=public_fetcher)
                live_uploaded = bool(live_result.uploaded and live_result.ok)
                steps.append(
                    RehearsalStep(
                        name="controlled_live_upload",
                        ok=live_result.ok,
                        status=live_result.mode,
                        details=asdict(live_result),
                        warnings=live_result.warnings or [],
                        errors=live_result.errors or [],
                    )
                )
            except Exception as exc:
                steps.append(RehearsalStep("controlled_live_upload", False, "exception", errors=[str(exc)]))

    # Treat explicitly failing hard steps as failures.  Data worker/coverage and
    # diagnostics warnings are allowed during rehearsal because fallback logic
    # is part of the production design.
    hard_step_names = {"env_check", "dry_run_encrypted_payload", "alpha_gate_preview"}
    if include_public_r2:
        hard_step_names.add("public_r2_fetch_verify")
    if controlled_live_upload:
        hard_step_names.add("controlled_live_upload")
    ok = all(step.ok for step in steps if step.name in hard_step_names)
    out = Path(output_path) if output_path is not None else None
    report = DeploymentRehearsalReport(
        ok=ok,
        created_at_ms=int(time.time() * 1000),
        live_upload_attempted=live_attempted,
        controlled_live_uploaded=live_uploaded,
        steps=tuple(steps),
        output_path=str(out) if out is not None else None,
    )
    _write_json(out, report.to_dict())
    return report

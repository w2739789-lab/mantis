from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path
from typing import Any

from sn123_mantis_miner.ops.heartbeat import heartbeat_status
from sn123_mantis_miner.ops.component_logging import log_file_for_component
from sn123_mantis_miner.settings import Settings


def _tail_jsonl(path: Path, *, max_lines: int = 5) -> list[dict[str, Any]]:
    if not path.is_file() or max_lines <= 0:
        return []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out: list[dict[str, Any]] = []
    for line in lines[-max_lines:]:
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            out.append({"message": line})
    return out


def build_operational_status(
    settings: Settings,
    *,
    tail_log_lines: int = 3,
) -> dict[str, Any]:
    """Aggregate miner/data-worker heartbeats and log pointers for monitoring."""
    miner = heartbeat_status(settings.heartbeat_path, max_age_seconds=settings.heartbeat_max_age_seconds)
    data_worker = heartbeat_status(
        settings.data_worker_heartbeat_path,
        max_age_seconds=settings.data_worker_heartbeat_max_age_seconds,
    )

    miner_log = Path(settings.log_dir) / log_file_for_component(settings, "miner")
    data_log = Path(settings.log_dir) / log_file_for_component(settings, "data_worker")

    warnings: list[str] = []
    if data_worker["status"] == "missing":
        warnings.append("data worker heartbeat missing")
    elif not data_worker["ok"]:
        warnings.extend(data_worker.get("warnings", []))
        warnings.extend(data_worker.get("errors", []))

    if not miner["ok"]:
        warnings.extend(miner.get("warnings", []))
        warnings.extend(miner.get("errors", []))

    # Miner heartbeat is the primary production signal.
    overall_ok = bool(miner["ok"])

    return {
        "ok": overall_ok,
        "generated_at_ms": int(time.time() * 1000),
        "dry_run": settings.dry_run,
        "miner": miner,
        "data_worker": data_worker,
        "warnings": warnings,
        "logs": {
            "miner_log": str(miner_log),
            "data_worker_log": str(data_log),
            "alerts_log": str(settings.alert_file_path) if settings.alert_file_path else None,
            "miner_tail": _tail_jsonl(miner_log, max_lines=tail_log_lines),
            "data_worker_tail": _tail_jsonl(data_log, max_lines=tail_log_lines),
        },
    }


def write_operational_status(settings: Settings, report: dict[str, Any] | None = None) -> Path:
    target = Path(settings.operational_status_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(report or build_operational_status(settings), indent=2, sort_keys=True).encode("utf-8")
    with tempfile.NamedTemporaryFile(
        "wb",
        delete=False,
        dir=str(target.parent),
        prefix=f".{target.name}.",
        suffix=".tmp",
    ) as fh:
        tmp = Path(fh.name)
        fh.write(body)
        fh.flush()
    tmp.replace(target)
    return target


def summarize_operational_status(report: dict[str, Any]) -> str:
    miner = report.get("miner", {})
    data_worker = report.get("data_worker", {})
    miner_snap = miner.get("snapshot", {}) if isinstance(miner, dict) else {}
    data_snap = data_worker.get("snapshot", {}) if isinstance(data_worker, dict) else {}
    lines = [
        f"overall_ok={report.get('ok')} dry_run={report.get('dry_run')}",
        (
            "miner: "
            f"ok={miner.get('ok')} status={miner.get('status')} "
            f"mode={miner_snap.get('mode', '?')} cycle_id={miner_snap.get('cycle_id')} "
            f"uploaded={miner_snap.get('uploaded')} public_verified={miner_snap.get('public_verified')} "
            f"age_s={miner.get('age_seconds')}"
        ),
        (
            "data_worker: "
            f"ok={data_worker.get('ok')} status={data_worker.get('status')} "
            f"age_s={data_worker.get('age_seconds')}"
        ),
        f"miner_log: {report.get('logs', {}).get('miner_log')}",
        f"data_worker_log: {report.get('logs', {}).get('data_worker_log')}",
    ]
    warnings = report.get("warnings") or []
    if warnings:
        lines.append("warnings: " + "; ".join(str(w) for w in warnings[:5]))
    return "\n".join(lines)

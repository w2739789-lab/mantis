from __future__ import annotations

import json
import tempfile
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Mapping


@dataclass(frozen=True)
class HeartbeatSnapshot:
    """Last known miner-loop status, written atomically after every cycle."""

    ok: bool
    mode: str
    cycle_id: int | None
    status: str
    timestamp: float = field(default_factory=time.time)
    uploaded: bool = False
    public_verified: bool = False
    repeated_payload: bool = False
    low_variance_challenges: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    details: Mapping[str, Any] = field(default_factory=dict)

    @property
    def age_seconds(self) -> float:
        return max(0.0, time.time() - self.timestamp)


def write_heartbeat(path: str | Path, snapshot: HeartbeatSnapshot) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(asdict(snapshot), indent=2, sort_keys=True, allow_nan=False).encode("utf-8")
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


def read_heartbeat(path: str | Path) -> HeartbeatSnapshot:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return HeartbeatSnapshot(
        ok=bool(data.get("ok", False)),
        mode=str(data.get("mode", "unknown")),
        cycle_id=data.get("cycle_id"),
        status=str(data.get("status", "unknown")),
        timestamp=float(data.get("timestamp", 0.0)),
        uploaded=bool(data.get("uploaded", False)),
        public_verified=bool(data.get("public_verified", False)),
        repeated_payload=bool(data.get("repeated_payload", False)),
        low_variance_challenges=list(data.get("low_variance_challenges", [])),
        warnings=list(data.get("warnings", [])),
        errors=list(data.get("errors", [])),
        details=dict(data.get("details", {})),
    )


def heartbeat_status(path: str | Path, *, max_age_seconds: float) -> dict[str, Any]:
    p = Path(path)
    if not p.exists():
        return {"ok": False, "status": "missing", "age_seconds": None, "errors": ["heartbeat missing"]}
    hb = read_heartbeat(p)
    age = hb.age_seconds
    stale = age > max_age_seconds
    ok = bool(hb.ok and not stale and not hb.errors)
    errors = list(hb.errors)
    if stale:
        errors.append(f"heartbeat stale: age={age:.1f}s > max={max_age_seconds:.1f}s")
    return {
        "ok": ok,
        "status": "stale" if stale else hb.status,
        "age_seconds": age,
        "snapshot": asdict(hb),
        "errors": errors,
        "warnings": list(hb.warnings),
    }

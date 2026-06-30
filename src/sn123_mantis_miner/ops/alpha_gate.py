from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Mapping

from sn123_mantis_miner.evaluation.lane_promotion import ALPHA_TICKER_TO_LANE, expand_lanes, lane_names_for_tickers


@dataclass(frozen=True)
class AlphaGateStatus:
    allowed: bool
    requested_tickers: tuple[str, ...]
    approved_tickers: tuple[str, ...]
    approved_lanes: tuple[str, ...]
    gate_path: str | None = None
    gate_created_at_ms: int | None = None
    warnings: tuple[str, ...] = field(default_factory=tuple)
    errors: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, object]:
        return {
            "allowed": self.allowed,
            "requested_tickers": list(self.requested_tickers),
            "approved_tickers": list(self.approved_tickers),
            "approved_lanes": list(self.approved_lanes),
            "gate_path": self.gate_path,
            "gate_created_at_ms": self.gate_created_at_ms,
            "warnings": list(self.warnings),
            "errors": list(self.errors),
        }


def parse_enabled_alpha_lanes(raw: str | None) -> tuple[str, ...]:
    if raw is None or raw.strip() == "" or raw.strip().lower() == "auto":
        return expand_lanes(["ALL"])
    if raw.strip().lower() in {"none", "off", "false", "0"}:
        return tuple()
    items = [part.strip() for part in raw.split(",") if part.strip()]
    return expand_lanes(items)


def _approved_from_gate(raw: Mapping[str, object]) -> tuple[str, ...]:
    tickers_raw = raw.get("approved_tickers")
    lanes_raw = raw.get("approved_lanes")
    decision = raw.get("decision") if isinstance(raw.get("decision"), Mapping) else None
    if tickers_raw is None and lanes_raw is None and decision is not None:
        tickers_raw = decision.get("approved_tickers")
        lanes_raw = decision.get("approved_lanes")
    if tickers_raw is not None:
        return expand_lanes([str(item) for item in tickers_raw])  # type: ignore[union-attr]
    if lanes_raw is not None:
        return expand_lanes([str(item) for item in lanes_raw])  # type: ignore[union-attr]
    # Stage 9 global gate files only had ok/approved/promoted.  Treat those as
    # all requested lanes, but only after the caller intersects with requested.
    if bool(raw.get("ok") or raw.get("approved") or raw.get("promoted")):
        return expand_lanes(["ALL"])
    return tuple()


def resolve_alpha_gate(
    *,
    use_alpha_models: bool,
    enabled_lanes: str | Iterable[str] | None = "auto",
    require_gate: bool = False,
    gate_path: str | Path | None = None,
    max_gate_age_seconds: float | None = None,
    now_ms: int | None = None,
) -> AlphaGateStatus:
    if now_ms is None:
        now_ms = int(time.time() * 1000)
    if isinstance(enabled_lanes, str) or enabled_lanes is None:
        requested = parse_enabled_alpha_lanes(enabled_lanes)
    else:
        requested = expand_lanes(enabled_lanes)
    if not use_alpha_models:
        return AlphaGateStatus(
            allowed=False,
            requested_tickers=requested,
            approved_tickers=tuple(),
            approved_lanes=tuple(),
            warnings=("alpha models disabled",),
        )
    if not requested:
        return AlphaGateStatus(
            allowed=False,
            requested_tickers=tuple(),
            approved_tickers=tuple(),
            approved_lanes=tuple(),
            warnings=("no alpha lanes requested",),
        )
    if not require_gate:
        return AlphaGateStatus(
            allowed=True,
            requested_tickers=requested,
            approved_tickers=requested,
            approved_lanes=lane_names_for_tickers(requested),
            warnings=("alpha gate not required; using requested lanes",),
        )

    path = Path(gate_path or "artifacts/alpha_deployment_gate.json")
    errors: list[str] = []
    warnings: list[str] = []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return AlphaGateStatus(False, requested, tuple(), tuple(), gate_path=str(path), errors=(f"alpha gate required but file does not exist: {path}",))
    except Exception as exc:
        return AlphaGateStatus(False, requested, tuple(), tuple(), gate_path=str(path), errors=(f"alpha gate could not be read: {exc}",))

    gate_ok = bool(raw.get("ok") or raw.get("approved") or raw.get("promoted"))
    created_at = raw.get("created_at_ms")
    created_ms = int(created_at) if created_at is not None else None
    if not gate_ok:
        errors.append(f"alpha gate denied deployment: {path}")
    if max_gate_age_seconds is not None and max_gate_age_seconds > 0 and created_ms is not None:
        age_ms = int(now_ms) - created_ms
        if age_ms > int(max_gate_age_seconds * 1000):
            errors.append(f"alpha gate is stale: age_seconds={age_ms / 1000:.1f} > {max_gate_age_seconds:.1f}")
    elif created_ms is None:
        warnings.append("alpha gate has no created_at_ms; age check skipped")

    gate_tickers = _approved_from_gate(raw)
    approved = tuple(sorted(set(requested).intersection(gate_tickers)))
    if gate_ok and not approved:
        errors.append("alpha gate approved no requested lanes")
    return AlphaGateStatus(
        allowed=gate_ok and not errors and bool(approved),
        requested_tickers=requested,
        approved_tickers=approved,
        approved_lanes=lane_names_for_tickers(approved),
        gate_path=str(path),
        gate_created_at_ms=created_ms,
        warnings=tuple(warnings),
        errors=tuple(errors),
    )

from __future__ import annotations

import json
import statistics
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from sn123_mantis_miner.payload.freshness import payload_signature


@dataclass(frozen=True)
class StaleCheckResult:
    ok: bool
    signature: str
    repeated_payload: bool = False
    low_variance_challenges: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


class PersistentStaleMonitor:
    """File-backed freshness monitor so restart loops can still detect repetition."""

    def __init__(
        self,
        path: str | Path,
        *,
        max_history: int = 64,
        repeated_lookback: int = 3,
        min_std: float = 1e-8,
        min_points: int = 5,
        fail_repeated: bool = False,
        fail_low_variance: bool = False,
    ) -> None:
        self.path = Path(path)
        self.max_history = max(2, int(max_history))
        self.repeated_lookback = max(2, int(repeated_lookback))
        self.min_std = float(min_std)
        self.min_points = max(2, int(min_points))
        self.fail_repeated = bool(fail_repeated)
        self.fail_low_variance = bool(fail_low_variance)
        self.signatures: list[str] = []
        self.challenge_history: dict[str, list[float]] = {}
        self._load()

    def check_and_update(self, embeddings: Mapping[str, Any]) -> StaleCheckResult:
        signature = payload_signature(embeddings)
        next_signatures = [*self.signatures, signature][-self.max_history :]
        repeated = False
        if len(next_signatures) >= self.repeated_lookback:
            recent = next_signatures[-self.repeated_lookback :]
            repeated = len(set(recent)) == 1

        for ticker, value in embeddings.items():
            hist = self.challenge_history.setdefault(str(ticker), [])
            hist.append(_challenge_magnitude(value))
            del hist[: max(0, len(hist) - self.max_history)]

        low_variance: list[str] = []
        for ticker, hist in self.challenge_history.items():
            if len(hist) >= self.min_points and statistics.pstdev(hist) < self.min_std:
                low_variance.append(ticker)

        self.signatures = next_signatures
        self._save()

        warnings: list[str] = []
        errors: list[str] = []
        if repeated:
            msg = f"payload signature repeated for last {self.repeated_lookback} cycles"
            (errors if self.fail_repeated else warnings).append(msg)
        if low_variance:
            msg = "low variance challenge outputs: " + ", ".join(low_variance)
            (errors if self.fail_low_variance else warnings).append(msg)

        return StaleCheckResult(
            ok=not errors,
            signature=signature,
            repeated_payload=repeated,
            low_variance_challenges=low_variance,
            warnings=warnings,
            errors=errors,
        )

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.signatures = list(data.get("signatures", []))[-self.max_history :]
            self.challenge_history = {
                str(k): [float(x) for x in list(v)[-self.max_history :]]
                for k, v in dict(data.get("challenge_history", {})).items()
            }
        except Exception:
            self.signatures = []
            self.challenge_history = {}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        body = json.dumps(
            {
                "signatures": self.signatures[-self.max_history :],
                "challenge_history": self.challenge_history,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        with tempfile.NamedTemporaryFile(
            "wb",
            delete=False,
            dir=str(self.path.parent),
            prefix=f".{self.path.name}.",
            suffix=".tmp",
        ) as fh:
            tmp = Path(fh.name)
            fh.write(body)
            fh.flush()
        tmp.replace(self.path)


def _challenge_magnitude(value: Any) -> float:
    flat = _flatten_numbers(value)
    if not flat:
        return 0.0
    return sum(abs(x) for x in flat) / len(flat)


def _flatten_numbers(value: Any) -> list[float]:
    out: list[float] = []
    if isinstance(value, Mapping):
        for v in value.values():
            out.extend(_flatten_numbers(v))
    elif isinstance(value, (list, tuple)):
        for v in value:
            out.extend(_flatten_numbers(v))
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        out.append(float(value))
    return out

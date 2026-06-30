from __future__ import annotations

import hashlib
import json
import statistics
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Deque, Dict, Mapping


@dataclass
class FreshnessState:
    """Small in-memory anti-staleness monitor for live payloads."""

    max_history: int = 32
    signatures: Deque[str] = field(default_factory=deque)
    challenge_history: Dict[str, Deque[float]] = field(default_factory=dict)

    def update(self, embeddings: Mapping[str, Any]) -> None:
        sig = payload_signature(embeddings)
        self.signatures.append(sig)
        if len(self.signatures) > self.max_history:
            self.signatures.popleft()

        for ticker, value in embeddings.items():
            flat = _flatten_numbers(value)
            mean_abs = sum(abs(x) for x in flat) / max(1, len(flat))
            hist = self.challenge_history.setdefault(ticker, deque())
            hist.append(mean_abs)
            if len(hist) > self.max_history:
                hist.popleft()

    def is_repeated_payload(self, lookback: int = 3) -> bool:
        if len(self.signatures) < lookback:
            return False
        recent = list(self.signatures)[-lookback:]
        return len(set(recent)) == 1

    def low_variance_challenges(self, min_std: float = 1e-8, min_points: int = 5) -> list[str]:
        bad: list[str] = []
        for ticker, hist in self.challenge_history.items():
            if len(hist) >= min_points and statistics.pstdev(hist) < min_std:
                bad.append(ticker)
        return bad


def payload_signature(embeddings: Mapping[str, Any]) -> str:
    encoded = json.dumps(embeddings, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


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

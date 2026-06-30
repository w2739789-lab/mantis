from __future__ import annotations

import hashlib
import math
import time
from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence


def stable_fraction(*parts: object) -> float:
    """Return a deterministic fraction in [0, 1), independent of PYTHONHASHSEED."""
    raw = "|".join(str(p) for p in parts).encode("utf-8")
    digest = hashlib.sha256(raw).digest()
    return int.from_bytes(digest[:8], "big") / float(2**64)


def stable_signed(*parts: object) -> float:
    """Return a deterministic signed value in [-1, 1]."""
    return 2.0 * stable_fraction(*parts) - 1.0


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, float(value)))


def sigmoid(x: float) -> float:
    if x >= 0:
        z = math.exp(-x)
        return 1.0 / (1.0 + z)
    z = math.exp(x)
    return z / (1.0 + z)


def softmax(xs: Iterable[float]) -> list[float]:
    values = [float(x) for x in xs]
    if not values:
        raise ValueError("softmax requires at least one value")
    m = max(values)
    exps = [math.exp(v - m) for v in values]
    total = sum(exps)
    return [v / total for v in exps]


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def std(values: Sequence[float]) -> float:
    if len(values) < 2:
        return 0.0
    mu = mean(values)
    return math.sqrt(sum((v - mu) ** 2 for v in values) / len(values))


def rank_center(values: Mapping[str, float], *, scale: float = 1.0) -> dict[str, float]:
    """Convert arbitrary asset scores into cross-sectional scores in [-scale, scale].

    Ties are deterministic because sorting uses (score, asset).  This is used by
    the data-independent baseline to ensure asset dictionaries have nonconstant
    relative structure without relying on live market data.
    """
    if not values:
        return {}
    items = sorted(values.items(), key=lambda kv: (kv[1], kv[0]))
    n = len(items)
    if n == 1:
        return {items[0][0]: 0.0}
    out: dict[str, float] = {}
    for rank, (asset, _) in enumerate(items):
        centered = (rank / (n - 1)) * 2.0 - 1.0
        out[asset] = clamp(centered * scale, -1.0, 1.0)
    return out


@dataclass(frozen=True)
class BaselineContext:
    """Shared context for Stage 4 deterministic baseline models.

    These models intentionally use no external price/funding data.  They are a
    protocol-safe live-shell baseline: deterministic, bounded, complete, and
    non-constant.  They are not expected to be profitable alpha models.
    """

    cycle_id: int
    amplitude: float = 0.12
    min_probability: float = 1e-4
    max_probability: float = 1.0 - 1e-4

    @classmethod
    def current(cls, *, amplitude: float = 0.12) -> "BaselineContext":
        return cls(cycle_id=int(time.time() // 60), amplitude=amplitude)

    def phase(self, *parts: object) -> float:
        return 2.0 * math.pi * stable_fraction("phase", *parts)

    def oscillator(
        self,
        *parts: object,
        period: float = 97.0,
        amplitude: float | None = None,
        harmonic: float = 0.0,
    ) -> float:
        """Smooth deterministic oscillator that changes by cycle_id.

        A second harmonic is optional to avoid identical sinusoidal structure
        across all challenge lanes.
        """
        amp = self.amplitude if amplitude is None else amplitude
        phase = self.phase(*parts)
        x = 2.0 * math.pi * (self.cycle_id / max(period, 1.0)) + phase
        y = math.sin(x)
        if harmonic:
            y = 0.75 * y + 0.25 * math.sin(2.7 * x + phase / 3.0) * harmonic
        return amp * y

    def bounded_probability(self, value: float) -> float:
        return clamp(value, self.min_probability, self.max_probability)

    def low_amplitude_score(self, *parts: object, scale: float = 1.0, period: float = 97.0) -> float:
        return clamp(
            self.oscillator(*parts, period=period, amplitude=self.amplitude * scale, harmonic=0.8),
            -1.0,
            1.0,
        )

    @property
    def market_pulse(self) -> float:
        return self.oscillator("global", "market", period=89.0, amplitude=self.amplitude, harmonic=0.6)

    @property
    def risk_pulse(self) -> float:
        return self.oscillator("global", "risk", period=233.0, amplitude=self.amplitude, harmonic=1.0)

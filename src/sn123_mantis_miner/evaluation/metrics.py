from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Sequence

EPS = 1e-12


def finite_values(values: Iterable[float]) -> list[float]:
    out: list[float] = []
    for value in values:
        try:
            f = float(value)
        except Exception:
            continue
        if math.isfinite(f):
            out.append(f)
    return out


def mean(values: Sequence[float]) -> float | None:
    vals = finite_values(values)
    if not vals:
        return None
    return sum(vals) / len(vals)


def std(values: Sequence[float]) -> float | None:
    vals = finite_values(values)
    if len(vals) < 2:
        return None
    mu = sum(vals) / len(vals)
    return math.sqrt(sum((v - mu) ** 2 for v in vals) / len(vals))


def _average_ranks(values: Sequence[float]) -> list[float]:
    """Return 1-indexed average ranks, preserving ties deterministically."""
    indexed = sorted((float(v), i) for i, v in enumerate(values))
    ranks = [0.0] * len(indexed)
    i = 0
    while i < len(indexed):
        j = i + 1
        while j < len(indexed) and indexed[j][0] == indexed[i][0]:
            j += 1
        avg_rank = (i + 1 + j) / 2.0
        for k in range(i, j):
            ranks[indexed[k][1]] = avg_rank
        i = j
    return ranks


def binary_auc(scores: Sequence[float], labels: Sequence[int | float]) -> float | None:
    """Mann-Whitney AUC. Returns None when only one class is present."""
    if len(scores) != len(labels):
        raise ValueError("scores and labels must have same length")
    pairs = [(float(s), int(l)) for s, l in zip(scores, labels) if math.isfinite(float(s)) and int(l) in (0, 1)]
    if not pairs:
        return None
    pos = sum(1 for _, label in pairs if label == 1)
    neg = sum(1 for _, label in pairs if label == 0)
    if pos == 0 or neg == 0:
        return None
    ranks = _average_ranks([score for score, _ in pairs])
    rank_sum_pos = sum(rank for rank, (_, label) in zip(ranks, pairs) if label == 1)
    auc = (rank_sum_pos - pos * (pos + 1) / 2.0) / (pos * neg)
    return max(0.0, min(1.0, auc))


def accuracy_from_scores(scores: Sequence[float], labels: Sequence[int | float], *, threshold: float = 0.0) -> float | None:
    if len(scores) != len(labels):
        raise ValueError("scores and labels must have same length")
    pairs = [(float(s), int(l)) for s, l in zip(scores, labels) if int(l) in (0, 1)]
    if not pairs:
        return None
    good = sum(1 for score, label in pairs if int(score >= threshold) == label)
    return good / len(pairs)


def binary_log_loss(probabilities: Sequence[float], labels: Sequence[int | float]) -> float | None:
    if len(probabilities) != len(labels):
        raise ValueError("probabilities and labels must have same length")
    losses: list[float] = []
    for prob, label in zip(probabilities, labels):
        y = int(label)
        if y not in (0, 1):
            continue
        p = min(1.0 - EPS, max(EPS, float(prob)))
        losses.append(-(y * math.log(p) + (1 - y) * math.log(1.0 - p)))
    return mean(losses)


def multiclass_accuracy(probabilities: Sequence[Sequence[float]], labels: Sequence[int]) -> float | None:
    if len(probabilities) != len(labels):
        raise ValueError("probabilities and labels must have same length")
    total = 0
    good = 0
    for probs, label in zip(probabilities, labels):
        if label < 0 or not probs:
            continue
        pred = max(range(len(probs)), key=lambda i: float(probs[i]))
        total += 1
        good += int(pred == int(label))
    return None if total == 0 else good / total


def multiclass_log_loss(probabilities: Sequence[Sequence[float]], labels: Sequence[int]) -> float | None:
    if len(probabilities) != len(labels):
        raise ValueError("probabilities and labels must have same length")
    losses: list[float] = []
    for probs, label in zip(probabilities, labels):
        if not probs or label < 0 or label >= len(probs):
            continue
        p = max(EPS, min(1.0 - EPS, float(probs[int(label)])))
        losses.append(-math.log(p))
    return mean(losses)


def pearson(x: Sequence[float], y: Sequence[float]) -> float | None:
    if len(x) != len(y):
        raise ValueError("x and y must have same length")
    pairs = [(float(a), float(b)) for a, b in zip(x, y) if math.isfinite(float(a)) and math.isfinite(float(b))]
    if len(pairs) < 2:
        return None
    xs, ys = zip(*pairs)
    mx = sum(xs) / len(xs)
    my = sum(ys) / len(ys)
    vx = sum((v - mx) ** 2 for v in xs)
    vy = sum((v - my) ** 2 for v in ys)
    if vx <= EPS or vy <= EPS:
        return None
    cov = sum((a - mx) * (b - my) for a, b in pairs)
    return max(-1.0, min(1.0, cov / math.sqrt(vx * vy)))


def spearman(x: Sequence[float], y: Sequence[float]) -> float | None:
    if len(x) != len(y):
        raise ValueError("x and y must have same length")
    if len(x) < 2:
        return None
    return pearson(_average_ranks([float(v) for v in x]), _average_ranks([float(v) for v in y]))


def sharpe(returns: Sequence[float], *, periods_per_year: float | None = None) -> float | None:
    vals = finite_values(returns)
    if len(vals) < 2:
        return None
    mu = sum(vals) / len(vals)
    sigma = math.sqrt(sum((v - mu) ** 2 for v in vals) / len(vals))
    if sigma <= EPS:
        return None
    ratio = mu / sigma
    if periods_per_year is not None and periods_per_year > 0:
        ratio *= math.sqrt(periods_per_year)
    return ratio


@dataclass(frozen=True)
class MetricSummary:
    samples: int
    auc: float | None = None
    accuracy: float | None = None
    log_loss: float | None = None
    spearman: float | None = None
    mean_pnl: float | None = None
    sharpe: float | None = None
    mean_score: float | None = None
    score_std: float | None = None

    def to_dict(self) -> dict[str, float | int | None]:
        return {
            "samples": self.samples,
            "auc": self.auc,
            "accuracy": self.accuracy,
            "log_loss": self.log_loss,
            "spearman": self.spearman,
            "mean_pnl": self.mean_pnl,
            "sharpe": self.sharpe,
            "mean_score": self.mean_score,
            "score_std": self.score_std,
        }

    def main_score(self) -> float | None:
        for value in (self.auc, self.spearman, self.sharpe, self.accuracy):
            if value is not None:
                return float(value)
        if self.mean_pnl is not None:
            return float(self.mean_pnl)
        return None

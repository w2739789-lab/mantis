from typing import Any, Mapping

from sn123_mantis_miner.mantis_public import config
from sn123_mantis_miner.payload.assemble import build_baseline_embeddings_dict
from sn123_mantis_miner.payload.validate import validate_embeddings


def flatten(value: Any) -> list[float]:
    out: list[float] = []
    def walk(obj: Any) -> None:
        if isinstance(obj, Mapping):
            for key in sorted(obj.keys()):
                walk(obj[key])
        elif isinstance(obj, (list, tuple)):
            for item in obj:
                walk(item)
        else:
            out.append(float(obj))
    walk(value)
    return out


def std(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    mu = sum(values) / len(values)
    return (sum((x - mu) ** 2 for x in values) / len(values)) ** 0.5


def test_baseline_has_temporal_variance_by_challenge():
    series = {c["ticker"]: [] for c in config.CHALLENGES}
    for cycle in range(200, 224):
        payload = build_baseline_embeddings_dict(cycle_id=cycle, amplitude=0.12)
        result = validate_embeddings(payload)
        assert result.ok, result.errors
        for ticker, value in payload.items():
            series[ticker].extend(flatten(value))
    # Much stronger than the Stage 3 stale guard default, but still modest.
    assert all(std(values) > 1e-4 for values in series.values())


def test_amplitude_parameter_changes_payload_strength():
    small = build_baseline_embeddings_dict(cycle_id=321, amplitude=0.04)
    large = build_baseline_embeddings_dict(cycle_id=321, amplitude=0.20)
    assert small != large
    assert validate_embeddings(small).ok
    assert validate_embeddings(large).ok

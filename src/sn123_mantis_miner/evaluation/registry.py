from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from sn123_mantis_miner.evaluation.runner import BacktestReport


@dataclass(frozen=True)
class ModelVersion:
    version_id: str
    name: str
    created_at_ms: int
    description: str = ""
    code_ref: str = ""
    config: dict[str, object] = field(default_factory=dict)
    report_path: str | None = None
    aggregate_score: float | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "version_id": self.version_id,
            "name": self.name,
            "created_at_ms": self.created_at_ms,
            "description": self.description,
            "code_ref": self.code_ref,
            "config": self.config,
            "report_path": self.report_path,
            "aggregate_score": self.aggregate_score,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "ModelVersion":
        return cls(
            version_id=str(raw["version_id"]),
            name=str(raw.get("name") or raw["version_id"]),
            created_at_ms=int(raw.get("created_at_ms") or 0),
            description=str(raw.get("description") or ""),
            code_ref=str(raw.get("code_ref") or ""),
            config=dict(raw.get("config") or {}),
            report_path=None if raw.get("report_path") is None else str(raw.get("report_path")),
            aggregate_score=None if raw.get("aggregate_score") is None else float(raw.get("aggregate_score")),
        )


class ModelRegistry:
    """Small JSON registry for local model/backtest versions.

    This deliberately stays simple: the registry records model metadata and the
    report path produced by Stage 8.  It is not coupled to the live submitter.
    """

    def __init__(self, path: str | Path = "artifacts/model_registry.json") -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _load_raw(self) -> dict[str, object]:
        if not self.path.exists():
            return {"versions": []}
        return json.loads(self.path.read_text(encoding="utf-8"))

    def _write_raw(self, raw: Mapping[str, object]) -> None:
        self.path.write_text(json.dumps(raw, indent=2, sort_keys=True), encoding="utf-8")

    def list_versions(self) -> list[ModelVersion]:
        raw = self._load_raw()
        return [ModelVersion.from_dict(v) for v in raw.get("versions", [])]  # type: ignore[arg-type]

    def get(self, version_id: str) -> ModelVersion | None:
        for version in self.list_versions():
            if version.version_id == version_id:
                return version
        return None

    def register(
        self,
        *,
        version_id: str,
        name: str,
        description: str = "",
        code_ref: str = "",
        config: Mapping[str, object] | None = None,
        report: BacktestReport | None = None,
        report_path: str | Path | None = None,
        overwrite: bool = False,
    ) -> ModelVersion:
        versions = self.list_versions()
        if not overwrite and any(v.version_id == version_id for v in versions):
            raise ValueError(f"model version already exists: {version_id}")
        aggregate_score = report.aggregate_score() if report is not None else None
        if report_path is None and report is not None:
            report_path = f"artifacts/backtests/{version_id}.json"
            report.write_json(report_path)
        version = ModelVersion(
            version_id=version_id,
            name=name,
            created_at_ms=int(time.time() * 1000),
            description=description,
            code_ref=code_ref,
            config=dict(config or {}),
            report_path=None if report_path is None else str(report_path),
            aggregate_score=aggregate_score,
        )
        updated = [v for v in versions if v.version_id != version_id] + [version]
        self._write_raw({"versions": [v.to_dict() for v in sorted(updated, key=lambda v: v.created_at_ms)]})
        return version


def compare_reports(candidate: BacktestReport, baseline: BacktestReport) -> dict[str, object]:
    candidate_map = candidate.challenge_map
    baseline_map = baseline.challenge_map
    rows = []
    improved = 0
    regressed = 0
    for ticker, cand in candidate_map.items():
        base = baseline_map.get(ticker)
        cand_score = cand.metric.main_score()
        base_score = base.metric.main_score() if base is not None else None
        delta = None if cand_score is None or base_score is None else cand_score - base_score
        if delta is not None:
            if delta > 0:
                improved += 1
            elif delta < 0:
                regressed += 1
        rows.append(
            {
                "ticker": ticker,
                "candidate_score": cand_score,
                "baseline_score": base_score,
                "delta": delta,
                "candidate_samples": cand.samples,
                "baseline_samples": None if base is None else base.samples,
            }
        )
    cand_agg = candidate.aggregate_score()
    base_agg = baseline.aggregate_score()
    return {
        "candidate_model": candidate.model_version,
        "baseline_model": baseline.model_version,
        "candidate_aggregate_score": cand_agg,
        "baseline_aggregate_score": base_agg,
        "aggregate_delta": None if cand_agg is None or base_agg is None else cand_agg - base_agg,
        "improved_challenges": improved,
        "regressed_challenges": regressed,
        "rows": rows,
    }

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping

from sn123_mantis_miner.evaluation.datalog_store import (
    DatalogInfo,
    EmbeddingProvider,
    create_overlay_database,
    ensure_datalog,
    inspect_datalog,
    list_overlay_sidx,
)
from sn123_mantis_miner.evaluation.validator_bridge import ValidatorSalienceResult, run_validator_salience
from sn123_mantis_miner.payload.assemble import build_live_embeddings_dict
from sn123_mantis_miner.settings import Settings


@dataclass(frozen=True)
class DatalogReplayConfig:
    datalog_path: Path
    hotkey: str
    mode: str = "observe"  # observe | counterfactual
    overlay_samples: int = 96
    overlay_stride: int = 1
    overlay_ticker: str = "ETH"
    model_mode: str = "data"  # data | alpha | baseline
    max_block_number: int | None = None
    validator_root: Path | None = None
    download_if_missing: bool = True
    clone_validator: bool = True
    datalog_url: str | None = None


@dataclass(frozen=True)
class DatalogReplayComparison:
    baseline_general: float
    candidate_general: float
    delta_general: float
    baseline_by_challenge: dict[str, float]
    candidate_by_challenge: dict[str, float]
    delta_by_challenge: dict[str, float]

    def to_dict(self) -> dict[str, Any]:
        return {
            "baseline_general": self.baseline_general,
            "candidate_general": self.candidate_general,
            "delta_general": self.delta_general,
            "baseline_by_challenge": self.baseline_by_challenge,
            "candidate_by_challenge": self.candidate_by_challenge,
            "delta_by_challenge": self.delta_by_challenge,
        }


@dataclass(frozen=True)
class DatalogReplayReport:
    ok: bool
    mode: str
    hotkey: str
    datalog_path: str
    datalog_info: dict[str, Any]
    overlay: dict[str, Any] | None
    observed: dict[str, Any] | None
    counterfactual: dict[str, Any] | None
    comparison: dict[str, Any] | None
    warnings: tuple[str, ...] = field(default_factory=tuple)
    errors: tuple[str, ...] = field(default_factory=tuple)
    created_at_ms: int = field(default_factory=lambda: int(time.time() * 1000))

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "mode": self.mode,
            "hotkey": self.hotkey,
            "datalog_path": self.datalog_path,
            "created_at_ms": self.created_at_ms,
            "datalog_info": self.datalog_info,
            "overlay": self.overlay,
            "observed": self.observed,
            "counterfactual": self.counterfactual,
            "comparison": self.comparison,
            "warnings": list(self.warnings),
            "errors": list(self.errors),
        }

    def write_json(self, path: str | Path) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(self.to_dict(), indent=2, sort_keys=True), encoding="utf-8")


def _salience_summary(result: ValidatorSalienceResult, hotkey: str, *, top_n: int = 10) -> dict[str, Any]:
    return {
        "hotkey_general_salience": result.hotkey_salience(hotkey),
        "hotkey_rank": _hotkey_rank(result.general, hotkey),
        "top_hotkeys": result.ranked_general(limit=top_n),
        "challenge_salience": {
            ticker: result.challenge_salience(ticker, hotkey)
            for ticker in sorted(result.breakdown)
        },
    }


def _hotkey_rank(scores: Mapping[str, float], hotkey: str) -> int | None:
    if hotkey not in scores:
        return None
    ordered = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    for idx, (hk, _score) in enumerate(ordered, start=1):
        if hk == hotkey:
            return idx
    return None


def _comparison(
    baseline: ValidatorSalienceResult,
    candidate: ValidatorSalienceResult,
    hotkey: str,
) -> DatalogReplayComparison:
    baseline_general = baseline.hotkey_salience(hotkey)
    candidate_general = candidate.hotkey_salience(hotkey)
    tickers = sorted(set(baseline.breakdown) | set(candidate.breakdown))
    baseline_by_challenge = {t: baseline.challenge_salience(t, hotkey) for t in tickers}
    candidate_by_challenge = {t: candidate.challenge_salience(t, hotkey) for t in tickers}
    delta_by_challenge = {
        t: candidate_by_challenge[t] - baseline_by_challenge[t] for t in tickers
    }
    return DatalogReplayComparison(
        baseline_general=baseline_general,
        candidate_general=candidate_general,
        delta_general=candidate_general - baseline_general,
        baseline_by_challenge=baseline_by_challenge,
        candidate_by_challenge=candidate_by_challenge,
        delta_by_challenge=delta_by_challenge,
    )


def build_settings_embedding_provider(
    settings: Settings,
    *,
    model_mode: str,
) -> EmbeddingProvider:
    use_data = model_mode != "baseline"
    use_alpha = model_mode == "alpha"

    def provider(cycle_id: int) -> Mapping[str, Any]:
        return build_live_embeddings_dict(
            use_data_models=use_data,
            use_alpha_models=use_alpha,
            cache_path=str(settings.data_cache_path),
            cycle_id=int(cycle_id),
            interval_ms=settings.market_candle_interval_ms,
            amplitude=settings.baseline_amplitude,
            market_lookback=settings.data_market_lookback,
            funding_lookback=settings.data_funding_lookback,
        )

    return provider


def run_datalog_replay(
    cfg: DatalogReplayConfig,
    *,
    embedding_provider: EmbeddingProvider | None = None,
) -> DatalogReplayReport:
    warnings: list[str] = []
    errors: list[str] = []

    datalog_path = Path(cfg.datalog_path)
    if cfg.download_if_missing and not datalog_path.is_file():
        ensure_datalog(datalog_path, url=cfg.datalog_url)
    if not datalog_path.is_file():
        return DatalogReplayReport(
            ok=False,
            mode=cfg.mode,
            hotkey=cfg.hotkey,
            datalog_path=str(datalog_path),
            datalog_info={},
            overlay=None,
            observed=None,
            counterfactual=None,
            comparison=None,
            errors=(f"datalog not found: {datalog_path}",),
        )

    info: DatalogInfo = inspect_datalog(datalog_path)
    if cfg.hotkey not in info.hotkeys and cfg.mode == "observe":
        warnings.append(
            f"hotkey {cfg.hotkey} not present in datalog; observed salience will likely be zero"
        )

    observed_result: ValidatorSalienceResult | None = None
    counterfactual_result: ValidatorSalienceResult | None = None
    overlay_meta: dict[str, Any] | None = None
    comparison: DatalogReplayComparison | None = None

    try:
        if cfg.mode in {"observe", "counterfactual"}:
            observed_result = run_validator_salience(
                datalog_path,
                validator_root=cfg.validator_root,
                max_block_number=cfg.max_block_number,
                clone_validator=cfg.clone_validator,
            )

        if cfg.mode == "counterfactual":
            if embedding_provider is None:
                raise ValueError("counterfactual mode requires an embedding provider")
            sidx_values = list_overlay_sidx(
                datalog_path,
                ticker=cfg.overlay_ticker,
                limit=cfg.overlay_samples,
            )
            if cfg.overlay_stride > 1:
                sidx_values = sidx_values[:: cfg.overlay_stride]
            if not sidx_values:
                errors.append("no overlay sidx values found in datalog")
            else:
                overlay_db, patched = create_overlay_database(
                    datalog_path,
                    hotkey=cfg.hotkey,
                    provider=embedding_provider,
                    sidx_values=sidx_values,
                )
                overlay_meta = {
                    "overlay_db": str(overlay_db),
                    "overlay_samples_requested": cfg.overlay_samples,
                    "overlay_samples_used": len(sidx_values),
                    "overlay_stride": cfg.overlay_stride,
                    "overlay_ticker": cfg.overlay_ticker,
                    "patched_rows_by_ticker": patched,
                }
                counterfactual_result = run_validator_salience(
                    overlay_db,
                    validator_root=cfg.validator_root,
                    max_block_number=cfg.max_block_number,
                    clone_validator=False,
                )
                if observed_result is not None:
                    comparison = _comparison(observed_result, counterfactual_result, cfg.hotkey)
                warnings.append(
                    "counterfactual overlay uses current local cache/features at historical sidx; "
                    "for best fidelity populate historical causal cache aligned to datalog times"
                )
    except Exception as exc:
        errors.append(str(exc))

    ok = not errors
    return DatalogReplayReport(
        ok=ok,
        mode=cfg.mode,
        hotkey=cfg.hotkey,
        datalog_path=str(datalog_path),
        datalog_info=info.to_dict(),
        overlay=overlay_meta,
        observed=None if observed_result is None else _salience_summary(observed_result, cfg.hotkey),
        counterfactual=None
        if counterfactual_result is None
        else _salience_summary(counterfactual_result, cfg.hotkey),
        comparison=None if comparison is None else comparison.to_dict(),
        warnings=tuple(warnings),
        errors=tuple(errors),
    )


def run_datalog_replay_from_settings(
    settings: Settings,
    cfg: DatalogReplayConfig,
) -> DatalogReplayReport:
    provider = None
    if cfg.mode == "counterfactual":
        provider = build_settings_embedding_provider(settings, model_mode=cfg.model_mode)
    return run_datalog_replay(cfg, embedding_provider=provider)

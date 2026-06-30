from __future__ import annotations

from dataclasses import replace

from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.funding_data import SyntheticFundingRateSource
from sn123_mantis_miner.data.market_data import SyntheticCandleSource
from sn123_mantis_miner.data.schemas import MS_PER_HOUR, MS_PER_MINUTE
from sn123_mantis_miner.evaluation.promotion import PromotionRules, evaluate_promotion
from sn123_mantis_miner.evaluation.registry import ModelRegistry, compare_reports
from sn123_mantis_miner.evaluation.runner import BacktestConfig, run_backtest
from sn123_mantis_miner.features.market_features import required_funding_symbols, required_market_symbols


def _report(tmp_path, version: str, amplitude: float = 0.12):
    db = tmp_path / f"{version}.sqlite3"
    start_ms = 1_700_000_000_000
    candles = SyntheticCandleSource(symbols=required_market_symbols(), start_ms=start_ms, periods=900, interval_ms=MS_PER_MINUTE).load_candles()
    rates = SyntheticFundingRateSource(symbols=required_funding_symbols(), start_ms=start_ms, periods=140, interval_ms=8 * MS_PER_HOUR).load_funding_rates()
    with CausalDataCache(db) as cache:
        cache.upsert_many(candles=candles, funding_rates=rates)
    return run_backtest(BacktestConfig(cache_path=db, max_samples=8, stride_bars=20, warmup_bars=120, model_version=version, amplitude=amplitude))


def test_model_registry_registers_report(tmp_path) -> None:
    report = _report(tmp_path, "candidate")
    registry = ModelRegistry(tmp_path / "registry.json")
    version = registry.register(version_id="candidate", name="Candidate", report=report, overwrite=True)
    assert version.aggregate_score == report.aggregate_score()
    assert registry.get("candidate") is not None


def test_compare_reports_and_promotion_gate(tmp_path) -> None:
    baseline = _report(tmp_path, "baseline", amplitude=0.10)
    candidate = _report(tmp_path, "candidate", amplitude=0.12)
    comparison = compare_reports(candidate, baseline)
    assert comparison["candidate_model"] == "candidate"
    decision = evaluate_promotion(
        candidate,
        baseline=baseline,
        rules=PromotionRules(min_total_eval_times=4, min_samples_per_challenge=1, min_aggregate_delta=-1.0, max_regressed_challenges=12, min_auc_for_binary=0.0, min_accuracy_for_multiclass=0.0),
    )
    assert decision.ok, decision.reasons

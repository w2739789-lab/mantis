from __future__ import annotations

from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.funding_data import SyntheticFundingRateSource
from sn123_mantis_miner.data.market_data import SyntheticCandleSource
from sn123_mantis_miner.data.schemas import MS_PER_HOUR, MS_PER_MINUTE
from sn123_mantis_miner.evaluation.labels import build_challenge_examples, max_horizon_bars
from sn123_mantis_miner.evaluation.runner import BacktestConfig, BacktestReport, run_backtest
from sn123_mantis_miner.evaluation.windows import choose_evaluation_times
from sn123_mantis_miner.features.market_features import required_funding_symbols, required_market_symbols
from sn123_mantis_miner.models.data_engine import build_data_driven_embeddings_from_cache
from sn123_mantis_miner.payload.validate import validate_embeddings


def _build_stage8_cache(path, *, periods: int = 900, funding_periods: int = 140) -> tuple[int, int]:
    start_ms = 1_700_000_000_000
    market_symbols = required_market_symbols()
    funding_symbols = required_funding_symbols()
    candles = SyntheticCandleSource(symbols=market_symbols, start_ms=start_ms, periods=periods, interval_ms=MS_PER_MINUTE).load_candles()
    rates = SyntheticFundingRateSource(symbols=funding_symbols, start_ms=start_ms, periods=funding_periods, interval_ms=8 * MS_PER_HOUR).load_funding_rates()
    with CausalDataCache(path) as cache:
        cache.upsert_many(candles=candles, funding_rates=rates)
    return start_ms, start_ms + periods * MS_PER_MINUTE


def test_choose_evaluation_times_respects_warmup_and_future_horizon(tmp_path) -> None:
    db = tmp_path / "stage8.sqlite3"
    start_ms, end_ms = _build_stage8_cache(db)
    with CausalDataCache(db) as cache:
        times = choose_evaluation_times(cache, horizon_bars=max_horizon_bars(), warmup_bars=120, max_samples=12, stride_bars=10)
    assert len(times) == 12
    assert min(times) > start_ms
    assert max(times) < end_ms - max_horizon_bars() * MS_PER_MINUTE


def test_label_builder_uses_future_labels_but_predictions_are_causal(tmp_path) -> None:
    db = tmp_path / "stage8.sqlite3"
    _build_stage8_cache(db)
    with CausalDataCache(db) as cache:
        as_of = choose_evaluation_times(cache, horizon_bars=max_horizon_bars(), warmup_bars=120, max_samples=1)[0]
        payload, bundle, _fallback = build_data_driven_embeddings_from_cache(cache, as_of_ms=as_of, interval_ms=MS_PER_MINUTE)
        bundle.require_no_future_leakage()
        assert validate_embeddings(payload).ok
        examples = build_challenge_examples(cache, {"ticker": "ETH", "loss_func": "binary", "blocks_ahead": 300}, payload["ETH"], as_of_ms=as_of)
    assert len(examples) == 1
    assert examples[0].future_return is not None


def test_run_backtest_report_roundtrip(tmp_path) -> None:
    db = tmp_path / "stage8.sqlite3"
    _build_stage8_cache(db)
    report = run_backtest(BacktestConfig(cache_path=db, max_samples=10, stride_bars=12, warmup_bars=120, model_version="test-v1"))
    assert report.payload_valid_rate == 1.0
    assert len(report.evaluation_times_ms) == 10
    assert report.aggregate_score() is not None
    assert all(result.samples > 0 for result in report.challenge_results if result.loss_func != "funding_xsec" or result.samples >= 0)
    out = tmp_path / "report.json"
    report.write_json(out)
    loaded = BacktestReport.from_json(out)
    assert loaded.model_version == "test-v1"
    assert loaded.aggregate_score() == report.aggregate_score()

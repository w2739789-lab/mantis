from __future__ import annotations

from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.coverage import build_data_coverage_report
from sn123_mantis_miner.data.funding_data import SyntheticFundingRateSource
from sn123_mantis_miner.data.market_data import SyntheticCandleSource
from sn123_mantis_miner.data.schemas import MS_PER_HOUR, MS_PER_MINUTE
from sn123_mantis_miner.features.market_features import required_funding_symbols, required_market_symbols
from sn123_mantis_miner.research.diagnostics import diagnose_features, diagnose_signals


def _cache(db, periods: int = 360, funding_periods: int = 60) -> int:
    start = 1_700_000_000_000
    candles = SyntheticCandleSource(symbols=required_market_symbols(), start_ms=start, periods=periods, interval_ms=MS_PER_MINUTE).load_candles()
    rates = SyntheticFundingRateSource(symbols=required_funding_symbols(), start_ms=start, periods=funding_periods, interval_ms=8 * MS_PER_HOUR).load_funding_rates()
    with CausalDataCache(db) as cache:
        cache.upsert_many(candles=candles, funding_rates=rates)
    return start + (periods - 1) * MS_PER_MINUTE


def test_data_coverage_report_identifies_full_sample_cache(tmp_path) -> None:
    db = tmp_path / "coverage.sqlite3"
    as_of_ms = _cache(db)
    with CausalDataCache(db) as cache:
        report = build_data_coverage_report(cache, as_of_ms=as_of_ms, interval_ms=MS_PER_MINUTE, max_candle_age_ms=MS_PER_MINUTE, max_funding_age_ms=10 * MS_PER_HOUR)
    assert report.ok
    assert report.market_coverage == 1.0
    assert report.funding_coverage == 1.0
    assert not report.missing_market_symbols


def test_feature_and_signal_diagnostics_are_serializable(tmp_path) -> None:
    db = tmp_path / "diag.sqlite3"
    as_of_ms = _cache(db)
    with CausalDataCache(db) as cache:
        feature_report = diagnose_features(cache, as_of_ms=as_of_ms, interval_ms=MS_PER_MINUTE, max_candle_age_ms=MS_PER_MINUTE, max_funding_age_ms=10 * MS_PER_HOUR)
        signal_report = diagnose_signals(cache, evaluation_times_ms=[as_of_ms - 5 * MS_PER_MINUTE, as_of_ms], model_mode="alpha", interval_ms=MS_PER_MINUTE)
    assert feature_report.to_dict()["coverage"]["market_coverage"] == 1.0
    assert signal_report.payload_valid_rate == 1.0
    assert len(signal_report.challenge_stats) >= 12

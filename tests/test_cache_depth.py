from __future__ import annotations

from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.funding_data import SyntheticFundingRateSource
from sn123_mantis_miner.data.market_data import SyntheticCandleSource
from sn123_mantis_miner.data.schemas import MS_PER_HOUR, MS_PER_MINUTE
from sn123_mantis_miner.evaluation.cache_depth import adaptive_backtest_times, assess_cache_depth
from sn123_mantis_miner.evaluation.labels import max_horizon_bars
from sn123_mantis_miner.features.market_features import required_funding_symbols, required_market_symbols


def _build_shallow_cache(path, *, periods: int = 240) -> None:
    start_ms = 1_700_000_000_000
    candles = SyntheticCandleSource(
        symbols=required_market_symbols(),
        start_ms=start_ms,
        periods=periods,
        interval_ms=MS_PER_MINUTE,
    ).load_candles()
    rates = SyntheticFundingRateSource(
        symbols=required_funding_symbols(),
        start_ms=start_ms,
        periods=40,
        interval_ms=8 * MS_PER_HOUR,
    ).load_funding_rates()
    with CausalDataCache(path) as cache:
        cache.upsert_many(candles=candles, funding_rates=rates)


def test_adaptive_backtest_times_fits_shallow_cache(tmp_path) -> None:
    db = tmp_path / "shallow.sqlite3"
    _build_shallow_cache(db, periods=240)
    with CausalDataCache(db) as cache:
        warmup, horizon, times = adaptive_backtest_times(cache, warmup_bars=120, horizon_bars=max_horizon_bars())
        status = assess_cache_depth(cache, warmup_bars=120, horizon_bars=max_horizon_bars())
    assert len(times) >= 4
    assert horizon < max_horizon_bars()
    assert status.sufficient_for_backtest
    assert status.evaluation_times == len(times)


def test_assess_cache_depth_empty_cache(tmp_path) -> None:
    db = tmp_path / "empty.sqlite3"
    with CausalDataCache(db) as cache:
        status = assess_cache_depth(cache)
    assert status.candle_count == 0
    assert not status.sufficient_for_backtest

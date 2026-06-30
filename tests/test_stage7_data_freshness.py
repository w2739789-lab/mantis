from __future__ import annotations

from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.freshness import check_cache_freshness
from sn123_mantis_miner.data.market_data import SyntheticCandleSource
from sn123_mantis_miner.data.schemas import MS_PER_MINUTE


def test_cache_freshness_reports_ok_without_future_leakage(tmp_path) -> None:
    db = tmp_path / "fresh.sqlite3"
    candles = SyntheticCandleSource(symbols=["BTC"], start_ms=0, periods=3, interval_ms=MS_PER_MINUTE).load_candles()
    with CausalDataCache(db) as cache:
        cache.upsert_candles(candles)
        status = check_cache_freshness(
            cache,
            as_of_ms=3 * MS_PER_MINUTE,
            candle_symbols=["BTC"],
            funding_symbols=[],
            interval_ms=MS_PER_MINUTE,
            max_candle_age_ms=MS_PER_MINUTE,
            max_funding_age_ms=86_400_000,
            require_all_candles=True,
        )
    assert status.ok
    assert status.row_counts["candles"] == 3


def test_cache_freshness_flags_missing_required_symbol(tmp_path) -> None:
    db = tmp_path / "missing.sqlite3"
    with CausalDataCache(db) as cache:
        status = check_cache_freshness(
            cache,
            as_of_ms=3 * MS_PER_MINUTE,
            candle_symbols=["BTC"],
            funding_symbols=[],
            interval_ms=MS_PER_MINUTE,
            max_candle_age_ms=MS_PER_MINUTE,
            max_funding_age_ms=86_400_000,
            require_all_candles=True,
        )
    assert not status.ok
    assert status.quality["error_count"] == 1

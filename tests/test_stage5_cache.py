from __future__ import annotations

from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.market_data import SyntheticCandleSource
from sn123_mantis_miner.data.funding_data import SyntheticFundingRateSource
from sn123_mantis_miner.data.schemas import MS_PER_MINUTE, MS_PER_HOUR


def test_cache_sets_busy_timeout(tmp_path) -> None:
    db = tmp_path / "cache.sqlite3"
    with CausalDataCache(db, timeout_seconds=30.0) as cache:
        row = cache.conn.execute("PRAGMA busy_timeout").fetchone()
        assert int(row[0]) == 30_000


def test_cache_roundtrip_and_latest_closed_candle(tmp_path) -> None:
    db = tmp_path / "cache.sqlite3"
    candles = SyntheticCandleSource(symbols=["BTC"], start_ms=0, periods=3, interval_ms=MS_PER_MINUTE).load_candles()
    with CausalDataCache(db) as cache:
        assert cache.upsert_candles(candles) == 3
        assert cache.row_counts()["candles"] == 3
        # At 119999 ms, only the first candle is causally available.
        latest = cache.latest_closed_candle("BTC", interval_ms=MS_PER_MINUTE, as_of_ms=119_999)
        assert latest is not None
        assert latest.close_time_ms == 60_000
        # At exactly 120000 ms, the second candle becomes available.
        latest = cache.latest_closed_candle("BTC", interval_ms=MS_PER_MINUTE, as_of_ms=120_000)
        assert latest is not None
        assert latest.close_time_ms == 120_000


def test_cache_roundtrip_funding(tmp_path) -> None:
    db = tmp_path / "cache.sqlite3"
    rates = SyntheticFundingRateSource(symbols=["ETH"], start_ms=0, periods=2, interval_ms=8 * MS_PER_HOUR).load_funding_rates()
    with CausalDataCache(db) as cache:
        assert cache.upsert_funding_rates(rates) == 2
        assert cache.latest_funding_rate("ETH", as_of_ms=1) is not None
        assert cache.latest_funding_rate("ETH", as_of_ms=8 * MS_PER_HOUR - 1).funding_time_ms == 0  # type: ignore[union-attr]
        assert cache.latest_funding_rate("ETH", as_of_ms=8 * MS_PER_HOUR).funding_time_ms == 8 * MS_PER_HOUR  # type: ignore[union-attr]

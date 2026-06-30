from __future__ import annotations

from sn123_mantis_miner.data.aligner import CausalDataAligner
from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.market_data import SyntheticCandleSource
from sn123_mantis_miner.data.funding_data import SyntheticFundingRateSource
from sn123_mantis_miner.data.schemas import MS_PER_MINUTE, MS_PER_HOUR


def test_snapshot_never_uses_future_candles_or_funding(tmp_path) -> None:
    db = tmp_path / "cache.sqlite3"
    candles = SyntheticCandleSource(symbols=["BTC", "ETH"], start_ms=0, periods=5, interval_ms=MS_PER_MINUTE).load_candles()
    rates = SyntheticFundingRateSource(symbols=["BTC", "ETH"], start_ms=0, periods=3, interval_ms=8 * MS_PER_HOUR).load_funding_rates()
    with CausalDataCache(db) as cache:
        cache.upsert_many(candles=candles, funding_rates=rates)
        aligner = CausalDataAligner(cache)
        snapshot = aligner.snapshot(
            as_of_ms=2 * MS_PER_MINUTE - 1,
            candle_symbols=["BTC", "ETH"],
            interval_ms=MS_PER_MINUTE,
            funding_symbols=["BTC", "ETH"],
        )
        assert not snapshot.has_future_leakage
        assert all(c.close_time_ms <= snapshot.as_of_ms for c in snapshot.candles.values())
        assert all(r.funding_time_ms <= snapshot.as_of_ms for r in snapshot.funding_rates.values())
        assert {c.close_time_ms for c in snapshot.candles.values()} == {MS_PER_MINUTE}


def test_trailing_return_uses_only_closed_past_candles(tmp_path) -> None:
    db = tmp_path / "cache.sqlite3"
    candles = SyntheticCandleSource(symbols=["BTC"], start_ms=0, periods=5, interval_ms=MS_PER_MINUTE).load_candles()
    with CausalDataCache(db) as cache:
        cache.upsert_candles(candles)
        aligner = CausalDataAligner(cache)
        feature = aligner.trailing_return("BTC", as_of_ms=3 * MS_PER_MINUTE - 1, interval_ms=MS_PER_MINUTE, periods=1)
        assert feature is not None
        assert feature.end_close_time_ms == 2 * MS_PER_MINUTE
        assert feature.end_close_time_ms <= 3 * MS_PER_MINUTE - 1

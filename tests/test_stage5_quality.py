from __future__ import annotations

from sn123_mantis_miner.data.aligner import CausalDataAligner
from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.market_data import SyntheticCandleSource
from sn123_mantis_miner.data.quality import assess_snapshot, detect_candle_gaps
from sn123_mantis_miner.data.schemas import MS_PER_MINUTE


def test_quality_reports_missing_and_stale_data(tmp_path) -> None:
    db = tmp_path / "cache.sqlite3"
    candles = SyntheticCandleSource(symbols=["BTC"], start_ms=0, periods=2, interval_ms=MS_PER_MINUTE).load_candles()
    with CausalDataCache(db) as cache:
        cache.upsert_candles(candles)
        snapshot = CausalDataAligner(cache).snapshot(
            as_of_ms=10 * MS_PER_MINUTE,
            candle_symbols=["BTC", "ETH"],
            interval_ms=MS_PER_MINUTE,
        )
        report = assess_snapshot(snapshot, max_candle_age_ms=2 * MS_PER_MINUTE, require_all_candles=True)
        assert not report.ok
        codes = [issue.code for issue in report.issues]
        assert "missing_candle" in codes
        assert "stale_candle" in codes


def test_detect_candle_gaps() -> None:
    candles = SyntheticCandleSource(symbols=["BTC"], start_ms=0, periods=4, interval_ms=MS_PER_MINUTE).load_candles()
    candles_without_one = [candles[0], candles[2], candles[3]]
    gaps = detect_candle_gaps(candles_without_one, expected_interval_ms=MS_PER_MINUTE)
    assert len(gaps) == 1
    assert gaps[0][2] == 2 * MS_PER_MINUTE

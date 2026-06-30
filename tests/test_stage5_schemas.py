from __future__ import annotations

import pytest

from sn123_mantis_miner.data.schemas import Candle, FundingRate, MS_PER_MINUTE


def test_candle_validates_ohlcv_and_availability() -> None:
    candle = Candle(
        symbol="btc",
        interval_ms=MS_PER_MINUTE,
        open_time_ms=1_000,
        close_time_ms=61_000,
        open=100.0,
        high=102.0,
        low=99.0,
        close=101.0,
        volume=10.0,
    )
    assert candle.symbol == "BTC"
    assert candle.available_at_ms == 61_000
    assert not candle.is_available_at(60_999)
    assert candle.is_available_at(61_000)


def test_candle_rejects_impossible_high_low() -> None:
    with pytest.raises(ValueError):
        Candle(
            symbol="ETH",
            interval_ms=MS_PER_MINUTE,
            open_time_ms=0,
            close_time_ms=MS_PER_MINUTE,
            open=100,
            high=99,
            low=90,
            close=101,
            volume=1,
        )


def test_funding_rate_schema() -> None:
    rate = FundingRate(symbol="eth", funding_time_ms=123_000, funding_rate=0.0001, mark_price=2500)
    assert rate.symbol == "ETH"
    assert rate.is_available_at(123_000)
    assert not rate.is_available_at(122_999)


def test_from_mapping_accepts_iso_timestamps() -> None:
    candle = Candle.from_mapping(
        {
            "symbol": "BTC",
            "timestamp": "2024-01-01T00:00:00Z",
            "interval_ms": "60000",
            "open": "100",
            "high": "101",
            "low": "99",
            "close": "100.5",
            "volume": "7",
        }
    )
    assert candle.open_time_ms == 1704067200000
    assert candle.close_time_ms == 1704067260000

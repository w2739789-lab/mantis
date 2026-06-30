from __future__ import annotations

from sn123_mantis_miner.data.funding_data import CsvFundingRateSource
from sn123_mantis_miner.data.market_data import CsvCandleSource


def test_csv_candle_source(tmp_path) -> None:
    path = tmp_path / "candles.csv"
    path.write_text(
        "symbol,timestamp_ms,interval_ms,open,high,low,close,volume\n"
        "BTC,0,60000,100,102,99,101,10\n"
        "ETH,0,60000,200,204,198,203,20\n",
        encoding="utf-8",
    )
    candles = CsvCandleSource(path).load_candles(symbols=["btc"])
    assert len(candles) == 1
    assert candles[0].symbol == "BTC"
    assert candles[0].close_time_ms == 60_000


def test_csv_funding_source(tmp_path) -> None:
    path = tmp_path / "funding.csv"
    path.write_text(
        "symbol,funding_time_ms,funding_rate,mark_price\n"
        "BTC,0,0.0001,100\n"
        "ETH,0,-0.0002,200\n",
        encoding="utf-8",
    )
    rates = CsvFundingRateSource(path).load_funding_rates(symbols=["ETH"])
    assert len(rates) == 1
    assert rates[0].symbol == "ETH"
    assert rates[0].funding_rate == -0.0002

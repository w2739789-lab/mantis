from __future__ import annotations

from sn123_mantis_miner.data.binance import parse_binance_funding_rates, parse_binance_klines
from sn123_mantis_miner.data.schemas import MS_PER_MINUTE
from sn123_mantis_miner.data.symbols import ExchangeSymbolMapper, parse_pair_overrides


def test_parse_binance_kline_rows_to_causal_candles() -> None:
    rows = [[0, "100", "110", "90", "105", "12.5", 59_999, "0", 1, "0", "0", "0"]]
    candles = parse_binance_klines(rows, cache_symbol="BTC", interval_ms=MS_PER_MINUTE, source="test")
    assert len(candles) == 1
    assert candles[0].symbol == "BTC"
    assert candles[0].close_time_ms == 59_999
    assert candles[0].is_available_at(59_999)
    assert not candles[0].is_available_at(59_998)


def test_parse_binance_funding_rows_to_rates() -> None:
    rows = [{"symbol": "BTCUSDT", "fundingRate": "0.0001", "fundingTime": 123, "markPrice": "100.5"}]
    rates = parse_binance_funding_rates(rows, cache_symbol="BTC")
    assert len(rates) == 1
    assert rates[0].symbol == "BTC"
    assert rates[0].funding_time_ms == 123
    assert rates[0].mark_price == 100.5


def test_symbol_mapper_overrides_and_unsupported_assets() -> None:
    mapper = ExchangeSymbolMapper(
        pair_overrides={"PEPE": "1000PEPEUSDT", "TAO": "TAOUSDT"},
        unsupported_assets=frozenset({"LEO"}),
    )
    assert mapper.remote_symbol("PEPE") == "1000PEPEUSDT"
    assert mapper.remote_symbol("TAO") == "TAOUSDT"
    assert mapper.remote_symbol("BTC") == "BTCUSDT"
    assert mapper.remote_symbol("LEO") is None


def test_parse_pair_overrides() -> None:
    assert parse_pair_overrides("PEPE=1000PEPEUSDT, SHIB=1000SHIBUSDT") == {
        "PEPE": "1000PEPEUSDT",
        "SHIB": "1000SHIBUSDT",
    }

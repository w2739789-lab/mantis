from __future__ import annotations

from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.feed_worker import DataFeedConfig, DataFeedWorker
from sn123_mantis_miner.data.symbols import ExchangeSymbolMapper


class FakeBinanceClient:
    def __init__(self) -> None:
        self.kline_calls: list[tuple[str, int | None, int | None]] = []
        self.funding_calls: list[tuple[str, int | None, int | None]] = []

    def futures_klines(self, symbol, *, interval="1m", start_time_ms=None, end_time_ms=None, limit=1500):
        self.kline_calls.append((symbol, start_time_ms, end_time_ms))
        return [
            [0, "100", "102", "99", "101", "10", 60_000, "0", 1, "0", "0", "0"],
            [60_001, "101", "103", "100", "102", "11", 120_000, "0", 1, "0", "0", "0"],
            # This row is intentionally after safe_end and must be skipped.
            [120_001, "102", "104", "101", "103", "12", 180_000, "0", 1, "0", "0", "0"],
        ]

    def spot_klines(self, *args, **kwargs):  # pragma: no cover - not used here
        return self.futures_klines(*args, **kwargs)

    def funding_rates(self, symbol, *, start_time_ms=None, end_time_ms=None, limit=1000):
        self.funding_calls.append((symbol, start_time_ms, end_time_ms))
        return [
            {"symbol": symbol, "fundingRate": "0.0001", "fundingTime": 0, "markPrice": "100"},
            {"symbol": symbol, "fundingRate": "0.0002", "fundingTime": 100_000, "markPrice": "101"},
        ]


def test_feed_worker_upserts_only_causally_available_rows(tmp_path) -> None:
    db = tmp_path / "stage7.sqlite3"
    client = FakeBinanceClient()
    config = DataFeedConfig(
        candle_assets=("BTC",),
        funding_assets=("BTC",),
        lookback_minutes=10,
        funding_lookback_hours=1,
        max_pages=1,
        candle_safety_lag_ms=0,
        funding_safety_lag_ms=0,
    )
    with CausalDataCache(db) as cache:
        worker = DataFeedWorker(
            cache=cache,
            client=client,  # type: ignore[arg-type]
            mapper=ExchangeSymbolMapper(),
            config=config,
            clock_ms=lambda: 120_000,
        )
        report = worker.update_once()
        assert report.ok
        assert report.candles_inserted == 2
        assert report.funding_inserted == 2
        assert report.candle_results[0].skipped_future_or_partial == 1
        assert cache.row_counts() == {"candles": 2, "funding_rates": 2}
        assert cache.latest_closed_candle("BTC", interval_ms=60_000, as_of_ms=120_000).close_time_ms == 120_000  # type: ignore[union-attr]
        assert cache.latest_closed_candle("BTC", interval_ms=60_000, as_of_ms=119_999).close_time_ms == 60_000  # type: ignore[union-attr]


def test_feed_worker_unsupported_asset_is_warning_not_hard_error(tmp_path) -> None:
    db = tmp_path / "stage7.sqlite3"
    config = DataFeedConfig(candle_assets=("LEO",), funding_assets=(), max_pages=1)
    with CausalDataCache(db) as cache:
        worker = DataFeedWorker(
            cache=cache,
            client=FakeBinanceClient(),  # type: ignore[arg-type]
            mapper=ExchangeSymbolMapper(unsupported_assets=frozenset({"LEO"})),
            config=config,
            clock_ms=lambda: 120_000,
        )
        report = worker.update_once(fetch_funding=False)
        assert report.ok
        assert report.candles_inserted == 0
        assert report.candle_results[0].error == "asset marked unsupported"


class ErrorBinanceClient(FakeBinanceClient):
    def futures_klines(self, symbol, *, interval="1m", start_time_ms=None, end_time_ms=None, limit=1500):
        return {"code": -1121, "msg": "Invalid symbol."}


def test_feed_worker_critical_symbol_failure_is_hard_error(tmp_path) -> None:
    db = tmp_path / "stage7.sqlite3"
    config = DataFeedConfig(candle_assets=("BTC", "LEO"), funding_assets=(), max_pages=1)
    with CausalDataCache(db) as cache:
        worker = DataFeedWorker(
            cache=cache,
            client=ErrorBinanceClient(),  # type: ignore[arg-type]
            mapper=ExchangeSymbolMapper(unsupported_assets=frozenset({"LEO"})),
            config=config,
            clock_ms=lambda: 120_000,
        )
        report = worker.update_once(fetch_funding=False)
        assert not report.ok
        assert any("candle BTC" in error for error in report.errors)
        assert any("candle LEO" in warning for warning in report.warnings)


def test_feed_worker_records_exchange_errors_per_symbol(tmp_path) -> None:
    db = tmp_path / "stage7.sqlite3"
    config = DataFeedConfig(candle_assets=("BAD",), funding_assets=(), max_pages=1)
    with CausalDataCache(db) as cache:
        worker = DataFeedWorker(
            cache=cache,
            client=ErrorBinanceClient(),  # type: ignore[arg-type]
            mapper=ExchangeSymbolMapper(),
            config=config,
            clock_ms=lambda: 120_000,
        )
        report = worker.update_once(fetch_funding=False)
        assert not report.ok
        assert "exchange error" in report.candle_results[0].error
        assert any("failed exchange ingest" in error for error in report.errors)

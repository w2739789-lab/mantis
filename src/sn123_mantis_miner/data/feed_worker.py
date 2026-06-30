from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

from sn123_mantis_miner.data.binance import BinancePublicClient, interval_to_ms, parse_binance_funding_rates, parse_binance_klines
from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.http import HttpJsonError
from sn123_mantis_miner.data.schemas import MS_PER_HOUR, MS_PER_MINUTE
from sn123_mantis_miner.data.symbols import ExchangeSymbolMapper, mantis_crypto_assets, mantis_funding_assets, select_assets

CRITICAL_CANDLE_ASSETS = frozenset({"BTC", "ETH"})
CRITICAL_FUNDING_ASSETS = frozenset({"BTC", "ETH"})
_UNSUPPORTED_ASSET_ERROR = "asset marked unsupported"


@dataclass(frozen=True)
class DataFeedConfig:
    candle_assets: tuple[str, ...] = field(default_factory=lambda: tuple(mantis_crypto_assets()))
    funding_assets: tuple[str, ...] = field(default_factory=lambda: tuple(mantis_funding_assets()))
    candle_source: str = "futures"  # futures or spot
    candle_interval: str = "1m"
    lookback_minutes: int = 720
    funding_lookback_hours: int = 72
    max_pages: int = 3
    candle_limit: int = 1000
    funding_limit: int = 1000
    candle_safety_lag_ms: int = 5_000
    funding_safety_lag_ms: int = 60_000

    @property
    def interval_ms(self) -> int:
        return interval_to_ms(self.candle_interval)

    @classmethod
    def from_settings(cls, settings: object) -> "DataFeedConfig":
        candle_default = mantis_crypto_assets()
        funding_default = mantis_funding_assets()
        return cls(
            candle_assets=tuple(select_assets(getattr(settings, "data_feed_assets", "auto"), default=candle_default)),
            funding_assets=tuple(select_assets(getattr(settings, "data_feed_funding_assets", "auto"), default=funding_default)),
            candle_source=str(getattr(settings, "data_feed_candle_source", "futures")).lower(),
            candle_interval=str(getattr(settings, "data_feed_candle_interval", "1m")),
            lookback_minutes=int(getattr(settings, "data_feed_lookback_minutes", 720)),
            funding_lookback_hours=int(getattr(settings, "data_feed_funding_lookback_hours", 72)),
            max_pages=int(getattr(settings, "data_feed_max_pages", 3)),
            candle_limit=int(getattr(settings, "data_feed_candle_limit", 1000)),
            funding_limit=int(getattr(settings, "data_feed_funding_limit", 1000)),
            candle_safety_lag_ms=int(getattr(settings, "data_feed_candle_safety_lag_ms", 5_000)),
            funding_safety_lag_ms=int(getattr(settings, "data_feed_funding_safety_lag_ms", 60_000)),
        )


@dataclass
class SymbolIngestResult:
    asset: str
    remote_symbol: str | None
    ok: bool
    inserted: int = 0
    fetched: int = 0
    skipped_future_or_partial: int = 0
    pages: int = 0
    error: str | None = None


@dataclass
class DataFeedReport:
    ok: bool
    as_of_ms: int
    candles_inserted: int = 0
    funding_inserted: int = 0
    candle_results: list[SymbolIngestResult] = field(default_factory=list)
    funding_results: list[SymbolIngestResult] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class DataFeedWorker:
    """Pull public market/funding data and upsert it into the causal cache."""

    def __init__(
        self,
        *,
        cache: CausalDataCache,
        client: BinancePublicClient,
        mapper: ExchangeSymbolMapper | None = None,
        config: DataFeedConfig | None = None,
        clock_ms: Callable[[], int] | None = None,
    ) -> None:
        self.cache = cache
        self.client = client
        self.mapper = mapper or ExchangeSymbolMapper.from_env()
        self.config = config or DataFeedConfig()
        self.clock_ms = clock_ms or (lambda: int(time.time() * 1000))

    def update_once(self, *, fetch_candles: bool = True, fetch_funding: bool = True) -> DataFeedReport:
        now_ms = int(self.clock_ms())
        report = DataFeedReport(ok=True, as_of_ms=now_ms)
        if fetch_candles:
            for asset in self.config.candle_assets:
                result = self._update_candles_for_asset(asset, now_ms=now_ms)
                report.candle_results.append(result)
                report.candles_inserted += result.inserted
                if result.error:
                    self._record_symbol_error(report, domain="candle", asset=asset, error=result.error)
        if fetch_funding:
            for asset in self.config.funding_assets:
                result = self._update_funding_for_asset(asset, now_ms=now_ms)
                report.funding_results.append(result)
                report.funding_inserted += result.inserted
                if result.error:
                    self._record_symbol_error(report, domain="funding", asset=asset, error=result.error)
        self._finalize_report(report, fetch_candles=fetch_candles, fetch_funding=fetch_funding)
        return report

    @staticmethod
    def _record_symbol_error(report: DataFeedReport, *, domain: str, asset: str, error: str) -> None:
        message = f"{domain} {asset}: {error}"
        critical = CRITICAL_CANDLE_ASSETS if domain == "candle" else CRITICAL_FUNDING_ASSETS
        if asset in critical:
            report.errors.append(message)
        else:
            report.warnings.append(message)

    @staticmethod
    def _finalize_report(report: DataFeedReport, *, fetch_candles: bool, fetch_funding: bool) -> None:
        if fetch_candles and report.candle_results and report.candles_inserted == 0:
            exchange_failures = [
                result
                for result in report.candle_results
                if result.error and result.error != _UNSUPPORTED_ASSET_ERROR
            ]
            if exchange_failures:
                report.errors.append("no candle rows inserted; all configured assets failed exchange ingest")
        if fetch_funding and report.funding_results and report.funding_inserted == 0:
            exchange_failures = [
                result
                for result in report.funding_results
                if result.error and result.error != _UNSUPPORTED_ASSET_ERROR
            ]
            if exchange_failures:
                report.errors.append("no funding rows inserted; all configured assets failed exchange ingest")
        report.ok = not report.errors

    def _update_candles_for_asset(self, asset: str, *, now_ms: int) -> SymbolIngestResult:
        remote = self.mapper.remote_symbol(asset)
        if remote is None:
            return SymbolIngestResult(asset=asset, remote_symbol=None, ok=False, error="asset marked unsupported")
        safe_end_ms = now_ms - self.config.candle_safety_lag_ms
        interval_ms = self.config.interval_ms
        latest = self.cache.latest_closed_candle(asset, interval_ms=interval_ms, as_of_ms=safe_end_ms)
        if latest is None:
            start_ms = safe_end_ms - max(1, self.config.lookback_minutes) * MS_PER_MINUTE
        else:
            # Re-fetch a small overlap so late exchange corrections update the row.
            start_ms = max(0, latest.open_time_ms - interval_ms)
        pages = 0
        fetched = 0
        skipped = 0
        inserted = 0
        cursor = max(0, int(start_ms))
        try:
            while cursor <= safe_end_ms and pages < max(1, self.config.max_pages):
                if self.config.candle_source == "spot":
                    raw = self.client.spot_klines(
                        remote,
                        interval=self.config.candle_interval,
                        start_time_ms=cursor,
                        end_time_ms=safe_end_ms,
                        limit=min(1000, max(1, self.config.candle_limit)),
                    )
                    source = "binance_spot"
                else:
                    raw = self.client.futures_klines(
                        remote,
                        interval=self.config.candle_interval,
                        start_time_ms=cursor,
                        end_time_ms=safe_end_ms,
                        limit=min(1500, max(1, self.config.candle_limit)),
                    )
                    source = "binance_futures"
                if isinstance(raw, dict) and "code" in raw:
                    raise HttpJsonError(f"exchange error for {remote}: {raw}")
                if not isinstance(raw, list):
                    raise HttpJsonError(f"unexpected kline response type for {remote}: {type(raw).__name__}")
                if not raw:
                    break
                candles = parse_binance_klines(raw, cache_symbol=asset, interval_ms=interval_ms, source=source)
                fetched += len(candles)
                closed = [c for c in candles if c.close_time_ms <= safe_end_ms]
                skipped += len(candles) - len(closed)
                if not closed:
                    break
                inserted += self.cache.upsert_candles(closed)
                max_close = max(c.close_time_ms for c in closed)
                next_cursor = max_close + 1
                pages += 1
                if next_cursor <= cursor:
                    break
                cursor = next_cursor
                if len(raw) < min(1000 if self.config.candle_source == "spot" else 1500, max(1, self.config.candle_limit)):
                    break
            return SymbolIngestResult(asset=asset, remote_symbol=remote, ok=True, inserted=inserted, fetched=fetched, skipped_future_or_partial=skipped, pages=pages)
        except (HttpJsonError, ValueError, KeyError, TypeError) as exc:
            return SymbolIngestResult(asset=asset, remote_symbol=remote, ok=False, inserted=inserted, fetched=fetched, skipped_future_or_partial=skipped, pages=pages, error=str(exc))

    def _update_funding_for_asset(self, asset: str, *, now_ms: int) -> SymbolIngestResult:
        remote = self.mapper.remote_symbol(asset)
        if remote is None:
            return SymbolIngestResult(asset=asset, remote_symbol=None, ok=False, error="asset marked unsupported")
        safe_end_ms = now_ms - self.config.funding_safety_lag_ms
        latest = self.cache.latest_funding_rate(asset, as_of_ms=safe_end_ms)
        if latest is None:
            start_ms = safe_end_ms - max(1, self.config.funding_lookback_hours) * MS_PER_HOUR
        else:
            start_ms = max(0, latest.funding_time_ms + 1)
        pages = 0
        fetched = 0
        skipped = 0
        inserted = 0
        cursor = max(0, int(start_ms))
        try:
            while cursor <= safe_end_ms and pages < max(1, self.config.max_pages):
                raw = self.client.funding_rates(
                    remote,
                    start_time_ms=cursor,
                    end_time_ms=safe_end_ms,
                    limit=min(1000, max(1, self.config.funding_limit)),
                )
                if isinstance(raw, dict) and "code" in raw:
                    raise HttpJsonError(f"exchange error for {remote}: {raw}")
                if not isinstance(raw, list):
                    raise HttpJsonError(f"unexpected funding response type for {remote}: {type(raw).__name__}")
                if not raw:
                    break
                rates = parse_binance_funding_rates(raw, cache_symbol=asset, source="binance_futures")
                fetched += len(rates)
                available = [r for r in rates if r.funding_time_ms <= safe_end_ms]
                skipped += len(rates) - len(available)
                if not available:
                    break
                inserted += self.cache.upsert_funding_rates(available)
                max_time = max(r.funding_time_ms for r in available)
                next_cursor = max_time + 1
                pages += 1
                if next_cursor <= cursor:
                    break
                cursor = next_cursor
                if len(raw) < min(1000, max(1, self.config.funding_limit)):
                    break
            return SymbolIngestResult(asset=asset, remote_symbol=remote, ok=True, inserted=inserted, fetched=fetched, skipped_future_or_partial=skipped, pages=pages)
        except (HttpJsonError, ValueError, KeyError, TypeError) as exc:
            return SymbolIngestResult(asset=asset, remote_symbol=remote, ok=False, inserted=inserted, fetched=fetched, skipped_future_or_partial=skipped, pages=pages, error=str(exc))


def make_data_feed_worker_from_settings(settings: object) -> DataFeedWorker:
    return DataFeedWorker(
        cache=CausalDataCache(getattr(settings, "data_cache_path")),
        client=BinancePublicClient.from_settings(settings),
        mapper=ExchangeSymbolMapper.from_env(),
        config=DataFeedConfig.from_settings(settings),
    )

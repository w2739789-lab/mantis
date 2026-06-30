from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

from sn123_mantis_miner.data.http import HttpJsonClient
from sn123_mantis_miner.data.schemas import Candle, FundingRate, MS_PER_MINUTE

BINANCE_FUTURES_BASE_URL = "https://fapi.binance.com"
BINANCE_SPOT_BASE_URL = "https://api.binance.com"

INTERVAL_TO_MS: dict[str, int] = {
    "1m": MS_PER_MINUTE,
    "3m": 3 * MS_PER_MINUTE,
    "5m": 5 * MS_PER_MINUTE,
    "15m": 15 * MS_PER_MINUTE,
    "30m": 30 * MS_PER_MINUTE,
    "1h": 60 * MS_PER_MINUTE,
    "2h": 120 * MS_PER_MINUTE,
    "4h": 240 * MS_PER_MINUTE,
    "6h": 360 * MS_PER_MINUTE,
    "8h": 480 * MS_PER_MINUTE,
    "12h": 720 * MS_PER_MINUTE,
    "1d": 1440 * MS_PER_MINUTE,
}


def interval_to_ms(interval: str) -> int:
    try:
        return INTERVAL_TO_MS[interval]
    except KeyError as exc:
        raise ValueError(f"Unsupported Binance interval {interval!r}") from exc


@dataclass(frozen=True)
class BinancePublicClient:
    futures_http: HttpJsonClient = HttpJsonClient(BINANCE_FUTURES_BASE_URL)
    spot_http: HttpJsonClient = HttpJsonClient(BINANCE_SPOT_BASE_URL)

    @classmethod
    def from_settings(cls, settings: object) -> "BinancePublicClient":
        futures = HttpJsonClient(
            str(getattr(settings, "binance_futures_base_url", BINANCE_FUTURES_BASE_URL)),
            timeout_seconds=float(getattr(settings, "data_feed_timeout_seconds", 10.0)),
            attempts=int(getattr(settings, "data_feed_http_attempts", 3)),
            backoff_seconds=float(getattr(settings, "data_feed_http_backoff_seconds", 1.0)),
        )
        spot = HttpJsonClient(
            str(getattr(settings, "binance_spot_base_url", BINANCE_SPOT_BASE_URL)),
            timeout_seconds=float(getattr(settings, "data_feed_timeout_seconds", 10.0)),
            attempts=int(getattr(settings, "data_feed_http_attempts", 3)),
            backoff_seconds=float(getattr(settings, "data_feed_http_backoff_seconds", 1.0)),
        )
        return cls(futures_http=futures, spot_http=spot)

    def futures_klines(
        self,
        symbol: str,
        *,
        interval: str = "1m",
        start_time_ms: int | None = None,
        end_time_ms: int | None = None,
        limit: int = 1500,
    ) -> Any:
        return self.futures_http.get_json(
            "/fapi/v1/klines",
            {
                "symbol": symbol,
                "interval": interval,
                "startTime": start_time_ms,
                "endTime": end_time_ms,
                "limit": int(limit),
            },
        )

    def spot_klines(
        self,
        symbol: str,
        *,
        interval: str = "1m",
        start_time_ms: int | None = None,
        end_time_ms: int | None = None,
        limit: int = 1000,
    ) -> Any:
        return self.spot_http.get_json(
            "/api/v3/klines",
            {
                "symbol": symbol,
                "interval": interval,
                "startTime": start_time_ms,
                "endTime": end_time_ms,
                "limit": int(limit),
            },
        )

    def funding_rates(
        self,
        symbol: str,
        *,
        start_time_ms: int | None = None,
        end_time_ms: int | None = None,
        limit: int = 1000,
    ) -> Any:
        return self.futures_http.get_json(
            "/fapi/v1/fundingRate",
            {
                "symbol": symbol,
                "startTime": start_time_ms,
                "endTime": end_time_ms,
                "limit": int(limit),
            },
        )


def parse_binance_klines(
    rows: Sequence[Sequence[Any]],
    *,
    cache_symbol: str,
    interval_ms: int,
    source: str,
) -> list[Candle]:
    candles: list[Candle] = []
    for row in rows:
        if len(row) < 7:
            raise ValueError(f"Binance kline row has {len(row)} fields; expected >= 7")
        candles.append(
            Candle(
                symbol=cache_symbol,
                interval_ms=interval_ms,
                open_time_ms=int(row[0]),
                close_time_ms=int(row[6]),
                open=float(row[1]),
                high=float(row[2]),
                low=float(row[3]),
                close=float(row[4]),
                volume=float(row[5]),
                source=source,
            )
        )
    return candles


def parse_binance_funding_rates(
    rows: Sequence[dict[str, Any]],
    *,
    cache_symbol: str,
    source: str = "binance_futures",
) -> list[FundingRate]:
    rates: list[FundingRate] = []
    for row in rows:
        rates.append(
            FundingRate(
                symbol=cache_symbol,
                funding_time_ms=int(row["fundingTime"]),
                funding_rate=float(row["fundingRate"]),
                mark_price=None if row.get("markPrice") in (None, "") else float(row.get("markPrice")),
                source=source,
            )
        )
    return rates

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Mapping, Optional

MS_PER_SECOND = 1_000
MS_PER_MINUTE = 60_000
MS_PER_HOUR = 3_600_000
MS_PER_DAY = 86_400_000


def normalize_symbol(symbol: str) -> str:
    value = str(symbol or "").strip().upper()
    if not value:
        raise ValueError("symbol must be non-empty")
    return value


def require_finite(value: Any, name: str) -> float:
    try:
        out = float(value)
    except Exception as exc:  # pragma: no cover - defensive branch
        raise ValueError(f"{name} must be numeric") from exc
    if not math.isfinite(out):
        raise ValueError(f"{name} must be finite")
    return out


def require_int_ms(value: Any, name: str) -> int:
    if isinstance(value, datetime):
        return int(value.timestamp() * 1000)
    try:
        out = int(float(value))
    except Exception as exc:  # pragma: no cover - defensive branch
        raise ValueError(f"{name} must be an integer millisecond timestamp") from exc
    if out < 0:
        raise ValueError(f"{name} must be non-negative")
    return out


def iso_to_ms(value: str) -> int:
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp() * 1000)


def parse_timestamp_ms(value: Any, name: str = "timestamp_ms") -> int:
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            raise ValueError(f"{name} must be non-empty")
        # Numeric strings are common in CSV dumps.
        if raw.replace(".", "", 1).isdigit():
            return require_int_ms(raw, name)
        return iso_to_ms(raw)
    return require_int_ms(value, name)


@dataclass(frozen=True)
class Candle:
    """A fully closed OHLCV candle.

    The important causal rule is: a candle is usable only at or after
    ``close_time_ms``.  Stage 5/6 code never treats the open time as sufficient
    evidence for a feature snapshot.
    """

    symbol: str
    interval_ms: int
    open_time_ms: int
    close_time_ms: int
    open: float
    high: float
    low: float
    close: float
    volume: float
    source: str = "unknown"

    def __post_init__(self) -> None:
        object.__setattr__(self, "symbol", normalize_symbol(self.symbol))
        interval_ms = require_int_ms(self.interval_ms, "interval_ms")
        open_time_ms = require_int_ms(self.open_time_ms, "open_time_ms")
        close_time_ms = require_int_ms(self.close_time_ms, "close_time_ms")
        if interval_ms <= 0:
            raise ValueError("interval_ms must be positive")
        if close_time_ms <= open_time_ms:
            raise ValueError("close_time_ms must be greater than open_time_ms")
        object.__setattr__(self, "interval_ms", interval_ms)
        object.__setattr__(self, "open_time_ms", open_time_ms)
        object.__setattr__(self, "close_time_ms", close_time_ms)
        for field_name in ("open", "high", "low", "close", "volume"):
            object.__setattr__(self, field_name, require_finite(getattr(self, field_name), field_name))
        if self.open <= 0 or self.high <= 0 or self.low <= 0 or self.close <= 0:
            raise ValueError("OHLC prices must be positive")
        if self.volume < 0:
            raise ValueError("volume must be non-negative")
        if self.high < max(self.open, self.close):
            raise ValueError("high must be >= open and close")
        if self.low > min(self.open, self.close):
            raise ValueError("low must be <= open and close")

    @property
    def available_at_ms(self) -> int:
        return self.close_time_ms

    def is_available_at(self, as_of_ms: int) -> bool:
        return self.available_at_ms <= as_of_ms

    def to_row(self) -> tuple[Any, ...]:
        return (
            self.symbol,
            self.interval_ms,
            self.open_time_ms,
            self.close_time_ms,
            self.open,
            self.high,
            self.low,
            self.close,
            self.volume,
            self.source,
        )

    @classmethod
    def from_mapping(cls, row: Mapping[str, Any], *, default_interval_ms: int = MS_PER_MINUTE) -> "Candle":
        interval_ms = int(row.get("interval_ms") or row.get("interval") or default_interval_ms)
        if "open_time_ms" in row:
            open_time_ms = parse_timestamp_ms(row["open_time_ms"], "open_time_ms")
        elif "open_time" in row:
            open_time_ms = parse_timestamp_ms(row["open_time"], "open_time")
        elif "timestamp_ms" in row:
            open_time_ms = parse_timestamp_ms(row["timestamp_ms"], "timestamp_ms")
        elif "timestamp" in row:
            open_time_ms = parse_timestamp_ms(row["timestamp"], "timestamp")
        else:
            raise ValueError("candle row is missing open_time_ms/open_time/timestamp")

        if "close_time_ms" in row and str(row["close_time_ms"]).strip() != "":
            close_time_ms = parse_timestamp_ms(row["close_time_ms"], "close_time_ms")
        elif "close_time" in row and str(row["close_time"]).strip() != "":
            close_time_ms = parse_timestamp_ms(row["close_time"], "close_time")
        else:
            close_time_ms = open_time_ms + interval_ms

        return cls(
            symbol=str(row["symbol"]),
            interval_ms=interval_ms,
            open_time_ms=open_time_ms,
            close_time_ms=close_time_ms,
            open=require_finite(row["open"], "open"),
            high=require_finite(row["high"], "high"),
            low=require_finite(row["low"], "low"),
            close=require_finite(row["close"], "close"),
            volume=require_finite(row.get("volume", 0.0), "volume"),
            source=str(row.get("source") or "csv"),
        )


@dataclass(frozen=True)
class FundingRate:
    """A funding-rate observation available at ``funding_time_ms``."""

    symbol: str
    funding_time_ms: int
    funding_rate: float
    mark_price: Optional[float] = None
    source: str = "unknown"

    def __post_init__(self) -> None:
        object.__setattr__(self, "symbol", normalize_symbol(self.symbol))
        object.__setattr__(self, "funding_time_ms", require_int_ms(self.funding_time_ms, "funding_time_ms"))
        object.__setattr__(self, "funding_rate", require_finite(self.funding_rate, "funding_rate"))
        if self.mark_price is not None:
            mark_price = require_finite(self.mark_price, "mark_price")
            if mark_price <= 0:
                raise ValueError("mark_price must be positive when present")
            object.__setattr__(self, "mark_price", mark_price)

    @property
    def available_at_ms(self) -> int:
        return self.funding_time_ms

    def is_available_at(self, as_of_ms: int) -> bool:
        return self.available_at_ms <= as_of_ms

    def to_row(self) -> tuple[Any, ...]:
        return (
            self.symbol,
            self.funding_time_ms,
            self.funding_rate,
            self.mark_price,
            self.source,
        )

    @classmethod
    def from_mapping(cls, row: Mapping[str, Any]) -> "FundingRate":
        if "funding_time_ms" in row:
            funding_time_ms = parse_timestamp_ms(row["funding_time_ms"], "funding_time_ms")
        elif "funding_time" in row:
            funding_time_ms = parse_timestamp_ms(row["funding_time"], "funding_time")
        elif "timestamp_ms" in row:
            funding_time_ms = parse_timestamp_ms(row["timestamp_ms"], "timestamp_ms")
        elif "timestamp" in row:
            funding_time_ms = parse_timestamp_ms(row["timestamp"], "timestamp")
        else:
            raise ValueError("funding row is missing funding_time_ms/funding_time/timestamp")
        raw_mark = row.get("mark_price")
        mark_price = None if raw_mark in (None, "") else require_finite(raw_mark, "mark_price")
        return cls(
            symbol=str(row["symbol"]),
            funding_time_ms=funding_time_ms,
            funding_rate=require_finite(row["funding_rate"], "funding_rate"),
            mark_price=mark_price,
            source=str(row.get("source") or "csv"),
        )

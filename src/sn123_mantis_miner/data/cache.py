from __future__ import annotations

import sqlite3
import time
from pathlib import Path
from typing import Iterable, Optional, Sequence

from sn123_mantis_miner.data.schemas import Candle, FundingRate, normalize_symbol


class CausalDataCache:
    """SQLite cache for causally available market and funding observations.

    Query methods use ``close_time_ms <= as_of_ms`` for candles and
    ``funding_time_ms <= as_of_ms`` for funding observations.  This is the core
    Stage 5/6 no-future-leakage guarantee.
    """

    def __init__(
        self,
        path: str | Path = "artifacts/mantis_data.sqlite3",
        *,
        timeout_seconds: float = 30.0,
    ) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._timeout_seconds = timeout_seconds
        self.conn = sqlite3.connect(str(self.path), timeout=timeout_seconds)
        self.conn.row_factory = sqlite3.Row
        self.ensure_schema()

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "CausalDataCache":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:  # type: ignore[no-untyped-def]
        self.close()

    def ensure_schema(self) -> None:
        busy_timeout_ms = int(self._timeout_seconds * 1000)
        self.conn.execute(f"PRAGMA busy_timeout = {busy_timeout_ms}")
        self.conn.executescript(
            """
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS candles (
                symbol TEXT NOT NULL,
                interval_ms INTEGER NOT NULL,
                open_time_ms INTEGER NOT NULL,
                close_time_ms INTEGER NOT NULL,
                open REAL NOT NULL,
                high REAL NOT NULL,
                low REAL NOT NULL,
                close REAL NOT NULL,
                volume REAL NOT NULL,
                source TEXT NOT NULL,
                inserted_at_ms INTEGER NOT NULL,
                PRIMARY KEY (symbol, interval_ms, open_time_ms)
            );
            CREATE INDEX IF NOT EXISTS idx_candles_symbol_close
                ON candles(symbol, interval_ms, close_time_ms);

            CREATE TABLE IF NOT EXISTS funding_rates (
                symbol TEXT NOT NULL,
                funding_time_ms INTEGER NOT NULL,
                funding_rate REAL NOT NULL,
                mark_price REAL,
                source TEXT NOT NULL,
                inserted_at_ms INTEGER NOT NULL,
                PRIMARY KEY (symbol, funding_time_ms)
            );
            CREATE INDEX IF NOT EXISTS idx_funding_symbol_time
                ON funding_rates(symbol, funding_time_ms);
            """
        )
        self._commit()

    def _commit(self) -> None:
        for attempt in range(3):
            try:
                self.conn.commit()
                return
            except sqlite3.OperationalError as exc:
                if "locked" in str(exc).lower() and attempt < 2:
                    time.sleep(0.1 * (attempt + 1))
                    continue
                raise

    def upsert_candles(self, candles: Iterable[Candle]) -> int:
        rows = []
        now_ms = int(time.time() * 1000)
        for candle in candles:
            rows.append((*candle.to_row(), now_ms))
        if not rows:
            return 0
        self.conn.executemany(
            """
            INSERT INTO candles (
                symbol, interval_ms, open_time_ms, close_time_ms,
                open, high, low, close, volume, source, inserted_at_ms
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(symbol, interval_ms, open_time_ms) DO UPDATE SET
                close_time_ms=excluded.close_time_ms,
                open=excluded.open,
                high=excluded.high,
                low=excluded.low,
                close=excluded.close,
                volume=excluded.volume,
                source=excluded.source,
                inserted_at_ms=excluded.inserted_at_ms
            """,
            rows,
        )
        self._commit()
        return len(rows)

    def upsert_funding_rates(self, rates: Iterable[FundingRate]) -> int:
        rows = []
        now_ms = int(time.time() * 1000)
        for rate in rates:
            rows.append((*rate.to_row(), now_ms))
        if not rows:
            return 0
        self.conn.executemany(
            """
            INSERT INTO funding_rates (
                symbol, funding_time_ms, funding_rate, mark_price, source, inserted_at_ms
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(symbol, funding_time_ms) DO UPDATE SET
                funding_rate=excluded.funding_rate,
                mark_price=excluded.mark_price,
                source=excluded.source,
                inserted_at_ms=excluded.inserted_at_ms
            """,
            rows,
        )
        self._commit()
        return len(rows)

    @staticmethod
    def _row_to_candle(row: sqlite3.Row) -> Candle:
        return Candle(
            symbol=row["symbol"],
            interval_ms=row["interval_ms"],
            open_time_ms=row["open_time_ms"],
            close_time_ms=row["close_time_ms"],
            open=row["open"],
            high=row["high"],
            low=row["low"],
            close=row["close"],
            volume=row["volume"],
            source=row["source"],
        )

    @staticmethod
    def _row_to_funding_rate(row: sqlite3.Row) -> FundingRate:
        return FundingRate(
            symbol=row["symbol"],
            funding_time_ms=row["funding_time_ms"],
            funding_rate=row["funding_rate"],
            mark_price=row["mark_price"],
            source=row["source"],
        )

    def candles_until(
        self,
        symbol: str,
        *,
        interval_ms: int,
        as_of_ms: int,
        limit: Optional[int] = None,
    ) -> list[Candle]:
        symbol = normalize_symbol(symbol)
        limit_clause = "" if limit is None else " LIMIT ?"
        params: list[object] = [symbol, int(interval_ms), int(as_of_ms)]
        if limit is not None:
            params.append(int(limit))
        rows = self.conn.execute(
            """
            SELECT * FROM candles
            WHERE symbol = ? AND interval_ms = ? AND close_time_ms <= ?
            ORDER BY close_time_ms DESC
            """
            + limit_clause,
            params,
        ).fetchall()
        return [self._row_to_candle(row) for row in reversed(rows)]

    def candles_between(
        self,
        symbol: str,
        *,
        interval_ms: int,
        start_ms: int,
        end_ms: int,
    ) -> list[Candle]:
        symbol = normalize_symbol(symbol)
        rows = self.conn.execute(
            """
            SELECT * FROM candles
            WHERE symbol = ? AND interval_ms = ?
              AND close_time_ms >= ? AND close_time_ms <= ?
            ORDER BY close_time_ms ASC
            """,
            [symbol, int(interval_ms), int(start_ms), int(end_ms)],
        ).fetchall()
        return [self._row_to_candle(row) for row in rows]

    def latest_closed_candle(self, symbol: str, *, interval_ms: int, as_of_ms: int) -> Optional[Candle]:
        candles = self.candles_until(symbol, interval_ms=interval_ms, as_of_ms=as_of_ms, limit=1)
        return candles[-1] if candles else None

    def funding_until(self, symbol: str, *, as_of_ms: int, limit: Optional[int] = None) -> list[FundingRate]:
        symbol = normalize_symbol(symbol)
        limit_clause = "" if limit is None else " LIMIT ?"
        params: list[object] = [symbol, int(as_of_ms)]
        if limit is not None:
            params.append(int(limit))
        rows = self.conn.execute(
            """
            SELECT * FROM funding_rates
            WHERE symbol = ? AND funding_time_ms <= ?
            ORDER BY funding_time_ms DESC
            """
            + limit_clause,
            params,
        ).fetchall()
        return [self._row_to_funding_rate(row) for row in reversed(rows)]

    def latest_funding_rate(self, symbol: str, *, as_of_ms: int) -> Optional[FundingRate]:
        rates = self.funding_until(symbol, as_of_ms=as_of_ms, limit=1)
        return rates[-1] if rates else None

    def candle_symbols(self) -> list[str]:
        rows = self.conn.execute("SELECT DISTINCT symbol FROM candles ORDER BY symbol ASC").fetchall()
        return [str(row[0]) for row in rows]

    def funding_symbols(self) -> list[str]:
        rows = self.conn.execute("SELECT DISTINCT symbol FROM funding_rates ORDER BY symbol ASC").fetchall()
        return [str(row[0]) for row in rows]

    def row_counts(self) -> dict[str, int]:
        candle_count = int(self.conn.execute("SELECT COUNT(*) FROM candles").fetchone()[0])
        funding_count = int(self.conn.execute("SELECT COUNT(*) FROM funding_rates").fetchone()[0])
        return {"candles": candle_count, "funding_rates": funding_count}

    def upsert_many(self, *, candles: Sequence[Candle] = (), funding_rates: Sequence[FundingRate] = ()) -> dict[str, int]:
        return {
            "candles": self.upsert_candles(candles),
            "funding_rates": self.upsert_funding_rates(funding_rates),
        }

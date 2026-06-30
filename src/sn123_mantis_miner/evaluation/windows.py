from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.schemas import MS_PER_MINUTE, normalize_symbol


@dataclass(frozen=True)
class WalkForwardWindow:
    index: int
    train_start_ms: int
    train_end_ms: int
    test_start_ms: int
    test_end_ms: int
    test_times_ms: tuple[int, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "index": self.index,
            "train_start_ms": self.train_start_ms,
            "train_end_ms": self.train_end_ms,
            "test_start_ms": self.test_start_ms,
            "test_end_ms": self.test_end_ms,
            "test_count": len(self.test_times_ms),
        }


def candle_close_times(
    cache: CausalDataCache,
    symbol: str,
    *,
    interval_ms: int = MS_PER_MINUTE,
    start_ms: int | None = None,
    end_ms: int | None = None,
) -> list[int]:
    symbol = normalize_symbol(symbol)
    params: list[object] = [symbol, int(interval_ms)]
    where = ["symbol = ?", "interval_ms = ?"]
    if start_ms is not None:
        where.append("close_time_ms >= ?")
        params.append(int(start_ms))
    if end_ms is not None:
        where.append("close_time_ms <= ?")
        params.append(int(end_ms))
    rows = cache.conn.execute(
        f"SELECT close_time_ms FROM candles WHERE {' AND '.join(where)} ORDER BY close_time_ms ASC",
        params,
    ).fetchall()
    return [int(row[0]) for row in rows]


def common_candle_close_times(
    cache: CausalDataCache,
    symbols: Sequence[str],
    *,
    interval_ms: int = MS_PER_MINUTE,
    start_ms: int | None = None,
    end_ms: int | None = None,
    require_all: bool = True,
) -> list[int]:
    symbols = [normalize_symbol(s) for s in symbols]
    if not symbols:
        return []
    sets = [set(candle_close_times(cache, s, interval_ms=interval_ms, start_ms=start_ms, end_ms=end_ms)) for s in symbols]
    if not sets:
        return []
    times = set.intersection(*sets) if require_all else set.union(*sets)
    return sorted(times)


def choose_evaluation_times(
    cache: CausalDataCache,
    *,
    anchor_symbol: str = "BTC",
    interval_ms: int = MS_PER_MINUTE,
    horizon_bars: int = 60,
    warmup_bars: int = 96,
    max_samples: int = 64,
    stride_bars: int = 10,
    start_ms: int | None = None,
    end_ms: int | None = None,
) -> list[int]:
    """Pick as-of timestamps with enough past and future labels available.

    Timestamps are based on closed candles for ``anchor_symbol``.  The function
    skips an initial warmup segment and the final future horizon segment, so
    feature generation remains causal and labels are fully observable locally.
    """
    times = candle_close_times(cache, anchor_symbol, interval_ms=interval_ms, start_ms=start_ms, end_ms=end_ms)
    min_needed = warmup_bars + horizon_bars + 1
    if len(times) < min_needed:
        return []
    eligible = times[warmup_bars : len(times) - horizon_bars]
    stride = max(1, int(stride_bars))
    sampled = eligible[::stride]
    if max_samples > 0:
        sampled = sampled[-int(max_samples) :]
    return [int(t) for t in sampled]


def build_walk_forward_windows(
    times_ms: Sequence[int],
    *,
    train_points: int = 24,
    test_points: int = 8,
    step_points: int | None = None,
) -> list[WalkForwardWindow]:
    times = [int(t) for t in sorted(set(times_ms))]
    if not times or train_points <= 0 or test_points <= 0:
        return []
    if step_points is None:
        step_points = test_points
    step = max(1, int(step_points))
    windows: list[WalkForwardWindow] = []
    i = 0
    cursor = train_points
    while cursor + test_points <= len(times):
        train = times[cursor - train_points : cursor]
        test = times[cursor : cursor + test_points]
        windows.append(
            WalkForwardWindow(
                index=i,
                train_start_ms=train[0],
                train_end_ms=train[-1],
                test_start_ms=test[0],
                test_end_ms=test[-1],
                test_times_ms=tuple(test),
            )
        )
        cursor += step
        i += 1
    return windows

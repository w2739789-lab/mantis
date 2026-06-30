from __future__ import annotations

from dataclasses import dataclass

from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.schemas import MS_PER_MINUTE
from sn123_mantis_miner.evaluation.labels import max_horizon_bars
from sn123_mantis_miner.evaluation.windows import candle_close_times, choose_evaluation_times


@dataclass(frozen=True)
class CacheDepthStatus:
    anchor_symbol: str
    candle_count: int
    interval_ms: int
    requested_warmup_bars: int
    requested_horizon_bars: int
    effective_warmup_bars: int
    effective_horizon_bars: int
    evaluation_times: int
    sufficient_for_backtest: bool
    sufficient_for_competitive_backtest: bool

    def to_dict(self) -> dict[str, object]:
        return {
            "anchor_symbol": self.anchor_symbol,
            "candle_count": self.candle_count,
            "interval_ms": self.interval_ms,
            "requested_warmup_bars": self.requested_warmup_bars,
            "requested_horizon_bars": self.requested_horizon_bars,
            "effective_warmup_bars": self.effective_warmup_bars,
            "effective_horizon_bars": self.effective_horizon_bars,
            "evaluation_times": self.evaluation_times,
            "sufficient_for_backtest": self.sufficient_for_backtest,
            "sufficient_for_competitive_backtest": self.sufficient_for_competitive_backtest,
        }


def adaptive_backtest_times(
    cache: CausalDataCache,
    *,
    anchor_symbol: str = "BTC",
    interval_ms: int = MS_PER_MINUTE,
    warmup_bars: int = 120,
    horizon_bars: int | None = None,
    max_samples: int = 48,
    stride_bars: int = 10,
    min_eval_times: int = 4,
    competitive_min_eval_times: int = 12,
) -> tuple[int, int, list[int]]:
    """Pick warmup/horizon that fit available cache depth for local walk-forward backtests."""
    requested_horizon = int(horizon_bars or max_horizon_bars())
    times = candle_close_times(cache, anchor_symbol, interval_ms=interval_ms)
    candle_count = len(times)
    if candle_count < warmup_bars + 8:
        warmup_bars = max(4, min(warmup_bars, candle_count // 3))

    for horizon in range(min(requested_horizon, max(4, candle_count - warmup_bars - 2)), 3, -1):
        warmup = max(4, min(warmup_bars, candle_count - horizon - 2))
        stride = max(1, min(stride_bars, max(1, (candle_count - warmup - horizon) // max(min_eval_times, 1))))
        eval_times = choose_evaluation_times(
            cache,
            anchor_symbol=anchor_symbol,
            interval_ms=interval_ms,
            horizon_bars=horizon,
            warmup_bars=warmup,
            max_samples=max_samples,
            stride_bars=stride,
        )
        if len(eval_times) >= min_eval_times:
            return warmup, horizon, eval_times
    return warmup_bars, requested_horizon, []


def assess_cache_depth(
    cache: CausalDataCache,
    *,
    anchor_symbol: str = "BTC",
    interval_ms: int = MS_PER_MINUTE,
    warmup_bars: int = 120,
    horizon_bars: int | None = None,
    max_samples: int = 48,
    stride_bars: int = 10,
) -> CacheDepthStatus:
    requested_horizon = int(horizon_bars or max_horizon_bars())
    candle_count = len(candle_close_times(cache, anchor_symbol, interval_ms=interval_ms))
    effective_warmup, effective_horizon, eval_times = adaptive_backtest_times(
        cache,
        anchor_symbol=anchor_symbol,
        interval_ms=interval_ms,
        warmup_bars=warmup_bars,
        horizon_bars=requested_horizon,
        max_samples=max_samples,
        stride_bars=stride_bars,
    )
    n = len(eval_times)
    return CacheDepthStatus(
        anchor_symbol=anchor_symbol,
        candle_count=candle_count,
        interval_ms=interval_ms,
        requested_warmup_bars=warmup_bars,
        requested_horizon_bars=requested_horizon,
        effective_warmup_bars=effective_warmup,
        effective_horizon_bars=effective_horizon,
        evaluation_times=n,
        sufficient_for_backtest=n >= 4,
        sufficient_for_competitive_backtest=n >= 12,
    )

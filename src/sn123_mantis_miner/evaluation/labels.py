from __future__ import annotations

import math
from dataclasses import dataclass
from statistics import median
from typing import Any, Mapping, Sequence

from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.schemas import Candle, FundingRate, MS_PER_MINUTE, normalize_symbol
from sn123_mantis_miner.mantis_public import config


def challenge_horizon_bars(spec: Mapping[str, Any], *, default_for_event: int = 60) -> int:
    loss_func = str(spec.get("loss_func", ""))
    if loss_func == "trade_mix":
        return max(1, int(spec.get("horizon_bars") or default_for_event))
    if loss_func == "range_breakout_multi":
        return default_for_event
    blocks = int(spec.get("blocks_ahead") or default_for_event * config.SAMPLE_EVERY)
    return max(1, int(round(blocks / max(1, int(config.SAMPLE_EVERY)))))


def max_horizon_bars(specs: Sequence[Mapping[str, Any]] | None = None) -> int:
    specs = list(specs or config.CHALLENGES)
    return max(challenge_horizon_bars(spec) for spec in specs)


@dataclass(frozen=True)
class LabeledPrediction:
    ticker: str
    as_of_ms: int
    kind: str
    label: int | float
    score: float | None = None
    asset: str | None = None
    probabilities: tuple[float, ...] | None = None
    pnl: float | None = None
    future_return: float | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "ticker": self.ticker,
            "as_of_ms": self.as_of_ms,
            "kind": self.kind,
            "asset": self.asset,
            "label": self.label,
            "score": self.score,
            "probabilities": list(self.probabilities) if self.probabilities is not None else None,
            "pnl": self.pnl,
            "future_return": self.future_return,
        }


def _latest_candle(cache: CausalDataCache, symbol: str, *, interval_ms: int, as_of_ms: int) -> Candle | None:
    return cache.latest_closed_candle(symbol, interval_ms=interval_ms, as_of_ms=as_of_ms)


def _future_candles(
    cache: CausalDataCache,
    symbol: str,
    *,
    interval_ms: int,
    as_of_ms: int,
    horizon_bars: int,
) -> list[Candle]:
    end_ms = int(as_of_ms + horizon_bars * interval_ms)
    candles = cache.candles_between(
        symbol,
        interval_ms=interval_ms,
        start_ms=int(as_of_ms + 1),
        end_ms=end_ms,
    )
    return candles


def future_return(
    cache: CausalDataCache,
    symbol: str,
    *,
    interval_ms: int,
    as_of_ms: int,
    horizon_bars: int,
) -> float | None:
    current = _latest_candle(cache, symbol, interval_ms=interval_ms, as_of_ms=as_of_ms)
    future = _future_candles(cache, symbol, interval_ms=interval_ms, as_of_ms=as_of_ms, horizon_bars=horizon_bars)
    if current is None or current.close <= 0 or len(future) < horizon_bars:
        return None
    final = future[-1]
    return (final.close / current.close) - 1.0


def _recent_log_return_std(cache: CausalDataCache, symbol: str, *, interval_ms: int, as_of_ms: int, lookback: int = 60) -> float:
    candles = cache.candles_until(symbol, interval_ms=interval_ms, as_of_ms=as_of_ms, limit=lookback + 1)
    if len(candles) < 3:
        return 0.003
    returns: list[float] = []
    for prev, cur in zip(candles, candles[1:]):
        if prev.close > 0 and cur.close > 0:
            returns.append(math.log(cur.close / prev.close))
    if len(returns) < 2:
        return 0.003
    mu = sum(returns) / len(returns)
    sigma = math.sqrt(sum((r - mu) ** 2 for r in returns) / len(returns))
    return max(0.0005, sigma)


def _future_funding_change(cache: CausalDataCache, symbol: str, *, as_of_ms: int, horizon_ms: int) -> float | None:
    symbol = normalize_symbol(symbol)
    current = cache.latest_funding_rate(symbol, as_of_ms=as_of_ms)
    if current is None:
        return None
    rows = cache.conn.execute(
        """
        SELECT * FROM funding_rates
        WHERE symbol = ? AND funding_time_ms > ? AND funding_time_ms <= ?
        ORDER BY funding_time_ms ASC
        """,
        [symbol, int(as_of_ms), int(as_of_ms + horizon_ms)],
    ).fetchall()
    if not rows:
        return None
    future = CausalDataCache._row_to_funding_rate(rows[-1])
    return future.funding_rate - current.funding_rate


def _normalize_probs(values: Sequence[float], expected: int) -> tuple[float, ...]:
    vals = [max(1e-9, float(v)) for v in list(values)[:expected]]
    if len(vals) < expected:
        vals += [1e-9] * (expected - len(vals))
    total = sum(vals)
    if total <= 0:
        return tuple(1.0 / expected for _ in range(expected))
    return tuple(v / total for v in vals)


def _bucket_label(ret: float, vol: float) -> int:
    scale = max(0.002, vol * math.sqrt(60.0))
    if ret <= -1.25 * scale:
        return 0
    if ret <= -0.25 * scale:
        return 1
    if ret < 0.25 * scale:
        return 2
    if ret < 1.25 * scale:
        return 3
    return 4


def build_challenge_examples(
    cache: CausalDataCache,
    spec: Mapping[str, Any],
    prediction: Any,
    *,
    as_of_ms: int,
    interval_ms: int = MS_PER_MINUTE,
) -> list[LabeledPrediction]:
    ticker = str(spec["ticker"])
    loss_func = str(spec.get("loss_func", ""))
    horizon_bars = challenge_horizon_bars(spec)

    if loss_func == "binary":
        symbol = str(spec.get("price_key") or ticker)
        ret = future_return(cache, symbol, interval_ms=interval_ms, as_of_ms=as_of_ms, horizon_bars=horizon_bars)
        if ret is None:
            return []
        score = float(prediction[0]) if isinstance(prediction, Sequence) and prediction else float(prediction)
        return [LabeledPrediction(ticker=ticker, as_of_ms=as_of_ms, kind="binary", label=int(ret > 0.0), score=score, future_return=ret)]

    if loss_func == "hitfirst":
        symbol = str(spec.get("price_key") or "ETH")
        current = _latest_candle(cache, symbol, interval_ms=interval_ms, as_of_ms=as_of_ms)
        future = _future_candles(cache, symbol, interval_ms=interval_ms, as_of_ms=as_of_ms, horizon_bars=horizon_bars)
        if current is None or len(future) < max(3, min(horizon_bars, 5)):
            return []
        recent_std = _recent_log_return_std(cache, symbol, interval_ms=interval_ms, as_of_ms=as_of_ms)
        barrier = max(0.0015, 1.4 * recent_std * math.sqrt(min(horizon_bars, 120)))
        up = current.close * (1.0 + barrier)
        down = current.close * (1.0 - barrier)
        label = 2
        for candle in future:
            hit_up = candle.high >= up
            hit_down = candle.low <= down
            if hit_up and hit_down:
                label = 0 if candle.close >= current.close else 1
                break
            if hit_up:
                label = 0
                break
            if hit_down:
                label = 1
                break
        probs = _normalize_probs(prediction, 3)
        return [LabeledPrediction(ticker=ticker, as_of_ms=as_of_ms, kind="multiclass", label=label, probabilities=probs)]

    if loss_func == "lbfgs":
        symbol = str(spec.get("price_key") or ("BTC" if ticker.startswith("BTC") else "ETH"))
        ret = future_return(cache, symbol, interval_ms=interval_ms, as_of_ms=as_of_ms, horizon_bars=horizon_bars)
        if ret is None:
            return []
        vol = _recent_log_return_std(cache, symbol, interval_ms=interval_ms, as_of_ms=as_of_ms)
        label = _bucket_label(ret, vol)
        probs = _normalize_probs(prediction[:5], 5) if isinstance(prediction, Sequence) else tuple([0.2] * 5)
        return [LabeledPrediction(ticker=ticker, as_of_ms=as_of_ms, kind="multiclass", label=label, probabilities=probs, future_return=ret)]

    if loss_func == "range_breakout_multi":
        out: list[LabeledPrediction] = []
        for asset in spec.get("assets") or []:
            ret = future_return(cache, str(asset), interval_ms=interval_ms, as_of_ms=as_of_ms, horizon_bars=horizon_bars)
            if ret is None:
                continue
            asset_pred = prediction.get(asset, [0.5, 0.5]) if isinstance(prediction, Mapping) else [0.5, 0.5]
            p_cont = float(asset_pred[0]) if isinstance(asset_pred, Sequence) and asset_pred else 0.5
            out.append(LabeledPrediction(ticker=ticker, as_of_ms=as_of_ms, kind="binary", asset=str(asset), label=int(ret > 0), score=p_cont, future_return=ret))
        return out

    if loss_func == "xsec_rank":
        returns: dict[str, float] = {}
        for asset in spec.get("assets") or []:
            ret = future_return(cache, str(asset), interval_ms=interval_ms, as_of_ms=as_of_ms, horizon_bars=horizon_bars)
            if ret is not None:
                returns[str(asset)] = ret
        if len(returns) < 3:
            return []
        med = median(returns.values())
        out = []
        for asset, ret in returns.items():
            score = float(prediction.get(asset, 0.0)) if isinstance(prediction, Mapping) else 0.0
            out.append(LabeledPrediction(ticker=ticker, as_of_ms=as_of_ms, kind="xsec", asset=asset, label=int(ret > med), score=score, future_return=ret))
        return out

    if loss_func == "funding_xsec":
        horizon_ms = horizon_bars * interval_ms
        changes: dict[str, float] = {}
        for asset in spec.get("assets") or []:
            change = _future_funding_change(cache, str(asset), as_of_ms=as_of_ms, horizon_ms=horizon_ms)
            if change is not None:
                changes[str(asset)] = change
        if len(changes) < 3:
            return []
        med = median(changes.values())
        out = []
        for asset, change in changes.items():
            score = float(prediction.get(asset, 0.0)) if isinstance(prediction, Mapping) else 0.0
            out.append(LabeledPrediction(ticker=ticker, as_of_ms=as_of_ms, kind="xsec", asset=asset, label=int(change > med), score=score))
        return out

    if loss_func == "trade_mix":
        fee = float(spec.get("fee_bps") or 20.0) / 10_000.0
        out = []
        for asset in spec.get("assets") or []:
            ret = future_return(cache, str(asset), interval_ms=interval_ms, as_of_ms=as_of_ms, horizon_bars=horizon_bars)
            if ret is None:
                continue
            position = float(prediction.get(asset, 0.0)) if isinstance(prediction, Mapping) else 0.0
            pnl = position * ret - abs(position) * fee
            out.append(LabeledPrediction(ticker=ticker, as_of_ms=as_of_ms, kind="pnl", asset=str(asset), label=ret, score=position, pnl=pnl, future_return=ret))
        return out

    return []

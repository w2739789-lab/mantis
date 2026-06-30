from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Sequence

from sn123_mantis_miner.data.aligner import CausalDataAligner
from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.quality import QualityReport, assess_snapshot


@dataclass(frozen=True)
class CacheFreshnessStatus:
    ok: bool
    as_of_ms: int
    candle_symbols_checked: tuple[str, ...]
    funding_symbols_checked: tuple[str, ...]
    row_counts: dict[str, int]
    quality: dict[str, Any]


def check_cache_freshness(
    cache: CausalDataCache,
    *,
    as_of_ms: int,
    candle_symbols: Sequence[str],
    funding_symbols: Sequence[str],
    interval_ms: int,
    max_candle_age_ms: int,
    max_funding_age_ms: int,
    require_all_candles: bool = False,
    require_all_funding: bool = False,
) -> CacheFreshnessStatus:
    aligner = CausalDataAligner(cache)
    snapshot = aligner.snapshot(
        as_of_ms=as_of_ms,
        candle_symbols=list(candle_symbols),
        interval_ms=interval_ms,
        funding_symbols=list(funding_symbols),
    )
    quality: QualityReport = assess_snapshot(
        snapshot,
        max_candle_age_ms=max_candle_age_ms,
        max_funding_age_ms=max_funding_age_ms,
        require_all_candles=require_all_candles,
        require_all_funding=require_all_funding,
    )
    return CacheFreshnessStatus(
        ok=quality.ok,
        as_of_ms=as_of_ms,
        candle_symbols_checked=tuple(candle_symbols),
        funding_symbols_checked=tuple(funding_symbols),
        row_counts=cache.row_counts(),
        quality=quality.as_dict(),
    )


def should_check_cache_freshness(settings: object) -> bool:
    if not getattr(settings, "use_data_models", False):
        return False
    if not getattr(settings, "cache_freshness_check", True):
        return False
    if getattr(settings, "dry_run", True) and not getattr(settings, "cache_freshness_check_in_dry_run", False):
        return False
    return True


def check_cache_freshness_for_settings(
    settings: object,
    *,
    as_of_ms: int | None = None,
) -> CacheFreshnessStatus:
    from sn123_mantis_miner.data.binance import interval_to_ms
    from sn123_mantis_miner.data.symbols import mantis_crypto_assets, mantis_funding_assets, select_assets

    resolved_as_of_ms = int(as_of_ms if as_of_ms is not None else time.time() * 1000)
    candle_symbols = select_assets(
        getattr(settings, "data_feed_assets", "auto"),
        default=mantis_crypto_assets(),
    )
    funding_symbols = select_assets(
        getattr(settings, "data_feed_funding_assets", "auto"),
        default=mantis_funding_assets(),
    )
    interval_ms = interval_to_ms(str(getattr(settings, "data_feed_candle_interval", "1m")))
    with CausalDataCache(getattr(settings, "data_cache_path")) as cache:
        return check_cache_freshness(
            cache,
            as_of_ms=resolved_as_of_ms,
            candle_symbols=candle_symbols,
            funding_symbols=funding_symbols,
            interval_ms=interval_ms,
            max_candle_age_ms=int(getattr(settings, "max_candle_age_ms", 180_000)),
            max_funding_age_ms=int(getattr(settings, "max_funding_age_ms", 86_400_000)),
            require_all_candles=bool(getattr(settings, "cache_freshness_require_all_candles", True)),
            require_all_funding=bool(getattr(settings, "cache_freshness_require_all_funding", False)),
        )


def cache_freshness_messages(status: CacheFreshnessStatus) -> tuple[list[str], list[str]]:
    warnings: list[str] = []
    errors: list[str] = []
    for issue in status.quality.get("issues", []):
        message = str(issue.get("message", "cache freshness issue"))
        symbol = issue.get("symbol")
        if symbol:
            message = f"{symbol}: {message}"
        if issue.get("severity") == "error":
            errors.append(message)
        else:
            warnings.append(message)
    return warnings, errors

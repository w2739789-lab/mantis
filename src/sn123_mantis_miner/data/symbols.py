from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Iterable, Mapping, Sequence

from sn123_mantis_miner.mantis_public import config

# Binance USDⓈ-M futures often uses contract multipliers for very small assets.
# Keep cache symbols in MANTIS asset notation (e.g. PEPE, SHIB); only the remote
# exchange symbol is transformed here.
DEFAULT_BINANCE_FUTURES_OVERRIDES: dict[str, str] = {
    "PEPE": "1000PEPEUSDT",
    "SHIB": "1000SHIBUSDT",
}


def _split_csv(value: str | None) -> list[str]:
    if not value:
        return []
    return [item.strip().upper() for item in value.split(",") if item.strip()]


def parse_pair_overrides(value: str | None) -> dict[str, str]:
    """Parse ASSET=REMOTE,ASSET2=REMOTE2 style override strings."""
    out: dict[str, str] = {}
    if not value:
        return out
    for item in value.split(","):
        raw = item.strip()
        if not raw:
            continue
        if "=" not in raw:
            raise ValueError(f"Invalid symbol override {raw!r}; expected ASSET=REMOTE")
        asset, remote = raw.split("=", 1)
        asset = asset.strip().upper()
        remote = remote.strip().upper()
        if not asset or not remote:
            raise ValueError(f"Invalid symbol override {raw!r}; empty side")
        out[asset] = remote
    return out


def mantis_crypto_assets() -> list[str]:
    assets = set(getattr(config, "BREAKOUT_ASSETS", []))
    assets.update(getattr(config, "FUNDING_ASSETS", []))
    assets.update(getattr(config, "TRADE_MIX_ASSETS", []))
    assets.update(["BTC", "ETH"])
    return sorted(str(asset).upper() for asset in assets)


def mantis_funding_assets() -> list[str]:
    return sorted(str(asset).upper() for asset in getattr(config, "FUNDING_ASSETS", []))


def select_assets(raw: str | None, *, default: Sequence[str]) -> list[str]:
    if raw is None or raw.strip() == "" or raw.strip().lower() == "auto":
        return list(default)
    return _split_csv(raw)


@dataclass(frozen=True)
class ExchangeSymbolMapper:
    """Map MANTIS assets to exchange-specific symbols.

    Unknown assets are intentionally mapped to ASSET+quote by default.  The
    feed worker catches exchange rejections per symbol, logs them, and keeps the
    miner alive; users can set unsupported_assets or pair_overrides without code
    changes once they know which venue symbols are available in their region.
    """

    quote_asset: str = "USDT"
    pair_overrides: Mapping[str, str] = field(default_factory=lambda: dict(DEFAULT_BINANCE_FUTURES_OVERRIDES))
    unsupported_assets: frozenset[str] = frozenset()

    @classmethod
    def from_env(cls) -> "ExchangeSymbolMapper":
        overrides = dict(DEFAULT_BINANCE_FUTURES_OVERRIDES)
        overrides.update(parse_pair_overrides(os.getenv("MANTIS_BINANCE_SYMBOL_OVERRIDES")))
        unsupported = frozenset(_split_csv(os.getenv("MANTIS_UNSUPPORTED_EXCHANGE_ASSETS")))
        quote = os.getenv("MANTIS_EXCHANGE_QUOTE_ASSET", "USDT").strip().upper() or "USDT"
        return cls(quote_asset=quote, pair_overrides=overrides, unsupported_assets=unsupported)

    def remote_symbol(self, asset: str) -> str | None:
        norm = str(asset).strip().upper()
        if not norm or norm in self.unsupported_assets:
            return None
        if norm in self.pair_overrides:
            return self.pair_overrides[norm]
        return f"{norm}{self.quote_asset}"

    def mapped_assets(self, assets: Iterable[str]) -> dict[str, str]:
        out: dict[str, str] = {}
        for asset in assets:
            remote = self.remote_symbol(asset)
            if remote is not None:
                out[str(asset).strip().upper()] = remote
        return out

from __future__ import annotations

from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.funding_data import SyntheticFundingRateSource
from sn123_mantis_miner.data.market_data import SyntheticCandleSource
from sn123_mantis_miner.data.schemas import MS_PER_HOUR, MS_PER_MINUTE
from sn123_mantis_miner.features.market_features import build_feature_bundle, required_funding_symbols, required_market_symbols


def test_required_symbols_include_core_challenge_assets() -> None:
    market = set(required_market_symbols())
    funding = set(required_funding_symbols())
    assert {"BTC", "ETH", "SOL", "TAO"}.issubset(market)
    assert {"BTC", "ETH", "SOL", "TAO"}.issubset(funding)
    assert "CADUSD" in market
    assert "XAGUSD" in market


def test_feature_bundle_uses_only_as_of_safe_rows(tmp_path) -> None:
    db = tmp_path / "features.sqlite3"
    symbols = ["BTC", "ETH"]
    start_ms = 1_700_000_000_000
    candles = SyntheticCandleSource(symbols=symbols, start_ms=start_ms, periods=20, interval_ms=MS_PER_MINUTE).load_candles()
    rates = SyntheticFundingRateSource(symbols=symbols, start_ms=start_ms, periods=4, interval_ms=8 * MS_PER_HOUR).load_funding_rates()
    as_of_ms = start_ms + 10 * MS_PER_MINUTE
    with CausalDataCache(db) as cache:
        cache.upsert_many(candles=candles, funding_rates=rates)
        bundle = build_feature_bundle(
            cache,
            as_of_ms=as_of_ms,
            interval_ms=MS_PER_MINUTE,
            market_symbols=symbols,
            funding_symbols=symbols,
            market_lookback=12,
        )
    bundle.require_no_future_leakage()
    assert set(bundle.market) == set(symbols)
    assert all(feature.last_close_time_ms <= as_of_ms for feature in bundle.market.values())
    assert all(feature.funding_time_ms <= as_of_ms for feature in bundle.funding.values())
    assert bundle.market["BTC"].has_market is True
    assert bundle.market["BTC"].candle_count <= 12

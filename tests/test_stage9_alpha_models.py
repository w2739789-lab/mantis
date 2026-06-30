from __future__ import annotations

from dataclasses import replace

from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.funding_data import SyntheticFundingRateSource
from sn123_mantis_miner.data.market_data import SyntheticCandleSource
from sn123_mantis_miner.data.schemas import MS_PER_HOUR, MS_PER_MINUTE
from sn123_mantis_miner.evaluation.runner import BacktestConfig, run_backtest
from sn123_mantis_miner.features.market_features import required_funding_symbols, required_market_symbols
from sn123_mantis_miner.live_loop import run_once
from sn123_mantis_miner.mantis_public import config
from sn123_mantis_miner.models.alpha import ALPHA_TICKERS, build_alpha_embeddings_from_cache_path, summarize_alpha_embeddings
from sn123_mantis_miner.models.data_engine import build_data_driven_embeddings_from_cache_path
from sn123_mantis_miner.payload.assemble import build_live_embeddings_dict
from sn123_mantis_miner.payload.validate import validate_embeddings
from sn123_mantis_miner.settings import Settings


def _fake_generate_v2(hotkey, lock_seconds, owner_pk_hex, payload_text, embeddings):
    return {
        "v": 2,
        "round": 100,
        "hk": hotkey,
        "owner_pk": owner_pk_hex,
        "C": {"nonce": "00" * 12, "ct": "11"},
        "W_owner": {"pke": "22" * 32, "nonce": "33" * 12, "ct": "44"},
        "W_time": {"ct": "55"},
        "binding": "66" * 32,
        "alg": config.ALG_LABEL_V2,
    }


def _build_full_sample_cache(db, *, candle_periods: int = 420, funding_periods: int = 96) -> int:
    start_ms = 1_700_000_000_000
    market_symbols = required_market_symbols()
    funding_symbols = required_funding_symbols()
    candles = SyntheticCandleSource(
        symbols=market_symbols,
        start_ms=start_ms,
        periods=candle_periods,
        interval_ms=MS_PER_MINUTE,
    ).load_candles()
    rates = SyntheticFundingRateSource(
        symbols=funding_symbols,
        start_ms=start_ms,
        periods=funding_periods,
        interval_ms=8 * MS_PER_HOUR,
    ).load_funding_rates()
    with CausalDataCache(db) as cache:
        cache.upsert_many(candles=candles, funding_rates=rates)
    return start_ms + (candle_periods - 1) * MS_PER_MINUTE


def test_alpha_embeddings_are_valid_and_mark_high_priority_tickers(tmp_path) -> None:
    db = tmp_path / "alpha.sqlite3"
    as_of_ms = _build_full_sample_cache(db)
    payload, bundle, fallback = build_alpha_embeddings_from_cache_path(db, as_of_ms=as_of_ms, interval_ms=MS_PER_MINUTE)
    result = validate_embeddings(payload)
    assert result.ok, result.errors
    assert bundle.market_coverage == 1.0
    summaries = summarize_alpha_embeddings(payload, fallback_tickers=fallback)
    by_ticker = {s.ticker: s for s in summaries}
    for ticker in ALPHA_TICKERS:
        assert by_ticker[ticker].alpha_enabled is True
        assert by_ticker[ticker].std_value > 0.0


def test_alpha_differs_from_stage6_for_high_priority_lanes(tmp_path) -> None:
    db = tmp_path / "alpha.sqlite3"
    as_of_ms = _build_full_sample_cache(db)
    alpha_payload, _, _ = build_alpha_embeddings_from_cache_path(db, as_of_ms=as_of_ms, interval_ms=MS_PER_MINUTE)
    data_payload, _, _ = build_data_driven_embeddings_from_cache_path(db, as_of_ms=as_of_ms, interval_ms=MS_PER_MINUTE)
    changed = [ticker for ticker in ALPHA_TICKERS if alpha_payload[ticker] != data_payload[ticker]]
    assert len(changed) >= 5
    # Low-priority lanes should remain governed by Stage 6 data baseline.
    assert alpha_payload["ETH"] == data_payload["ETH"]


def test_live_embeddings_can_select_alpha_mode(tmp_path) -> None:
    db = tmp_path / "alpha.sqlite3"
    as_of_ms = _build_full_sample_cache(db)
    payload = build_live_embeddings_dict(
        use_data_models=True,
        use_alpha_models=True,
        cache_path=str(db),
        as_of_ms=as_of_ms,
        interval_ms=MS_PER_MINUTE,
    )
    assert validate_embeddings(payload).ok


def test_run_once_can_use_alpha_models(tmp_path) -> None:
    db = tmp_path / "alpha.sqlite3"
    _build_full_sample_cache(db)
    settings = Settings(
        hotkey="hotkey123",
        owner_hpke_public_key_hex="00" * 32,
        lock_seconds=30,
        dry_run=True,
        encrypted_payload_out=tmp_path / "encrypted.json",
        data_cache_path=db,
        use_data_models=True,
        use_alpha_models=True,
    )
    result = run_once(settings, cycle_id=1, generator=_fake_generate_v2)
    assert result.ok is True
    assert result.alpha_models_enabled is True


def test_alpha_backtest_report_is_valid(tmp_path) -> None:
    db = tmp_path / "alpha_backtest.sqlite3"
    _build_full_sample_cache(db, candle_periods=900, funding_periods=140)
    report = run_backtest(
        BacktestConfig(
            cache_path=db,
            model_name="stage9_alpha",
            model_version="test",
            model_mode="alpha",
            max_samples=8,
            stride_bars=12,
            warmup_bars=160,
        )
    )
    assert report.payload_valid_rate == 1.0
    assert len(report.evaluation_times_ms) == 8
    assert report.aggregate_score() is not None

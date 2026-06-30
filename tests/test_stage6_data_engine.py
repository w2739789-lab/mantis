from __future__ import annotations

from dataclasses import replace

from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.funding_data import SyntheticFundingRateSource
from sn123_mantis_miner.data.market_data import SyntheticCandleSource
from sn123_mantis_miner.data.schemas import MS_PER_HOUR, MS_PER_MINUTE
from sn123_mantis_miner.features.market_features import required_funding_symbols, required_market_symbols
from sn123_mantis_miner.live_loop import run_once
from sn123_mantis_miner.mantis_public import config
from sn123_mantis_miner.models.data_engine import build_data_driven_embeddings_from_cache_path
from sn123_mantis_miner.payload.assemble import build_data_driven_embeddings_dict, build_live_embeddings_dict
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


def _build_full_sample_cache(db) -> int:
    start_ms = 1_700_000_000_000
    market_symbols = required_market_symbols()
    funding_symbols = required_funding_symbols()
    candles = SyntheticCandleSource(symbols=market_symbols, start_ms=start_ms, periods=150, interval_ms=MS_PER_MINUTE).load_candles()
    rates = SyntheticFundingRateSource(symbols=funding_symbols, start_ms=start_ms, periods=16, interval_ms=8 * MS_PER_HOUR).load_funding_rates()
    with CausalDataCache(db) as cache:
        cache.upsert_many(candles=candles, funding_rates=rates)
    return start_ms + 149 * MS_PER_MINUTE


def test_data_driven_embeddings_are_valid_with_full_cache(tmp_path) -> None:
    db = tmp_path / "full.sqlite3"
    as_of_ms = _build_full_sample_cache(db)
    payload, bundle, fallback_tickers = build_data_driven_embeddings_from_cache_path(
        db,
        as_of_ms=as_of_ms,
        interval_ms=MS_PER_MINUTE,
    )
    result = validate_embeddings(payload)
    assert result.ok, result.errors
    assert fallback_tickers == []
    assert bundle.market_coverage == 1.0
    assert set(payload) == {c["ticker"] for c in config.CHALLENGES}


def test_data_driven_engine_falls_back_when_cache_is_empty(tmp_path) -> None:
    db = tmp_path / "empty.sqlite3"
    payload = build_data_driven_embeddings_dict(cache_path=str(db), as_of_ms=1_700_000_000_000)
    result = validate_embeddings(payload)
    assert result.ok, result.errors


def test_data_driven_output_changes_when_causal_window_advances(tmp_path) -> None:
    db = tmp_path / "full.sqlite3"
    as_of_late = _build_full_sample_cache(db)
    as_of_early = as_of_late - 10 * MS_PER_MINUTE
    a = build_data_driven_embeddings_dict(cache_path=str(db), as_of_ms=as_of_early, cycle_id=100)
    b = build_data_driven_embeddings_dict(cache_path=str(db), as_of_ms=as_of_late, cycle_id=110)
    changed = [ticker for ticker in a if a[ticker] != b[ticker]]
    assert len(changed) >= 8


def test_live_embeddings_can_select_data_or_fallback(tmp_path) -> None:
    db = tmp_path / "full.sqlite3"
    as_of_ms = _build_full_sample_cache(db)
    data_payload = build_live_embeddings_dict(use_data_models=True, cache_path=str(db), as_of_ms=as_of_ms)
    fallback_payload = build_live_embeddings_dict(use_data_models=False, cycle_id=123)
    assert validate_embeddings(data_payload).ok
    assert validate_embeddings(fallback_payload).ok
    assert data_payload != fallback_payload


def test_run_once_uses_stage6_data_model_flag(tmp_path) -> None:
    db = tmp_path / "full.sqlite3"
    _build_full_sample_cache(db)
    settings = Settings(
        hotkey="hotkey123",
        owner_hpke_public_key_hex="00" * 32,
        lock_seconds=30,
        dry_run=True,
        encrypted_payload_out=tmp_path / "encrypted.json",
        data_cache_path=db,
        use_data_models=True,
    )
    result = run_once(settings, cycle_id=1, generator=_fake_generate_v2)
    assert result.ok is True
    assert result.data_models_enabled is True
    assert result.data_cache_path == str(db)

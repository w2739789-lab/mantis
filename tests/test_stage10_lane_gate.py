from __future__ import annotations

import json

from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.funding_data import SyntheticFundingRateSource
from sn123_mantis_miner.data.market_data import SyntheticCandleSource
from sn123_mantis_miner.data.schemas import MS_PER_HOUR, MS_PER_MINUTE
from sn123_mantis_miner.evaluation.lane_promotion import evaluate_lane_promotions, expand_lanes
from sn123_mantis_miner.evaluation.runner import BacktestConfig, run_backtest
from sn123_mantis_miner.features.market_features import required_funding_symbols, required_market_symbols
from sn123_mantis_miner.models.alpha import build_alpha_embeddings_from_cache_path
from sn123_mantis_miner.models.data_engine import build_data_driven_embeddings_from_cache_path
from sn123_mantis_miner.ops.alpha_gate import parse_enabled_alpha_lanes, resolve_alpha_gate
from sn123_mantis_miner.payload.validate import validate_embeddings


def _cache(db, candle_periods: int = 900, funding_periods: int = 140) -> int:
    start = 1_700_000_000_000
    candles = SyntheticCandleSource(symbols=required_market_symbols(), start_ms=start, periods=candle_periods, interval_ms=MS_PER_MINUTE).load_candles()
    rates = SyntheticFundingRateSource(symbols=required_funding_symbols(), start_ms=start, periods=funding_periods, interval_ms=8 * MS_PER_HOUR).load_funding_rates()
    with CausalDataCache(db) as cache:
        cache.upsert_many(candles=candles, funding_rates=rates)
    return start + (candle_periods - 1) * MS_PER_MINUTE


def test_alpha_lane_parser_expands_lane_names() -> None:
    assert set(parse_enabled_alpha_lanes("FUNDINGXSEC,LBFGS")) == {"FUNDINGXSEC", "ETHLBFGS", "BTCLBFGS"}
    assert set(expand_lanes(["MULTIXSEC"])) == {"MULTIXSEC"}


def test_enabled_alpha_tickers_limit_alpha_changes(tmp_path) -> None:
    db = tmp_path / "limited.sqlite3"
    as_of_ms = _cache(db)
    alpha_payload, _, _ = build_alpha_embeddings_from_cache_path(db, as_of_ms=as_of_ms, interval_ms=MS_PER_MINUTE, enabled_tickers=["FUNDINGXSEC"])
    data_payload, _, _ = build_data_driven_embeddings_from_cache_path(db, as_of_ms=as_of_ms, interval_ms=MS_PER_MINUTE)
    assert validate_embeddings(alpha_payload).ok
    assert alpha_payload["FUNDINGXSEC"] != data_payload["FUNDINGXSEC"]
    assert alpha_payload["MULTIXSEC"] == data_payload["MULTIXSEC"]
    assert alpha_payload["ETHLBFGS"] == data_payload["ETHLBFGS"]


def test_lane_promotion_and_gate_resolution(tmp_path) -> None:
    db = tmp_path / "reports.sqlite3"
    _cache(db)
    baseline = run_backtest(BacktestConfig(cache_path=db, model_mode="data", model_version="baseline", max_samples=8, stride_bars=20, warmup_bars=160))
    candidate = run_backtest(BacktestConfig(cache_path=db, model_mode="alpha", model_version="alpha", max_samples=8, stride_bars=20, warmup_bars=160, market_lookback=240, funding_lookback=48))
    lane_report = evaluate_lane_promotions(candidate, baseline=baseline, lanes=["FUNDINGXSEC"], rules=__import__("sn123_mantis_miner.evaluation.lane_promotion", fromlist=["LanePromotionRules"]).LanePromotionRules(min_samples_per_ticker=1, min_lane_delta=-1.0, min_ticker_delta=-1.0, max_fallback_tickers_per_lane=1))
    assert lane_report.approved_tickers
    gate_path = tmp_path / "gate.json"
    gate_path.write_text(json.dumps(lane_report.to_dict()), encoding="utf-8")
    status = resolve_alpha_gate(use_alpha_models=True, enabled_lanes="FUNDINGXSEC,LBFGS", require_gate=True, gate_path=gate_path, max_gate_age_seconds=3600)
    assert status.allowed
    assert status.approved_tickers == ("FUNDINGXSEC",)

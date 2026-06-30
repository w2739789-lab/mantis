from sn123_mantis_miner.mantis_public import config
from sn123_mantis_miner.models import BaselineSignalEngine, summarize_embeddings
from sn123_mantis_miner.models.common import BaselineContext
from sn123_mantis_miner.models.binary import BinaryBaselineModel
from sn123_mantis_miner.models.hitfirst import HitFirstBaselineModel
from sn123_mantis_miner.models.lbfgs import LbfgsBaselineModel
from sn123_mantis_miner.models.multibreakout import MultiBreakoutBaselineModel
from sn123_mantis_miner.models.xsec_rank import XsecRankBaselineModel
from sn123_mantis_miner.models.funding_xsec import FundingXsecBaselineModel
from sn123_mantis_miner.models.trade_mix import TradeMixBaselineModel
from sn123_mantis_miner.payload.validate import validate_embeddings


def test_engine_predicts_valid_all_challenge_payload():
    payload = BaselineSignalEngine.for_cycle(cycle_id=42, amplitude=0.12).predict_all()
    result = validate_embeddings(payload)
    assert result.ok, result.errors
    assert set(payload) == {c["ticker"] for c in config.CHALLENGES}


def test_engine_is_deterministic_for_same_cycle():
    a = BaselineSignalEngine.for_cycle(cycle_id=42, amplitude=0.12).predict_all()
    b = BaselineSignalEngine.for_cycle(cycle_id=42, amplitude=0.12).predict_all()
    assert a == b


def test_engine_changes_across_cycles():
    a = BaselineSignalEngine.for_cycle(cycle_id=42, amplitude=0.12).predict_all()
    b = BaselineSignalEngine.for_cycle(cycle_id=43, amplitude=0.12).predict_all()
    changed = [ticker for ticker in a if a[ticker] != b[ticker]]
    assert len(changed) == len(config.CHALLENGES)


def test_family_models_output_expected_shapes():
    ctx = BaselineContext(cycle_id=123, amplitude=0.12)
    assert len(BinaryBaselineModel(ctx).predict("ETH")) == 2
    hit = HitFirstBaselineModel(ctx).predict()
    assert len(hit) == 3
    assert abs(sum(hit) - 1.0) < 1e-9
    lb = LbfgsBaselineModel(ctx).predict("ETHLBFGS")
    assert len(lb) == 17
    assert abs(sum(lb[:5]) - 1.0) < 1e-9
    br = MultiBreakoutBaselineModel(ctx).predict("MULTIBREAKOUT", config.BREAKOUT_ASSETS)
    assert set(br) == set(config.BREAKOUT_ASSETS)
    assert all(abs(sum(pair) - 1.0) < 1e-9 for pair in br.values())
    xsec = XsecRankBaselineModel(ctx).predict("MULTIXSEC", config.BREAKOUT_ASSETS)
    assert set(xsec) == set(config.BREAKOUT_ASSETS)
    funding = FundingXsecBaselineModel(ctx).predict("FUNDINGXSEC", config.FUNDING_ASSETS)
    assert set(funding) == set(config.FUNDING_ASSETS)
    trade = TradeMixBaselineModel(ctx).predict("TRADEMIX", config.TRADE_MIX_ASSETS)
    assert set(trade) == set(config.TRADE_MIX_ASSETS)


def test_signal_summary_has_one_row_per_challenge():
    payload = BaselineSignalEngine.for_cycle(cycle_id=42, amplitude=0.12).predict_all()
    summary = summarize_embeddings(payload)
    assert len(summary) == len(config.CHALLENGES)
    assert all(row.scalar_count > 0 for row in summary)
    assert all(row.max_value >= row.min_value for row in summary)

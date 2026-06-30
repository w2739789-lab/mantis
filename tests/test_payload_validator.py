import copy

from sn123_mantis_miner.payload.assemble import build_baseline_embeddings_dict
from sn123_mantis_miner.payload.validate import validate_embeddings


def valid_payload():
    return build_baseline_embeddings_dict(cycle_id=123)


def test_rejects_missing_challenge():
    payload = valid_payload()
    payload.pop("ETH")
    result = validate_embeddings(payload)
    assert not result.ok
    assert any("missing challenge" in e for e in result.errors)


def test_rejects_unknown_challenge():
    payload = valid_payload()
    payload["NOT_A_CHALLENGE"] = [0.1]
    result = validate_embeddings(payload)
    assert not result.ok
    assert any("unknown challenge" in e for e in result.errors)


def test_rejects_wrong_binary_dimension():
    payload = valid_payload()
    payload["ETH"] = [0.1]
    result = validate_embeddings(payload)
    assert not result.ok
    assert any("ETH" in e and "length" in e for e in result.errors)


def test_rejects_hitfirst_sum_not_one():
    payload = valid_payload()
    payload["ETHHITFIRST"] = [0.5, 0.5, 0.5]
    result = validate_embeddings(payload)
    assert not result.ok
    assert any("ETHHITFIRST" in e and "sum" in e for e in result.errors)


def test_rejects_lbfgs_bad_probability():
    payload = valid_payload()
    payload["ETHLBFGS"][5] = 1.5
    result = validate_embeddings(payload)
    assert not result.ok
    assert any("ETHLBFGS" in e and "probability" in e for e in result.errors)


def test_rejects_missing_breakout_asset():
    payload = valid_payload()
    payload["MULTIBREAKOUT"].pop("BTC")
    result = validate_embeddings(payload)
    assert not result.ok
    assert any("MULTIBREAKOUT" in e and "missing assets" in e for e in result.errors)


def test_rejects_breakout_pair_not_summing_to_one():
    payload = valid_payload()
    payload["MULTIBREAKOUT"]["BTC"] = [0.7, 0.7]
    result = validate_embeddings(payload)
    assert not result.ok
    assert any("MULTIBREAKOUT.BTC" in e and "sum" in e for e in result.errors)


def test_rejects_xsec_out_of_bounds():
    payload = valid_payload()
    payload["MULTIXSEC"]["BTC"] = 1.2
    result = validate_embeddings(payload)
    assert not result.ok
    assert any("MULTIXSEC.BTC" in e and "outside" in e for e in result.errors)


def test_rejects_all_zero_binary_challenge():
    payload = valid_payload()
    payload["ETH"] = [0.0, 0.0]
    result = validate_embeddings(payload)
    assert not result.ok
    assert any("ETH" in e and "all zero" in e for e in result.errors)

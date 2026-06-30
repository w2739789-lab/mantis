from sn123_mantis_miner.mantis_public import config
from sn123_mantis_miner.payload.assemble import (
    build_baseline_embeddings_dict,
    embeddings_dict_to_ordered_list,
)
from sn123_mantis_miner.payload.validate import validate_embeddings


def test_baseline_payload_is_valid():
    embeddings = build_baseline_embeddings_dict(cycle_id=123)
    result = validate_embeddings(embeddings)
    assert result.ok, result.errors


def test_ordered_list_matches_config_order():
    embeddings = build_baseline_embeddings_dict(cycle_id=123)
    ordered = embeddings_dict_to_ordered_list(embeddings)
    assert len(ordered) == len(config.CHALLENGES)
    assert ordered[0] == embeddings[config.CHALLENGES[0]["ticker"]]
    assert ordered[-1] == embeddings[config.CHALLENGES[-1]["ticker"]]


def test_baseline_changes_by_cycle_id():
    a = build_baseline_embeddings_dict(cycle_id=1)
    b = build_baseline_embeddings_dict(cycle_id=2)
    assert a != b

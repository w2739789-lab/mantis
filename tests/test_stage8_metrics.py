from __future__ import annotations

from sn123_mantis_miner.evaluation.metrics import binary_auc, spearman, multiclass_accuracy, sharpe


def test_binary_auc_handles_perfect_and_ties() -> None:
    assert binary_auc([0.1, 0.2, 0.8, 0.9], [0, 0, 1, 1]) == 1.0
    assert binary_auc([0.5, 0.5, 0.5, 0.5], [0, 1, 0, 1]) == 0.5


def test_spearman_rank_correlation() -> None:
    assert spearman([1, 2, 3], [10, 20, 30]) == 1.0
    assert spearman([1, 2, 3], [30, 20, 10]) == -1.0


def test_multiclass_accuracy_and_sharpe() -> None:
    assert multiclass_accuracy([[0.8, 0.1, 0.1], [0.2, 0.7, 0.1]], [0, 1]) == 1.0
    assert sharpe([0.01, 0.02, -0.005, 0.015]) is not None

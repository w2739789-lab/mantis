from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from unittest.mock import patch

import pytest

from sn123_mantis_miner.evaluation.datalog_replay import (
    DatalogReplayConfig,
    run_datalog_replay,
)
from sn123_mantis_miner.evaluation.datalog_store import pack_embeddings, storage_dim
from sn123_mantis_miner.evaluation.validator_bridge import ValidatorSalienceResult
from sn123_mantis_miner.mantis_public import config as mantis_config


def _create_minimal_datalog(path: Path) -> None:
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE blocks (idx INTEGER PRIMARY KEY, block INTEGER NOT NULL);
        CREATE TABLE challenge_meta (ticker TEXT PRIMARY KEY, dim INTEGER NOT NULL, blocks_ahead INTEGER NOT NULL);
        CREATE TABLE challenge_data (
            ticker TEXT NOT NULL, sidx INTEGER NOT NULL, price REAL, price_data TEXT,
            hotkeys TEXT, embeddings BLOB, PRIMARY KEY (ticker, sidx)
        );
        """
    )
    conn.execute("INSERT INTO blocks (idx, block) VALUES (0, 0), (1, 5), (2, 10)")
    for spec in mantis_config.CHALLENGES:
        conn.execute(
            "INSERT OR REPLACE INTO challenge_meta (ticker, dim, blocks_ahead) VALUES (?, ?, ?)",
            (spec["ticker"], spec["dim"], int(spec.get("blocks_ahead") or 0)),
        )
    existing_hk = "5ExistingHotkey"
    emb = {existing_hk: [0.55, 0.45]}
    for sidx, price in ((1, 100.0), (2, 101.0)):
        conn.execute(
            "INSERT INTO challenge_data (ticker, sidx, price, hotkeys, embeddings) VALUES (?, ?, ?, ?, ?)",
            ("ETH", sidx, price, json.dumps([existing_hk]), pack_embeddings(emb)),
        )
    conn.commit()
    conn.close()


def _result(db: str, general: dict[str, float], breakdown: dict[str, dict[str, float]] | None = None):
    return ValidatorSalienceResult(
        general=general,
        breakdown=breakdown or {"ETH": general},
        validator_root="/tmp/mantis_validator",
        datalog_path=db,
        max_block_number=None,
    )


def test_observe_mode_report(tmp_path):
    db = tmp_path / "mini.db"
    _create_minimal_datalog(db)
    hotkey = "5ExistingHotkey"

    with patch(
        "sn123_mantis_miner.evaluation.datalog_replay.run_validator_salience",
        return_value=_result(str(db), {hotkey: 0.12, "5Other": 0.88}),
    ):
        report = run_datalog_replay(
            DatalogReplayConfig(
                datalog_path=db,
                hotkey=hotkey,
                mode="observe",
                download_if_missing=False,
                clone_validator=False,
            )
        )

    assert report.ok is True
    assert report.observed is not None
    assert report.observed["hotkey_general_salience"] == pytest.approx(0.12)
    assert report.counterfactual is None


def test_counterfactual_mode_writes_report(tmp_path):
    db = tmp_path / "mini.db"
    _create_minimal_datalog(db)
    hotkey = "5Candidate"

    def provider(cycle_id: int):
        return {"ETH": [0.61, 0.39]}

    observed = _result(str(db), {hotkey: 0.0, "5ExistingHotkey": 0.9})
    counter = _result(str(db), {hotkey: 0.2, "5ExistingHotkey": 0.8})

    with patch(
        "sn123_mantis_miner.evaluation.datalog_replay.run_validator_salience",
        side_effect=[observed, counter],
    ):
        report = run_datalog_replay(
            DatalogReplayConfig(
                datalog_path=db,
                hotkey=hotkey,
                mode="counterfactual",
                overlay_samples=2,
                download_if_missing=False,
                clone_validator=False,
            ),
            embedding_provider=provider,
        )

    assert report.ok is True
    assert report.overlay is not None
    assert report.comparison is not None
    assert report.comparison["delta_general"] == pytest.approx(0.2)
    out = tmp_path / "report.json"
    report.write_json(out)
    data = json.loads(out.read_text())
    assert data["mode"] == "counterfactual"

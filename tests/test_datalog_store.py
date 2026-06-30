from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from sn123_mantis_miner.evaluation.datalog_store import (
    flatten_challenge_embedding,
    inspect_datalog,
    list_overlay_sidx,
    overlay_hotkey_from_provider,
    pack_embeddings,
    patch_hotkey_embedding,
    storage_dim,
    unpack_embeddings,
)
from sn123_mantis_miner.mantis_public import config as mantis_config


def _create_minimal_datalog(path: Path) -> None:
    schema = """
  CREATE TABLE blocks (idx INTEGER PRIMARY KEY, block INTEGER NOT NULL);
  CREATE TABLE challenge_meta (ticker TEXT PRIMARY KEY, dim INTEGER NOT NULL, blocks_ahead INTEGER NOT NULL);
  CREATE TABLE challenge_data (
      ticker TEXT NOT NULL,
      sidx INTEGER NOT NULL,
      price REAL,
      price_data TEXT,
      hotkeys TEXT,
      embeddings BLOB,
      PRIMARY KEY (ticker, sidx)
  );
    """
    conn = sqlite3.connect(path)
    conn.executescript(schema)
    conn.execute("INSERT INTO blocks (idx, block) VALUES (0, 0), (1, 5), (2, 10)")
    for spec in mantis_config.CHALLENGES:
        conn.execute(
            "INSERT OR REPLACE INTO challenge_meta (ticker, dim, blocks_ahead) VALUES (?, ?, ?)",
            (spec["ticker"], spec["dim"], int(spec.get("blocks_ahead") or 0)),
        )
    existing_hk = "5ExistingHotkey"
    emb = {existing_hk: [0.55, 0.45]}
    conn.execute(
        "INSERT INTO challenge_data (ticker, sidx, price, hotkeys, embeddings) VALUES (?, ?, ?, ?, ?)",
        ("ETH", 1, 100.0, json.dumps([existing_hk]), pack_embeddings(emb)),
    )
    conn.execute(
        "INSERT INTO challenge_data (ticker, sidx, price, hotkeys, embeddings) VALUES (?, ?, ?, ?, ?)",
        ("ETH", 2, 101.0, json.dumps([existing_hk]), pack_embeddings(emb)),
    )
    conn.commit()
    conn.close()


def test_pack_unpack_roundtrip():
    emb = {"hk1": [0.1, 0.9], "hk2": [0.4, 0.6]}
    blob = pack_embeddings(emb)
    loaded = unpack_embeddings(blob, 2)
    assert loaded["hk1"] == pytest.approx([0.1, 0.9], rel=1e-3)
    assert loaded["hk2"] == pytest.approx([0.4, 0.6], rel=1e-3)


def test_flatten_multibreakout_dict():
    value = {asset: [0.6, 0.4] for asset in mantis_config.BREAKOUT_ASSETS}
    flat = flatten_challenge_embedding("MULTIBREAKOUT", value)
    assert len(flat) == storage_dim("MULTIBREAKOUT")
    assert flat[0] == pytest.approx(0.6)
    assert flat[1] == pytest.approx(0.4)


def test_inspect_and_overlay(tmp_path):
    db = tmp_path / "mini.db"
    _create_minimal_datalog(db)
    info = inspect_datalog(db)
    assert info.block_count == 3
    assert "ETH" in info.challenge_rows
    assert info.challenge_rows["ETH"] == 2

    sidx_values = list_overlay_sidx(db, ticker="ETH")
    assert sidx_values == [1, 2]

    def provider(cycle_id: int):
        return {"ETH": [0.7, 0.3], "ETHHITFIRST": [0.34, 0.33, 0.33]}

    patched = overlay_hotkey_from_provider(
        db,
        hotkey="5Candidate",
        provider=provider,
        sidx_values=sidx_values,
        tickers=["ETH"],
    )
    assert patched["ETH"] == 2

    conn = sqlite3.connect(db)
    row = conn.execute(
        "SELECT hotkeys, embeddings FROM challenge_data WHERE ticker='ETH' AND sidx=1"
    ).fetchone()
    conn.close()
    hotkeys = json.loads(row[0])
    assert "5Candidate" in hotkeys
    emb = unpack_embeddings(row[1], storage_dim("ETH"))
    assert emb["5Candidate"] == pytest.approx([0.7, 0.3], rel=1e-3)


def test_patch_hotkey_embedding_updates_existing(tmp_path):
    db = tmp_path / "mini.db"
    _create_minimal_datalog(db)
    conn = sqlite3.connect(db)
    ok = patch_hotkey_embedding(
        conn,
        hotkey="5ExistingHotkey",
        ticker="ETH",
        sidx=1,
        vector=[0.2, 0.8],
    )
    conn.commit()
    row = conn.execute(
        "SELECT embeddings FROM challenge_data WHERE ticker='ETH' AND sidx=1"
    ).fetchone()
    conn.close()
    assert ok is True
    emb = unpack_embeddings(row[0], storage_dim("ETH"))
    assert emb["5ExistingHotkey"] == pytest.approx([0.2, 0.8], rel=1e-3)

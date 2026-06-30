from __future__ import annotations

import json
import shutil
import sqlite3
import struct
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import requests

from sn123_mantis_miner.mantis_public import config as mantis_config

SAMPLE_EVERY = int(getattr(mantis_config, "SAMPLE_EVERY", 5))


def storage_dim(ticker: str) -> int:
    spec = mantis_config.CHALLENGE_MAP.get(ticker)
    if not spec:
        raise KeyError(f"unknown ticker: {ticker}")
    assets = spec.get("assets")
    if assets:
        return int(spec["dim"]) * len(assets)
    return int(spec["dim"])


def flatten_challenge_embedding(ticker: str, value: Any) -> list[float]:
    """Flatten a miner embedding value to the datalog storage vector for ``ticker``."""
    spec = mantis_config.CHALLENGE_MAP.get(ticker)
    if not spec:
        raise KeyError(f"unknown ticker: {ticker}")
    dim = int(spec["dim"])
    assets = spec.get("assets") or []
    loss_func = str(spec.get("loss_func") or "")

    if ticker == "MULTIBREAKOUT" and isinstance(value, Mapping):
        flat: list[float] = []
        for asset in mantis_config.BREAKOUT_ASSETS:
            pair = value.get(asset)
            if (
                isinstance(pair, Sequence)
                and len(pair) == 2
                and all(isinstance(v, (int, float)) for v in pair)
            ):
                flat.extend([float(pair[0]), float(pair[1])])
            else:
                flat.extend([0.0, 0.0])
        return flat

    if ticker == "MULTIXSEC" and isinstance(value, Mapping):
        flat = []
        for asset in mantis_config.BREAKOUT_ASSETS:
            flat.append(_scalar_in_range(value.get(asset), low=-1.0, high=1.0))
        return flat

    if ticker == "FUNDINGXSEC" and isinstance(value, Mapping):
        flat = []
        for asset in mantis_config.FUNDING_ASSETS:
            flat.append(_scalar_in_range(value.get(asset), low=-1.0, high=1.0))
        return flat

    if ticker == "TRADEMIX" and isinstance(value, Mapping):
        flat = []
        for asset in mantis_config.TRADE_MIX_ASSETS:
            flat.append(_scalar_in_range(value.get(asset), low=-1.0, high=1.0))
        return flat

    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        vec = [float(v) for v in value]
        if loss_func == "lbfgs" and len(vec) == 17:
            return _sanitize_lbfgs_vec(vec)
        if len(vec) == dim:
            return vec
    raise ValueError(f"cannot flatten embedding for {ticker}: {type(value).__name__}")


def _scalar_in_range(value: Any, *, low: float, high: float) -> float:
    if isinstance(value, (int, float)):
        return float(max(low, min(high, float(value))))
    if isinstance(value, Sequence) and value and isinstance(value[0], (int, float)):
        return float(max(low, min(high, float(value[0]))))
    return 0.0


def _sanitize_lbfgs_vec(vec: Sequence[float]) -> list[float]:
    p = [max(1e-6, min(1.0 - 1e-6, float(v))) for v in vec[0:5]]
    total = sum(p)
    if total <= 0:
        p = [0.2] * 5
    else:
        p = [v / total for v in p]
    q = [max(1e-6, min(1.0 - 1e-6, float(v))) for v in vec[5:17]]
    if len(q) != 12:
        q = (q + [0.5] * 12)[:12]
    return p + q


def _pack_f16(values: Sequence[float]) -> bytes:
    return b"".join(struct.pack("<e", float(v)) for v in values)


def _unpack_f16(blob: bytes, count: int) -> list[float]:
    if len(blob) != count * 2:
        return []
    return [float(struct.unpack("<e", blob[i : i + 2])[0]) for i in range(0, len(blob), 2)]


def pack_embeddings(emb: Mapping[str, Sequence[float]]) -> bytes:
    if not emb:
        return b""
    hk_list = sorted(emb.keys())
    body = b"".join(_pack_f16(emb[hk]) for hk in hk_list)
    return json.dumps(hk_list).encode() + b"\x00" + body


def unpack_embeddings(blob: bytes, dim: int) -> dict[str, list[float]]:
    if not blob:
        return {}
    sep = blob.index(b"\x00")
    hk_list = json.loads(blob[:sep].decode())
    raw = blob[sep + 1 :]
    n = len(hk_list)
    if n == 0 or len(raw) != n * dim * 2:
        return {}
    out: dict[str, list[float]] = {}
    offset = 0
    row_bytes = dim * 2
    for hk in hk_list:
        out[hk] = _unpack_f16(raw[offset : offset + row_bytes], dim)
        offset += row_bytes
    return out


def ensure_datalog(path: str | Path, *, url: str | None = None, timeout: float = 1500.0) -> Path:
    """Download the public MANTIS datalog archive when missing."""
    target = Path(path)
    if target.is_file():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    source_url = url or mantis_config.DATALOG_ARCHIVE_URL
    response = requests.get(source_url, timeout=timeout, stream=True)
    if response.status_code != 200:
        raise RuntimeError(f"failed to download datalog from {source_url}: HTTP {response.status_code}")
    tmp = target.with_suffix(target.suffix + ".tmp")
    with tmp.open("wb") as handle:
        for chunk in response.iter_content(chunk_size=8192):
            if chunk:
                handle.write(chunk)
    tmp.replace(target)
    return target


def copy_datalog(source: str | Path, destination: str | Path) -> Path:
    src = Path(source)
    dst = Path(destination)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return dst


@dataclass(frozen=True)
class DatalogInfo:
    path: str
    block_count: int
    challenge_rows: dict[str, int] = field(default_factory=dict)
    hotkeys: tuple[str, ...] = ()
    sidx_range: tuple[int | None, int | None] = (None, None)

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "block_count": self.block_count,
            "challenge_rows": dict(self.challenge_rows),
            "hotkey_count": len(self.hotkeys),
            "hotkeys_sample": list(self.hotkeys[:10]),
            "sidx_min": self.sidx_range[0],
            "sidx_max": self.sidx_range[1],
        }


def inspect_datalog(path: str | Path) -> DatalogInfo:
    db_path = Path(path)
    conn = sqlite3.connect(str(db_path))
    try:
        block_count = int(conn.execute("SELECT COUNT(*) FROM blocks").fetchone()[0])
        challenge_rows: dict[str, int] = {}
        hotkeys: set[str] = set()
        sidx_min: int | None = None
        sidx_max: int | None = None
        for (ticker,) in conn.execute("SELECT DISTINCT ticker FROM challenge_data"):
            count = int(
                conn.execute(
                    "SELECT COUNT(*) FROM challenge_data WHERE ticker = ? AND embeddings != X''",
                    (ticker,),
                ).fetchone()[0]
            )
            challenge_rows[str(ticker)] = count
            for (hks_json,) in conn.execute(
                "SELECT hotkeys FROM challenge_data WHERE ticker = ? AND hotkeys != '[]'",
                (ticker,),
            ):
                for hk in json.loads(hks_json):
                    hotkeys.add(str(hk))
            bounds = conn.execute(
                "SELECT MIN(sidx), MAX(sidx) FROM challenge_data WHERE ticker = ?",
                (ticker,),
            ).fetchone()
            if bounds[0] is not None:
                lo, hi = int(bounds[0]), int(bounds[1])
                sidx_min = lo if sidx_min is None else min(sidx_min, lo)
                sidx_max = hi if sidx_max is None else max(sidx_max, hi)
        return DatalogInfo(
            path=str(db_path),
            block_count=block_count,
            challenge_rows=challenge_rows,
            hotkeys=tuple(sorted(hotkeys)),
            sidx_range=(sidx_min, sidx_max),
        )
    finally:
        conn.close()


def list_overlay_sidx(path: str | Path, *, ticker: str = "ETH", limit: int | None = None) -> list[int]:
    conn = sqlite3.connect(str(path))
    try:
        query = (
            "SELECT sidx FROM challenge_data "
            "WHERE ticker = ? AND embeddings != X'' ORDER BY sidx"
        )
        rows = [int(r[0]) for r in conn.execute(query, (ticker,))]
        if limit is not None and limit > 0:
            rows = rows[-limit:]
        return rows
    finally:
        conn.close()


def patch_hotkey_embedding(
    conn: sqlite3.Connection,
    *,
    hotkey: str,
    ticker: str,
    sidx: int,
    vector: Sequence[float],
) -> bool:
    dim = storage_dim(ticker)
    if len(vector) != dim:
        raise ValueError(f"{ticker} vector dim {len(vector)} != storage dim {dim}")
    row = conn.execute(
        "SELECT hotkeys, embeddings FROM challenge_data WHERE ticker = ? AND sidx = ?",
        (ticker, int(sidx)),
    ).fetchone()
    if row is None:
        return False
    hotkeys = json.loads(row[0]) if row[0] else []
    emb = unpack_embeddings(row[1], dim) if row[1] else {}
    emb[hotkey] = [float(v) for v in vector]
    if hotkey not in hotkeys:
        hotkeys.append(hotkey)
        hotkeys.sort()
    conn.execute(
        "UPDATE challenge_data SET hotkeys = ?, embeddings = ? WHERE ticker = ? AND sidx = ?",
        (json.dumps(hotkeys), pack_embeddings(emb), ticker, int(sidx)),
    )
    return True


EmbeddingProvider = Callable[[int], Mapping[str, Any]]


def overlay_hotkey_from_provider(
    db_path: str | Path,
    *,
    hotkey: str,
    provider: EmbeddingProvider,
    sidx_values: Sequence[int],
    tickers: Sequence[str] | None = None,
) -> dict[str, int]:
    """Inject or replace ``hotkey`` embeddings across ``sidx_values`` in a writable datalog copy."""
    selected = list(tickers or [spec["ticker"] for spec in mantis_config.CHALLENGES])
    patched: dict[str, int] = {ticker: 0 for ticker in selected}
    conn = sqlite3.connect(str(db_path))
    try:
        for sidx in sidx_values:
            embeddings = provider(int(sidx))
            for ticker in selected:
                if ticker not in embeddings:
                    continue
                vector = flatten_challenge_embedding(ticker, embeddings[ticker])
                if patch_hotkey_embedding(conn, hotkey=hotkey, ticker=ticker, sidx=int(sidx), vector=vector):
                    patched[ticker] += 1
        conn.commit()
    finally:
        conn.close()
    return patched


def create_overlay_database(
    source: str | Path,
    *,
    hotkey: str,
    provider: EmbeddingProvider,
    sidx_values: Sequence[int],
    destination: str | Path | None = None,
) -> tuple[Path, dict[str, int]]:
    if destination is None:
        tmp = tempfile.NamedTemporaryFile(
            suffix=".db",
            prefix="mantis_datalog_overlay_",
            delete=False,
        )
        tmp.close()
        destination = Path(tmp.name)
    copy_datalog(source, destination)
    patched = overlay_hotkey_from_provider(destination, hotkey=hotkey, provider=provider, sidx_values=sidx_values)
    return Path(destination), patched

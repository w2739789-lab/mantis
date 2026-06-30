from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_VALIDATOR_ROOT = Path("artifacts/mantis_validator")
MANTIS_REPO_URL = "https://github.com/Barbariandev/MANTIS.git"


@dataclass(frozen=True)
class ValidatorSalienceResult:
    general: dict[str, float]
    breakdown: dict[str, dict[str, float]]
    validator_root: str
    datalog_path: str
    max_block_number: int | None

    def hotkey_salience(self, hotkey: str) -> float:
        return float(self.general.get(hotkey, 0.0))

    def challenge_salience(self, ticker: str, hotkey: str) -> float:
        return float(self.breakdown.get(ticker, {}).get(hotkey, 0.0))

    def ranked_general(self, *, limit: int = 20) -> list[tuple[str, float]]:
        rows = sorted(self.general.items(), key=lambda kv: (-kv[1], kv[0]))
        return rows[: max(1, limit)]

    def to_dict(self) -> dict[str, Any]:
        return {
            "general": self.general,
            "breakdown": self.breakdown,
            "validator_root": self.validator_root,
            "datalog_path": self.datalog_path,
            "max_block_number": self.max_block_number,
        }


class ValidatorScoringError(RuntimeError):
    pass


def resolve_validator_root(path: str | Path | None = None) -> Path:
    raw = path or os.getenv("MANTIS_VALIDATOR_ROOT") or str(DEFAULT_VALIDATOR_ROOT)
    return Path(raw).expanduser().resolve()


def ensure_validator_source(root: str | Path | None = None, *, clone: bool = True) -> Path:
    """Ensure a local checkout of the official MANTIS validator exists."""
    validator_root = resolve_validator_root(root)
    if (validator_root / "model.py").is_file() and (validator_root / "ledger.py").is_file():
        return validator_root
    if not clone:
        raise ValidatorScoringError(
            f"MANTIS validator source not found at {validator_root}. "
            "Set MANTIS_VALIDATOR_ROOT or clone Barbariandev/MANTIS there."
        )
    validator_root.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "clone", "--depth", "1", MANTIS_REPO_URL, str(validator_root)],
        check=True,
        capture_output=True,
        text=True,
    )
    return validator_root


def _worker_script() -> str:
    return """
import json
import os
import sys

root = os.environ["MANTIS_VALIDATOR_ROOT"]
sys.path.insert(0, root)

from ledger import DataLog
from model import multi_salience

db_path = sys.argv[1]
max_block_raw = sys.argv[2]
active_raw = sys.argv[3]

max_block_number = None if max_block_raw in {"", "none", "null"} else int(max_block_raw)
active_hotkeys = None
if active_raw not in {"", "null"}:
    active_hotkeys = set(json.loads(active_raw))

training_iter = DataLog.iter_challenge_training_data(
    db_path,
    max_block_number=max_block_number,
    active_hotkeys=active_hotkeys,
)
general, breakdown = multi_salience(training_iter, return_breakdown=True)
print(json.dumps({"general": general, "breakdown": breakdown}, sort_keys=True))
"""


def run_validator_salience(
    datalog_path: str | Path,
    *,
    validator_root: str | Path | None = None,
    max_block_number: int | None = None,
    active_hotkeys: set[str] | None = None,
    clone_validator: bool = True,
    timeout_seconds: float = 3600.0,
) -> ValidatorSalienceResult:
    """Run official MANTIS ``multi_salience`` against a datalog SQLite file."""
    root = ensure_validator_source(validator_root, clone=clone_validator)
    db_path = str(Path(datalog_path).resolve())
    env = os.environ.copy()
    env["MANTIS_VALIDATOR_ROOT"] = str(root)
    env.setdefault("OMP_NUM_THREADS", "1")
    env.setdefault("MKL_NUM_THREADS", "1")
    env.setdefault("OPENBLAS_NUM_THREADS", "1")
    env.setdefault("PYTHONHASHSEED", "0")

    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            _worker_script(),
            db_path,
            "" if max_block_number is None else str(int(max_block_number)),
            "null" if active_hotkeys is None else json.dumps(sorted(active_hotkeys)),
        ],
        cwd=str(root),
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout_seconds,
        check=False,
    )
    if proc.returncode != 0:
        stderr = (proc.stderr or "").strip()
        stdout = (proc.stdout or "").strip()
        hint = (
            "Install evaluator dependencies with: pip install -e '.[eval]' "
            "(Linux recommended; validator scoring imports torch/sklearn/timelock)."
        )
        raise ValidatorScoringError(
            f"validator salience failed (exit {proc.returncode}).\n"
            f"{hint}\n"
            f"stdout:\n{stdout}\n"
            f"stderr:\n{stderr}"
        )
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise ValidatorScoringError(f"validator salience returned invalid JSON: {exc}") from exc
    return ValidatorSalienceResult(
        general={str(k): float(v) for k, v in dict(payload.get("general") or {}).items()},
        breakdown={
            str(ticker): {str(hk): float(v) for hk, v in dict(scores or {}).items()}
            for ticker, scores in dict(payload.get("breakdown") or {}).items()
        },
        validator_root=str(root),
        datalog_path=db_path,
        max_block_number=max_block_number,
    )

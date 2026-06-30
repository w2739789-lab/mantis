#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from sn123_mantis_miner.evaluation.datalog_replay import DatalogReplayConfig, run_datalog_replay_from_settings
from sn123_mantis_miner.evaluation.datalog_store import ensure_datalog, inspect_datalog
from sn123_mantis_miner.settings import Settings


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Replay official MANTIS validator salience against the public datalog."
    )
    parser.add_argument("--db", default="artifacts/datalog.db", help="path to datalog SQLite file")
    parser.add_argument("--download", action="store_true", help="download public datalog when missing")
    parser.add_argument("--hotkey", default=None, help="hotkey to evaluate (defaults to MANTIS_HOTKEY)")
    parser.add_argument(
        "--mode",
        choices=["observe", "counterfactual"],
        default="observe",
        help="observe: score existing datalog; counterfactual: overlay local model embeddings",
    )
    parser.add_argument("--model-mode", choices=["baseline", "data", "alpha"], default="data")
    parser.add_argument("--overlay-samples", type=int, default=96)
    parser.add_argument("--overlay-stride", type=int, default=1)
    parser.add_argument("--overlay-ticker", default="ETH")
    parser.add_argument("--max-block-number", type=int, default=None)
    parser.add_argument("--validator-root", default=None, help="path to Barbariandev/MANTIS checkout")
    parser.add_argument("--no-clone-validator", action="store_true")
    parser.add_argument("--inspect-only", action="store_true", help="print datalog metadata and exit")
    parser.add_argument("--out", default="artifacts/datalog_replay_report.json")
    args = parser.parse_args()

    settings = Settings.from_env()
    db_path = Path(args.db)
    if args.download:
        ensure_datalog(db_path)

    if args.inspect_only:
        if not db_path.is_file():
            print(f"ERROR: datalog not found at {db_path}; pass --download", file=sys.stderr)
            return 1
        print(json.dumps(inspect_datalog(db_path).to_dict(), indent=2, sort_keys=True))
        return 0

    hotkey = args.hotkey or settings.hotkey
    if not hotkey:
        print("ERROR: provide --hotkey or set MANTIS_HOTKEY", file=sys.stderr)
        return 1

    report = run_datalog_replay_from_settings(
        settings,
        DatalogReplayConfig(
            datalog_path=db_path,
            hotkey=hotkey,
            mode=args.mode,
            overlay_samples=max(1, args.overlay_samples),
            overlay_stride=max(1, args.overlay_stride),
            overlay_ticker=args.overlay_ticker,
            model_mode=args.model_mode,
            max_block_number=args.max_block_number,
            validator_root=Path(args.validator_root) if args.validator_root else None,
            download_if_missing=args.download,
            clone_validator=not args.no_clone_validator,
        ),
    )
    report.write_json(args.out)
    print(json.dumps(report.to_dict(), indent=2, sort_keys=True))
    return 0 if report.ok else 2


if __name__ == "__main__":
    raise SystemExit(main())

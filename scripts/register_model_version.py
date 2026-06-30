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

from sn123_mantis_miner.evaluation.registry import ModelRegistry
from sn123_mantis_miner.evaluation.runner import BacktestReport


def main() -> int:
    parser = argparse.ArgumentParser(description="Register a local model/backtest version in the Stage 8 registry.")
    parser.add_argument("--registry", default="artifacts/model_registry.json")
    parser.add_argument("--version-id", required=True)
    parser.add_argument("--name", default="stage8-model")
    parser.add_argument("--description", default="")
    parser.add_argument("--code-ref", default="")
    parser.add_argument("--report", default=None)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    report = BacktestReport.from_json(args.report) if args.report else None
    version = ModelRegistry(args.registry).register(
        version_id=args.version_id,
        name=args.name,
        description=args.description,
        code_ref=args.code_ref,
        report=report,
        report_path=args.report,
        overwrite=args.overwrite,
    )
    print(json.dumps(version.to_dict(), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

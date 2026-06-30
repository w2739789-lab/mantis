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

from sn123_mantis_miner.deployment.rehearsal import run_deployment_rehearsal
from sn123_mantis_miner.settings import Settings


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the Stage 11 VPS production rehearsal.")
    parser.add_argument("--out", default="artifacts/stage11_rehearsal_report.json")
    parser.add_argument("--public-r2", action="store_true", help="Fetch and validate the committed public R2 object.")
    parser.add_argument("--skip-data-coverage", action="store_true")
    parser.add_argument("--skip-data-worker-health", action="store_true")
    parser.add_argument("--feature-diagnostics", action="store_true")
    parser.add_argument("--skip-alpha-preview", action="store_true")
    parser.add_argument("--as-of-ms", type=int, default=None)
    args = parser.parse_args()

    settings = Settings.from_env()
    report = run_deployment_rehearsal(
        settings,
        output_path=args.out,
        include_public_r2=args.public_r2,
        include_data_coverage=not args.skip_data_coverage,
        include_data_worker_health=not args.skip_data_worker_health,
        include_alpha_preview=not args.skip_alpha_preview,
        include_feature_diagnostics=args.feature_diagnostics,
        as_of_ms=args.as_of_ms,
    )
    print(json.dumps(report.to_dict(), indent=2, sort_keys=True, default=str))
    return 0 if report.ok else 2


if __name__ == "__main__":
    raise SystemExit(main())

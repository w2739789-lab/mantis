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
    parser = argparse.ArgumentParser(description="Run one guarded live R2 upload after Stage 11 preflight checks.")
    parser.add_argument("--confirm-hotkey", required=True, help="Must exactly equal MANTIS_HOTKEY.")
    parser.add_argument("--out", default="artifacts/controlled_live_upload_report.json")
    parser.add_argument("--public-r2", action="store_true", default=True)
    parser.add_argument("--feature-diagnostics", action="store_true")
    args = parser.parse_args()

    settings = Settings.from_env()
    report = run_deployment_rehearsal(
        settings,
        output_path=args.out,
        include_public_r2=args.public_r2,
        include_data_coverage=True,
        include_data_worker_health=True,
        include_alpha_preview=True,
        include_feature_diagnostics=args.feature_diagnostics,
        controlled_live_upload=True,
        confirm_hotkey=args.confirm_hotkey,
    )
    print(json.dumps(report.to_dict(), indent=2, sort_keys=True, default=str))
    return 0 if report.ok and report.controlled_live_uploaded else 2


if __name__ == "__main__":
    raise SystemExit(main())

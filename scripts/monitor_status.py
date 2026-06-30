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

from sn123_mantis_miner.ops.operational_status import (
    build_operational_status,
    summarize_operational_status,
    write_operational_status,
)
from sn123_mantis_miner.settings import Settings


def main() -> int:
    parser = argparse.ArgumentParser(description="Show combined MANTIS miner operational status.")
    parser.add_argument("--json", action="store_true", help="print JSON report")
    parser.add_argument("--text", action="store_true", help="print human-readable summary")
    parser.add_argument("--write", action="store_true", help="write artifacts/operational_status.json")
    parser.add_argument("--tail-log-lines", type=int, default=3)
    args = parser.parse_args()

    settings = Settings.from_env()
    report = build_operational_status(settings, tail_log_lines=max(0, args.tail_log_lines))
    if args.write:
        write_operational_status(settings, report)

    if args.json or (not args.text and not args.write):
        print(json.dumps(report, indent=2, sort_keys=True, default=str))
    if args.text:
        print(summarize_operational_status(report))

    return 0 if report.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())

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

from sn123_mantis_miner.deployment.env_check import build_env_check_report, summarize_report
from sn123_mantis_miner.settings import Settings


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 11 production .env/VPS readiness check.")
    parser.add_argument("--live", action="store_true", help="Require live R2 upload credentials and boto3.")
    parser.add_argument("--require-data-cache", action="store_true", help="Require SQLite cache file and freshness when using data models.")
    parser.add_argument("--require-alpha-gate", action="store_true")
    parser.add_argument("--skip-deps", action="store_true")
    parser.add_argument("--check-dns", action="store_true")
    parser.add_argument("--text", action="store_true", help="Print human-readable text instead of JSON.")
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    settings = Settings.from_env()
    report = build_env_check_report(
        settings,
        require_live=args.live,
        require_data_cache=args.require_data_cache,
        require_fresh_cache=args.require_data_cache and settings.use_data_models,
        require_alpha_gate=args.require_alpha_gate,
        check_optional_dependencies=not args.skip_deps,
        check_network_dns=args.check_dns,
    )
    if args.text:
        output = summarize_report(report)
    else:
        output = json.dumps(report.to_dict(), indent=2, sort_keys=True)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(output + "\n", encoding="utf-8")
    print(output)
    return 0 if report.ok else 2


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from sn123_mantis_miner.live_loop import print_result, run_once
from sn123_mantis_miner.settings import Settings


def main() -> int:
    parser = argparse.ArgumentParser(description="Run one hardened MANTIS payload cycle.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="write encrypted JSON locally")
    mode.add_argument("--live", action="store_true", help="upload encrypted JSON to R2")
    parser.add_argument("--out", default=None, help="dry-run output path")
    args = parser.parse_args()

    settings = Settings.from_env()
    if args.dry_run:
        settings = replace(settings, dry_run=True)
    if args.live:
        settings = replace(settings, dry_run=False)
    if args.out:
        settings = replace(settings, encrypted_payload_out=Path(args.out))

    result = run_once(settings)
    print_result(result)
    return 0 if result.ok else 2


if __name__ == "__main__":
    raise SystemExit(main())

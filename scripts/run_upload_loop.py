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

from sn123_mantis_miner.live_loop import run_loop
from sn123_mantis_miner.settings import Settings


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the Stage 10 encrypted payload upload loop.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--live", action="store_true")
    parser.add_argument("--alpha-models", action="store_true")
    parser.add_argument("--no-alpha-models", action="store_true")
    parser.add_argument("--alpha-lanes", default=None)
    parser.add_argument("--require-alpha-gate", action="store_true")
    parser.add_argument("--cycle-seconds", type=float, default=None)
    parser.add_argument("--max-cycles", type=int, default=None)
    args = parser.parse_args()

    settings = Settings.from_env()
    if args.dry_run:
        settings = replace(settings, dry_run=True)
    if args.live:
        settings = replace(settings, dry_run=False)
    if args.alpha_models:
        settings = replace(settings, use_alpha_models=True)
    if args.no_alpha_models:
        settings = replace(settings, use_alpha_models=False)
    if args.alpha_lanes:
        settings = replace(settings, alpha_enabled_lanes=args.alpha_lanes)
    if args.require_alpha_gate:
        settings = replace(settings, alpha_require_gate=True)
    if args.cycle_seconds is not None:
        settings = replace(settings, cycle_seconds=args.cycle_seconds)
    if args.max_cycles is not None:
        settings = replace(settings, max_cycles=args.max_cycles)
    return run_loop(settings)


if __name__ == "__main__":
    raise SystemExit(main())

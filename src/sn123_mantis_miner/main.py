from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path

from sn123_mantis_miner.live_loop import print_result, run_loop, run_once
from sn123_mantis_miner.settings import Settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Subnet123 MANTIS Stage 10 production-safe payload loop")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="run one cycle and exit")
    mode.add_argument("--loop", action="store_true", help="run repeated cycles")
    live = parser.add_mutually_exclusive_group()
    live.add_argument("--dry-run", action="store_true", help="write encrypted JSON locally")
    live.add_argument("--live", action="store_true", help="upload encrypted JSON to R2")
    parser.add_argument("--out", type=Path, help="dry-run encrypted payload output path")
    data_mode = parser.add_mutually_exclusive_group()
    data_mode.add_argument("--data-models", action="store_true", help="use Stage 6 causal-cache data-driven models")
    data_mode.add_argument("--fallback-baseline", action="store_true", help="use Stage 4 data-independent fallback baseline")
    alpha_mode = parser.add_mutually_exclusive_group()
    alpha_mode.add_argument("--alpha-models", action="store_true", help="enable Stage 9/10 alpha mode subject to gate settings")
    alpha_mode.add_argument("--no-alpha-models", action="store_true", help="force data/baseline mode even if env enables alpha")
    parser.add_argument("--alpha-lanes", help="comma-separated alpha lanes/tickers to request, e.g. FUNDINGXSEC,LBFGS")
    parser.add_argument("--require-alpha-gate", action="store_true", help="require a valid alpha gate file before alpha activates")
    parser.add_argument("--cycle-seconds", type=float, help="loop cadence in seconds")
    parser.add_argument("--max-cycles", type=int, help="stop loop after N cycles")
    args = parser.parse_args(argv)

    try:
        settings = Settings.from_env()
        if args.dry_run:
            settings = replace(settings, dry_run=True)
        if args.live:
            settings = replace(settings, dry_run=False)
        if args.out:
            settings = replace(settings, encrypted_payload_out=args.out)
        if args.data_models:
            settings = replace(settings, use_data_models=True)
        if args.fallback_baseline:
            settings = replace(settings, use_data_models=False)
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

        if args.loop:
            return run_loop(settings)
        result = run_once(settings)
        print_result(result)
        return 0 if result.ok else 2
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

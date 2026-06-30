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

from sn123_mantis_miner.ops.alpha_gate import resolve_alpha_gate
from sn123_mantis_miner.settings import Settings


def main() -> int:
    parser = argparse.ArgumentParser(description="Preview which alpha lanes the live miner would activate.")
    parser.add_argument("--load-env", action="store_true")
    parser.add_argument("--enabled-lanes", default=None)
    parser.add_argument("--require-gate", action="store_true")
    parser.add_argument("--gate", default=None)
    parser.add_argument("--use-alpha", action="store_true")
    args = parser.parse_args()
    settings = Settings.from_env(load_dotenv_file=args.load_env)
    status = resolve_alpha_gate(
        use_alpha_models=args.use_alpha or settings.use_alpha_models,
        enabled_lanes=args.enabled_lanes if args.enabled_lanes is not None else settings.alpha_enabled_lanes,
        require_gate=args.require_gate or settings.alpha_require_gate,
        gate_path=args.gate or settings.alpha_gate_path,
        max_gate_age_seconds=settings.alpha_gate_max_age_seconds,
    )
    print(json.dumps(status.to_dict(), indent=2, sort_keys=True))
    return 0 if status.allowed else 2


if __name__ == "__main__":
    raise SystemExit(main())

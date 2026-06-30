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
    parser = argparse.ArgumentParser(description="Generate a validated encrypted MANTIS V2 payload locally.")
    parser.add_argument("--out", default="artifacts/encrypted_payload.json")
    parser.add_argument("--cycle-id", type=int, help="optional deterministic cycle id for baseline embeddings")
    args = parser.parse_args()

    settings = replace(Settings.from_env(), dry_run=True, encrypted_payload_out=Path(args.out))
    result = run_once(settings, cycle_id=args.cycle_id)
    print_result(result)
    return 0 if result.ok else 2


if __name__ == "__main__":
    raise SystemExit(main())

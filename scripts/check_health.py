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

from sn123_mantis_miner.ops.heartbeat import heartbeat_status
from sn123_mantis_miner.settings import Settings


def main() -> int:
    parser = argparse.ArgumentParser(description="Check the local MANTIS miner heartbeat file.")
    parser.add_argument("--heartbeat", default=None, help="heartbeat JSON path")
    parser.add_argument("--max-age-seconds", type=float, default=None)
    args = parser.parse_args()

    settings = Settings.from_env()
    path = Path(args.heartbeat) if args.heartbeat else settings.heartbeat_path
    max_age = args.max_age_seconds if args.max_age_seconds is not None else settings.heartbeat_max_age_seconds
    status = heartbeat_status(path, max_age_seconds=max_age)
    print(json.dumps(status, indent=2, default=str))
    return 0 if status["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Write a deny gate so production alpha safely falls back to data baseline.")
    parser.add_argument("--out", default="artifacts/alpha_deployment_gate.json")
    parser.add_argument("--reason", default="manual rollback")
    args = parser.parse_args()
    payload = {
        "ok": False,
        "approved": False,
        "promoted": False,
        "approved_lanes": [],
        "approved_tickers": [],
        "created_at_ms": int(time.time() * 1000),
        "reason": args.reason,
    }
    path = Path(args.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

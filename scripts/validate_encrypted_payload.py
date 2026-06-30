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

from sn123_mantis_miner.payload.v2_schema import validate_v2_payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate an encrypted MANTIS V2 JSON payload file.")
    parser.add_argument("input", help="encrypted payload JSON path")
    parser.add_argument("--hotkey", default=None)
    parser.add_argument("--owner-pk-hex", default=None)
    args = parser.parse_args()

    payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
    result = validate_v2_payload(
        payload,
        expected_hotkey=args.hotkey,
        expected_owner_pk_hex=args.owner_pk_hex,
    )
    print(json.dumps({"ok": result.ok, "errors": result.errors, "warnings": result.warnings}, indent=2))
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

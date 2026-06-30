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

from sn123_mantis_miner.payload.upload_r2 import extract_r2_object_key, validate_r2_public_url
from sn123_mantis_miner.settings import Settings


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate the MANTIS R2 commit URL shape before on-chain commit.")
    parser.add_argument("--url", default=None)
    parser.add_argument("--hotkey", default=None)
    args = parser.parse_args()
    settings = Settings.from_env()
    url = args.url or settings.r2_public_url or ""
    hotkey = args.hotkey or settings.require_hotkey()
    try:
        validate_r2_public_url(url, hotkey)
        payload = {"ok": True, "public_url": url, "object_key": extract_r2_object_key(url)}
        print(json.dumps(payload, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "public_url": url, "error": str(exc)}, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

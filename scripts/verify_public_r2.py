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

from sn123_mantis_miner.ops.public_r2_verify import verify_public_r2_payload
from sn123_mantis_miner.settings import Settings


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch and validate the public R2 MANTIS V2 payload.")
    parser.add_argument("--url", default=None, help="R2 public URL; defaults to MANTIS_R2_PUBLIC_URL")
    parser.add_argument("--hotkey", default=None, help="expected hotkey; defaults to MANTIS_HOTKEY")
    parser.add_argument("--timeout", type=float, default=None)
    args = parser.parse_args()

    settings = Settings.from_env()
    result = verify_public_r2_payload(
        args.url or settings.r2_public_url or "",
        expected_hotkey=args.hotkey or settings.require_hotkey(),
        expected_owner_pk_hex=settings.owner_hpke_public_key_hex,
        timeout_seconds=args.timeout if args.timeout is not None else settings.public_verify_timeout_seconds,
        max_payload_bytes=settings.max_payload_bytes,
    )
    print(json.dumps(result.to_dict(), indent=2))
    return 0 if result.ok else 2


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from sn123_mantis_miner.models.engine import summarize_embeddings
from sn123_mantis_miner.payload.assemble import build_baseline_embeddings_dict
from sn123_mantis_miner.payload.validate import validate_embeddings


def main() -> int:
    parser = argparse.ArgumentParser(description="Preview Stage 4 data-independent baseline signals.")
    parser.add_argument("--cycle-id", type=int, default=None)
    parser.add_argument("--amplitude", type=float, default=0.12)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    embeddings = build_baseline_embeddings_dict(cycle_id=args.cycle_id, amplitude=args.amplitude)
    result = validate_embeddings(embeddings)
    summary = [asdict(item) for item in summarize_embeddings(embeddings)]
    payload = {
        "ok": result.ok,
        "errors": result.errors,
        "warnings": result.warnings,
        "challenge_count": len(embeddings),
        "summary": summary,
        "embeddings": embeddings,
    }
    text = json.dumps(payload, indent=2, sort_keys=True)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
        print(json.dumps({"ok": result.ok, "out": str(args.out), "challenge_count": len(embeddings)}, indent=2))
    else:
        print(text)
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

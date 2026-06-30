#!/usr/bin/env python3
"""Append missing keys from .env.example into .env without overwriting existing values."""
from __future__ import annotations

import argparse
import re
from pathlib import Path

_ENV_LINE = re.compile(r"^([A-Z][A-Z0-9_]+)=(.*)$")


def _parse_keys(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        match = _ENV_LINE.match(line.strip())
        if match:
            values[match.group(1)] = match.group(2)
    return values


def merge_env(example_path: Path, env_path: Path, *, dry_run: bool = False) -> list[str]:
    example = _parse_keys(example_path)
    existing = _parse_keys(env_path)
    missing = [key for key in sorted(example) if key not in existing]
    if not missing:
        return []

    lines = ["", "# Added by scripts/merge_env_from_example.py"]
    for key in missing:
        lines.append(f"{key}={example[key]}")
    block = "\n".join(lines) + "\n"

    if not dry_run:
        env_path.parent.mkdir(parents=True, exist_ok=True)
        if env_path.exists():
            env_path.write_text(env_path.read_text(encoding="utf-8").rstrip() + block, encoding="utf-8")
        else:
            env_path.write_text(example_path.read_text(encoding="utf-8"), encoding="utf-8")
    return missing


def main() -> int:
    parser = argparse.ArgumentParser(description="Merge missing keys from .env.example into .env")
    parser.add_argument("--example", type=Path, default=Path(".env.example"))
    parser.add_argument("--env", type=Path, default=Path(".env"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    missing = merge_env(args.example, args.env, dry_run=args.dry_run)
    if missing:
        action = "would add" if args.dry_run else "added"
        print(f"{action} {len(missing)} key(s): {', '.join(missing)}")
    else:
        print("no missing keys")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

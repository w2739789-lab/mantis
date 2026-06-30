#!/usr/bin/env python3
"""Apply Linux production defaults to .env and remove deprecated keys."""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.merge_env_from_example import merge_env
from sn123_mantis_miner.deployment.platform import is_linux_vps_target, recommended_linux_prod_env

_ENV_LINE = re.compile(r"^([A-Z][A-Z0-9_]+)=(.*)$")
_DEPRECATED_KEYS = frozenset(
    {
        "MANTIS_DOCKER_ENCRYPT",
        "MANTIS_DOCKER_ENCRYPT_IMAGE",
        "MANTIS_DOCKER_ENCRYPT_TIMEOUT_SECONDS",
    }
)


def _parse_keys(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        match = _ENV_LINE.match(line.strip())
        if match:
            values[match.group(1)] = match.group(2)
    return values


def upsert_env_keys(env_path: Path, updates: dict[str, str]) -> list[str]:
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    changed: list[str] = []
    for key, value in updates.items():
        pattern = re.compile(rf"^{re.escape(key)}=")
        replaced = False
        for idx, line in enumerate(lines):
            if pattern.match(line.strip()):
                if line.strip() != f"{key}={value}":
                    lines[idx] = f"{key}={value}"
                    changed.append(key)
                replaced = True
                break
        if not replaced:
            lines.append(f"{key}={value}")
            changed.append(key)
    env_path.parent.mkdir(parents=True, exist_ok=True)
    env_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return changed


def remove_deprecated_env_keys(env_path: Path) -> list[str]:
    if not env_path.exists():
        return []
    removed: list[str] = []
    kept: list[str] = []
    for line in env_path.read_text(encoding="utf-8").splitlines():
        match = _ENV_LINE.match(line.strip())
        if match and match.group(1) in _DEPRECATED_KEYS:
            removed.append(match.group(1))
            continue
        kept.append(line)
    if removed:
        env_path.write_text("\n".join(kept).rstrip() + "\n", encoding="utf-8")
    return removed


def configure_linux_env(
    env_path: Path,
    *,
    example_path: Path | None = None,
    force: bool = False,
) -> dict[str, object]:
    example = example_path or (ROOT / ".env.example")

    if not env_path.exists() and example.exists():
        env_path.write_text(example.read_text(encoding="utf-8"), encoding="utf-8")

    merged = merge_env(example, env_path) if example.exists() else []
    removed = remove_deprecated_env_keys(env_path)

    updates: dict[str, str] = {}
    platform = "skipped"
    if force or is_linux_vps_target():
        updates = dict(recommended_linux_prod_env())
        platform = "linux"

    changed = upsert_env_keys(env_path, updates) if updates else []
    return {"platform": platform, "merged": merged, "updated": changed, "removed": removed}


def main() -> int:
    parser = argparse.ArgumentParser(description="Configure .env for Linux production mining.")
    parser.add_argument("--env", type=Path, default=Path(".env"))
    parser.add_argument("--example", type=Path, default=Path(".env.example"))
    parser.add_argument("--force", action="store_true", help="Apply Linux production overrides on any host.")
    args = parser.parse_args()

    result = configure_linux_env(args.env, example_path=args.example, force=args.force)
    if result["merged"]:
        print(f"merged {len(result['merged'])} key(s) from {args.example}")
    if result["removed"]:
        print(f"removed deprecated key(s): {', '.join(result['removed'])}")
    if result["updated"]:
        print(f"configured for {result['platform']}: {', '.join(result['updated'])}")
    elif result["platform"] != "skipped":
        print(f"no production overrides needed for {result['platform']}")
    else:
        print("skipped Linux production overrides (not on Linux amd64; use --force)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

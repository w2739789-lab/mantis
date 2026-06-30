from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.merge_env_from_example import merge_env


def test_merge_env_appends_only_missing_keys(tmp_path: Path) -> None:
    example = tmp_path / ".env.example"
    env = tmp_path / ".env"
    example.write_text(
        "MANTIS_HOTKEY=example\nMANTIS_CACHE_FRESHNESS_CHECK=true\nMANTIS_CACHE_FRESHNESS_FAIL_HARD=true\n",
        encoding="utf-8",
    )
    env.write_text("MANTIS_HOTKEY=live\n", encoding="utf-8")

    missing = merge_env(example, env)

    assert missing == ["MANTIS_CACHE_FRESHNESS_CHECK", "MANTIS_CACHE_FRESHNESS_FAIL_HARD"]
    text = env.read_text(encoding="utf-8")
    assert "MANTIS_HOTKEY=live" in text
    assert "MANTIS_CACHE_FRESHNESS_CHECK=true" in text
    assert "MANTIS_CACHE_FRESHNESS_FAIL_HARD=true" in text

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.configure_linux_env import configure_linux_env, remove_deprecated_env_keys, upsert_env_keys
from sn123_mantis_miner.deployment.platform import recommended_linux_prod_env


def test_upsert_env_keys_replaces_existing(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(
        "MANTIS_HOTKEY=abc\nMANTIS_CACHE_FRESHNESS_FAIL_HARD=false\n",
        encoding="utf-8",
    )
    changed = upsert_env_keys(env, {"MANTIS_CACHE_FRESHNESS_FAIL_HARD": "true"})
    assert changed == ["MANTIS_CACHE_FRESHNESS_FAIL_HARD"]
    text = env.read_text(encoding="utf-8")
    assert "MANTIS_CACHE_FRESHNESS_FAIL_HARD=true" in text
    assert "MANTIS_HOTKEY=abc" in text


def test_remove_deprecated_env_keys(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(
        "MANTIS_HOTKEY=abc\nMANTIS_DOCKER_ENCRYPT=auto\nMANTIS_DOCKER_ENCRYPT_IMAGE=python:3.10-slim\n",
        encoding="utf-8",
    )
    removed = remove_deprecated_env_keys(env)
    text = env.read_text(encoding="utf-8")
    assert removed == ["MANTIS_DOCKER_ENCRYPT", "MANTIS_DOCKER_ENCRYPT_IMAGE"]
    assert "MANTIS_DOCKER_ENCRYPT" not in text
    assert "MANTIS_HOTKEY=abc" in text


def test_configure_linux_prod_overrides_freshness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("scripts.configure_linux_env.is_linux_vps_target", lambda: True)
    example = tmp_path / ".env.example"
    env = tmp_path / ".env"
    example.write_text(
        "\n".join(
            [
                "MANTIS_HOTKEY=hk",
                "MANTIS_CACHE_FRESHNESS_FAIL_HARD=false",
                "MANTIS_CACHE_FRESHNESS_CHECK_IN_DRY_RUN=true",
                "MANTIS_DOCKER_ENCRYPT=auto",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    env.write_text(example.read_text(encoding="utf-8"), encoding="utf-8")
    result = configure_linux_env(env, example_path=example, force=True)
    text = env.read_text(encoding="utf-8")
    assert result["platform"] == "linux"
    assert "MANTIS_CACHE_FRESHNESS_FAIL_HARD=true" in text
    assert "MANTIS_CACHE_FRESHNESS_CHECK_IN_DRY_RUN=false" in text
    assert "MANTIS_LOG_CONSOLE=false" in text
    assert "MANTIS_DOCKER_ENCRYPT" not in text
    assert result["removed"] == ["MANTIS_DOCKER_ENCRYPT"]


def test_recommended_linux_prod_env_values() -> None:
    env = recommended_linux_prod_env()
    assert env["MANTIS_CACHE_FRESHNESS_FAIL_HARD"] == "true"
    assert env["MANTIS_LOG_CONSOLE"] == "false"

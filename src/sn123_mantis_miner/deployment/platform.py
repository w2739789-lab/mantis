from __future__ import annotations

import platform
import sys


def is_linux() -> bool:
    return sys.platform.startswith("linux")


def is_linux_vps_target() -> bool:
    """True on typical Ubuntu/Debian amd64 VPS hosts used for production mining."""
    if not is_linux():
        return False
    machine = platform.machine().lower()
    return machine in {"x86_64", "amd64"}


def recommended_python_version() -> tuple[int, int]:
    return (3, 10)


def python_version_ok(version: tuple[int, int, int] | None = None) -> bool:
    major, minor = recommended_python_version()
    if version is None:
        version = sys.version_info[:3]
    return (version[0], version[1]) >= (major, minor)


def recommended_pip_extras() -> str:
    return "live,linux,dev"


def recommended_linux_prod_env() -> dict[str, str]:
    return {
        "MANTIS_CACHE_FRESHNESS_FAIL_HARD": "true",
        "MANTIS_CACHE_FRESHNESS_CHECK_IN_DRY_RUN": "false",
        "MANTIS_LOG_CONSOLE": "false",
    }

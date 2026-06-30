from __future__ import annotations

import importlib

from sn123_mantis_miner.payload.encrypt_types import EncryptionDependencyError, GenerateV2Callable


def native_generate_v2_available() -> bool:
    try:
        importlib.import_module("timelock")
        mod = importlib.import_module("sn123_mantis_miner.mantis_public.generate_and_encrypt")
        getattr(mod, "generate_v2")
        return True
    except Exception:
        return False


def encryption_backend_name() -> str:
    return "native" if native_generate_v2_available() else "unavailable"


def resolve_generate_v2_generator() -> GenerateV2Callable:
    """Return native timelock encryption (required on Linux amd64 production hosts)."""
    if native_generate_v2_available():
        mod = importlib.import_module("sn123_mantis_miner.mantis_public.generate_and_encrypt")
        return getattr(mod, "generate_v2")

    raise EncryptionDependencyError(
        "Native timelock encryption is unavailable. "
        "Deploy on Ubuntu 22.04 amd64 and install dependencies with: "
        "pip install -e '.[live,linux,dev]'."
    )

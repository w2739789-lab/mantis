from __future__ import annotations

from typing import Any, Callable, Dict, Optional

GenerateV2Callable = Callable[[str, int, str, Optional[str], list[Any]], Dict[str, Any]]


class EncryptionDependencyError(RuntimeError):
    pass

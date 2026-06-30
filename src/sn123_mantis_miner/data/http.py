from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Mapping


class HttpJsonError(RuntimeError):
    pass


@dataclass(frozen=True)
class HttpJsonClient:
    """Small dependency-free JSON HTTP client with retry/backoff.

    Tests can inject a custom transport; production uses urllib so the feed
    worker has no hard dependency beyond the Python standard library.
    """

    base_url: str
    timeout_seconds: float = 10.0
    attempts: int = 3
    backoff_seconds: float = 1.0
    user_agent: str = "sn123-mantis-miner/0.7"
    sleeper: Callable[[float], None] = time.sleep
    transport: Callable[[str, float, Mapping[str, str]], bytes] | None = None

    def get_json(self, path: str, params: Mapping[str, object | None] | None = None) -> Any:
        query = {k: v for k, v in (params or {}).items() if v is not None}
        encoded = urllib.parse.urlencode(query)
        url = self.base_url.rstrip("/") + "/" + path.lstrip("/")
        if encoded:
            url += "?" + encoded
        headers = {"User-Agent": self.user_agent, "Accept": "application/json"}
        last_error: Exception | None = None
        attempts = max(1, int(self.attempts))
        for idx in range(attempts):
            try:
                if self.transport is not None:
                    body = self.transport(url, self.timeout_seconds, headers)
                else:
                    request = urllib.request.Request(url, headers=headers, method="GET")
                    with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:  # nosec B310 - public API client
                        body = response.read()
                return json.loads(body.decode("utf-8"))
            except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError, OSError) as exc:
                last_error = exc
                if idx < attempts - 1:
                    self.sleeper(max(0.0, self.backoff_seconds) * (2 ** idx))
        raise HttpJsonError(f"GET {url} failed after {attempts} attempts: {last_error}")

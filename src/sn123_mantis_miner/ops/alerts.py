from __future__ import annotations

import json
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping


@dataclass(frozen=True)
class AlertConfig:
    webhook_url: str | None = None
    file_path: Path | None = None
    enabled: bool = True
    timeout_seconds: float = 5.0


class AlertManager:
    """Minimal alert fanout: JSON-lines file plus optional generic webhook."""

    def __init__(self, config: AlertConfig) -> None:
        self.config = config

    def send(
        self,
        *,
        severity: str,
        title: str,
        message: str,
        fields: Mapping[str, Any] | None = None,
    ) -> None:
        if not self.config.enabled:
            return
        payload = {
            "ts": time.time(),
            "severity": severity,
            "title": title,
            "message": message,
            "fields": dict(fields or {}),
        }
        if self.config.file_path is not None:
            self._write_file(payload)
        if self.config.webhook_url:
            self._send_webhook(payload)

    def _write_file(self, payload: Mapping[str, Any]) -> None:
        path = Path(self.config.file_path)  # type: ignore[arg-type]
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n")

    def _send_webhook(self, payload: Mapping[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self.config.webhook_url or "",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.config.timeout_seconds) as resp:  # noqa: S310 - user-configured webhook
                if int(getattr(resp, "status", 200)) >= 400:
                    raise RuntimeError(f"webhook returned HTTP {resp.status}")
        except Exception:
            # Alerting must never crash the miner loop.
            return

from __future__ import annotations

import logging
from typing import Literal

from sn123_mantis_miner.ops.logging_setup import setup_logging
from sn123_mantis_miner.settings import Settings

ComponentName = Literal["miner", "data_worker"]


def log_file_for_component(settings: Settings, component: ComponentName) -> str:
    if component == "data_worker":
        return settings.log_file_data_worker
    return settings.log_file_miner


def setup_component_logging(settings: Settings, *, component: ComponentName) -> logging.Logger:
    """Configure rotating JSON/text logs for a long-running MANTIS component."""
    logger_name = "sn123_mantis_miner.data_worker" if component == "data_worker" else "sn123_mantis_miner"
    setup_logging(
        log_dir=settings.log_dir,
        level=settings.log_level,
        json_logs=settings.json_logs,
        console=settings.log_console,
        file_name=log_file_for_component(settings, component),
        max_bytes=settings.log_max_bytes,
        backup_count=settings.log_backup_count,
    )
    return logging.getLogger(logger_name)

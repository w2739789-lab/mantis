#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from sn123_mantis_miner.data.feed_worker import DataFeedConfig, DataFeedWorker
from sn123_mantis_miner.data.binance import BinancePublicClient
from sn123_mantis_miner.data.cache import CausalDataCache
from sn123_mantis_miner.data.symbols import ExchangeSymbolMapper
from sn123_mantis_miner.ops.component_logging import setup_component_logging
from sn123_mantis_miner.ops.heartbeat import HeartbeatSnapshot, write_heartbeat
from sn123_mantis_miner.ops.logging_setup import log_event
from sn123_mantis_miner.ops.operational_status import write_operational_status
from sn123_mantis_miner.settings import Settings


def run_once(settings: Settings, *, logger: logging.Logger) -> dict[str, object]:
    with CausalDataCache(settings.data_cache_path) as cache:
        worker = DataFeedWorker(
            cache=cache,
            client=BinancePublicClient.from_settings(settings),
            mapper=ExchangeSymbolMapper.from_env(),
            config=DataFeedConfig.from_settings(settings),
        )
        report = worker.update_once()
        details = report.to_dict()
        write_heartbeat(
            settings.data_worker_heartbeat_path,
            HeartbeatSnapshot(
                ok=report.ok,
                mode="data-worker",
                cycle_id=None,
                status="ok" if report.ok else "error",
                uploaded=False,
                public_verified=False,
                warnings=list(report.warnings),
                errors=list(report.errors),
                details=details,
            ),
        )
        write_operational_status(settings)
        log_event(
            logger,
            "INFO" if report.ok else "ERROR",
            "data_worker_cycle_complete",
            **details,
        )
        return details


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the Stage 7 data-feed worker loop.")
    parser.add_argument("--once", action="store_true", help="run one update and exit")
    parser.add_argument("--interval-seconds", type=float, help="loop cadence")
    parser.add_argument("--max-cycles", type=int, help="stop after N cycles")
    args = parser.parse_args()

    settings = Settings.from_env()
    if args.interval_seconds is not None:
        settings = replace(settings, data_feed_interval_seconds=args.interval_seconds)
    if args.max_cycles is not None:
        settings = replace(settings, data_feed_max_cycles=args.max_cycles)

    logger = setup_component_logging(settings, component="data_worker")

    count = 0
    exit_code = 0
    while True:
        started = time.monotonic()
        try:
            details = run_once(settings, logger=logger)
            print(json.dumps(details, indent=2, default=str), flush=True)
        except Exception as exc:
            exit_code = 1
            payload = {"ok": False, "error": str(exc)}
            write_heartbeat(
                settings.data_worker_heartbeat_path,
                HeartbeatSnapshot(
                    ok=False,
                    mode="data-worker",
                    cycle_id=None,
                    status="exception",
                    errors=[str(exc)],
                    details=payload,
                ),
            )
            write_operational_status(settings)
            log_event(
                logger,
                "ERROR",
                "data_worker_cycle_exception",
                errors=[str(exc)],
                exc_type=type(exc).__name__,
            )
            print(json.dumps(payload, indent=2), flush=True)
        count += 1
        limit = settings.data_feed_max_cycles
        if args.once or (limit is not None and count >= limit):
            return exit_code
        sleep_for = max(0.0, settings.data_feed_interval_seconds - (time.monotonic() - started))
        time.sleep(sleep_for)


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from sn123_mantis_miner.evaluation.research_backlog import build_research_backlog
from sn123_mantis_miner.settings import Settings


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate a prioritized lane-by-lane research backlog.")
    parser.add_argument("--out", default="artifacts/research_backlog.json")
    parser.add_argument("--observe-report", default="artifacts/datalog_replay_report.json")
    parser.add_argument("--data-cf-report", default="artifacts/datalog_replay_data.json")
    parser.add_argument("--alpha-cf-report", default="artifacts/datalog_replay_alpha.json")
    parser.add_argument("--text", action="store_true")
    args = parser.parse_args()

    settings = Settings.from_env()
    report = build_research_backlog(
        hotkey=settings.hotkey or None,
        cache_path=settings.data_cache_path,
        data_worker_heartbeat_path=settings.data_worker_heartbeat_path,
        alpha_gate_path=settings.alpha_gate_path,
        datalog_replay_path=Path(args.observe_report),
        data_replay_path=Path(args.data_cf_report),
        alpha_replay_path=Path(args.alpha_cf_report),
    )
    report.write_json(args.out)

    if args.text:
        print(f"hotkey={report.hotkey}")
        print(f"cache={report.cache_row_counts} data_worker_ok={report.data_worker_ok}")
        print("blockers:")
        for blocker in report.blockers:
            print(f"  - {blocker}")
        print("lanes:")
        for item in report.items:
            delta = ""
            if item.counterfactual_delta is not None:
                delta = f" delta={item.counterfactual_delta:+.6f}"
            print(
                f"  {item.priority} #{item.rank:02d} {item.ticker:16} "
                f"{item.emission_share_pct:5.1f}% status={item.status}{delta}"
            )
    else:
        print(json.dumps(report.to_dict(), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

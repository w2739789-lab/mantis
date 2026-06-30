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

from sn123_mantis_miner.evaluation.competitive_readiness import build_competitive_readiness_report
from sn123_mantis_miner.evaluation.lane_promotion import evaluate_lane_promotions, LanePromotionRules
from sn123_mantis_miner.evaluation.runner import BacktestConfig, BacktestReport, run_backtest
from sn123_mantis_miner.settings import Settings


def _load_backtest(path: Path | None) -> BacktestReport | None:
    if path is None or not path.is_file():
        return None
    return BacktestReport.from_json(path)


def main() -> int:
    parser = argparse.ArgumentParser(description="Score competitive readiness for SN123 MANTIS mining.")
    parser.add_argument("--out", default="artifacts/competitive_readiness.json")
    parser.add_argument("--data-backtest", default="artifacts/backtests/data_baseline.json")
    parser.add_argument("--alpha-backtest", default="artifacts/backtests/alpha_candidate.json")
    parser.add_argument("--observe-report", default="artifacts/datalog_replay_report.json")
    parser.add_argument("--data-cf-report", default="artifacts/datalog_replay_data.json")
    parser.add_argument("--alpha-cf-report", default="artifacts/datalog_replay_alpha.json")
    parser.add_argument("--run-backtests", action="store_true", help="Run local causal backtests before scoring.")
    parser.add_argument("--min-score", type=int, default=70)
    parser.add_argument("--text", action="store_true")
    args = parser.parse_args()

    settings = Settings.from_env()
    data_path = Path(args.data_backtest)
    alpha_path = Path(args.alpha_backtest)

    if args.run_backtests:
        data_path.parent.mkdir(parents=True, exist_ok=True)
        data_report = run_backtest(
            BacktestConfig(
                cache_path=settings.data_cache_path,
                model_mode="data",
                model_name="stage6_data_baseline",
                model_version="competitive-data",
            )
        )
        data_report.write_json(data_path)
        alpha_report = run_backtest(
            BacktestConfig(
                cache_path=settings.data_cache_path,
                model_mode="alpha",
                model_name="stage9_alpha",
                model_version="competitive-alpha",
                market_lookback=240,
                funding_lookback=48,
            )
        )
        alpha_report.write_json(alpha_path)
    else:
        data_report = _load_backtest(data_path)
        alpha_report = _load_backtest(alpha_path)

    alpha_promotion = None
    if data_report is not None and alpha_report is not None:
        alpha_promotion = evaluate_lane_promotions(
            alpha_report,
            baseline=data_report,
            rules=LanePromotionRules(min_samples_per_ticker=4, min_lane_delta=-0.005, min_ticker_delta=-0.020),
        )

    report = build_competitive_readiness_report(
        settings,
        data_backtest=data_report,
        alpha_backtest=alpha_report,
        alpha_promotion=alpha_promotion,
        observe_replay_path=Path(args.observe_report),
        data_replay_path=Path(args.data_cf_report),
        alpha_replay_path=Path(args.alpha_cf_report),
        min_competitive_score=args.min_score,
    )
    report.write_json(args.out)

    payload = report.to_dict()
    if args.text:
        print(f"score={report.score} competitive={report.competitive} ok={report.ok}")
        for blocker in report.blockers:
            print(f"BLOCKER: {blocker}")
        for rec in report.recommendations:
            print(f"RECOMMENDATION: {rec}")
    else:
        print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if report.competitive else 2


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Mapping

from sn123_mantis_miner.mantis_public import config
from sn123_mantis_miner.models.binary import BinaryBaselineModel
from sn123_mantis_miner.models.common import BaselineContext, std
from sn123_mantis_miner.models.funding_xsec import FundingXsecBaselineModel
from sn123_mantis_miner.models.hitfirst import HitFirstBaselineModel
from sn123_mantis_miner.models.lbfgs import LbfgsBaselineModel
from sn123_mantis_miner.models.multibreakout import MultiBreakoutBaselineModel
from sn123_mantis_miner.models.trade_mix import TradeMixBaselineModel
from sn123_mantis_miner.models.xsec_rank import XsecRankBaselineModel


@dataclass(frozen=True)
class SignalSummary:
    ticker: str
    scalar_count: int
    min_value: float
    max_value: float
    mean_value: float
    std_value: float


class BaselineSignalEngine:
    """Stage 4 all-challenge baseline model router.

    This engine deliberately contains one model module per challenge family.  The
    live submitter calls this one router, while future Stages can replace any
    family module with a real causal data model independently.
    """

    def __init__(self, context: BaselineContext) -> None:
        self.context = context
        self.binary = BinaryBaselineModel(context)
        self.hitfirst = HitFirstBaselineModel(context)
        self.lbfgs = LbfgsBaselineModel(context)
        self.breakout = MultiBreakoutBaselineModel(context)
        self.xsec = XsecRankBaselineModel(context)
        self.funding = FundingXsecBaselineModel(context)
        self.trade_mix = TradeMixBaselineModel(context)

    @classmethod
    def for_cycle(cls, *, cycle_id: int | None = None, amplitude: float = 0.12) -> "BaselineSignalEngine":
        if cycle_id is None:
            cycle_id = int(time.time() // 60)
        if not (0.0 < amplitude <= 0.75):
            raise ValueError("amplitude must be in (0, 0.75]")
        return cls(BaselineContext(cycle_id=cycle_id, amplitude=amplitude))

    def predict_challenge(self, spec: Mapping[str, Any]) -> Any:
        ticker = str(spec["ticker"])
        loss_func = str(spec.get("loss_func", ""))
        assets = list(spec.get("assets") or [])

        if loss_func == "binary":
            return self.binary.predict(ticker)
        if loss_func == "hitfirst":
            return self.hitfirst.predict(ticker)
        if loss_func == "lbfgs":
            return self.lbfgs.predict(ticker)
        if loss_func == "range_breakout_multi":
            return self.breakout.predict(ticker, assets)
        if loss_func == "xsec_rank":
            return self.xsec.predict(ticker, assets)
        if loss_func == "funding_xsec":
            return self.funding.predict(ticker, assets)
        if loss_func == "trade_mix":
            return self.trade_mix.predict(ticker, assets)
        raise ValueError(f"Unsupported challenge loss_func={loss_func!r} for ticker={ticker}")

    def predict_all(self) -> dict[str, Any]:
        return {spec["ticker"]: self.predict_challenge(spec) for spec in config.CHALLENGES}


def flatten_numeric_values(value: Any) -> list[float]:
    values: list[float] = []

    def walk(obj: Any) -> None:
        if isinstance(obj, Mapping):
            for key in sorted(obj.keys()):
                walk(obj[key])
        elif isinstance(obj, (list, tuple)):
            for item in obj:
                walk(item)
        else:
            values.append(float(obj))

    walk(value)
    return values


def summarize_embeddings(embeddings: Mapping[str, Any]) -> list[SignalSummary]:
    summaries: list[SignalSummary] = []
    for spec in config.CHALLENGES:
        ticker = spec["ticker"]
        vals = flatten_numeric_values(embeddings[ticker])
        summaries.append(
            SignalSummary(
                ticker=ticker,
                scalar_count=len(vals),
                min_value=min(vals),
                max_value=max(vals),
                mean_value=sum(vals) / len(vals),
                std_value=std(vals),
            )
        )
    return summaries

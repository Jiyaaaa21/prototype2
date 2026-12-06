"""
Action log: did a logged plan's goal come out better than the "as things are" path?

A plan is logged at a clock month with its changes and one goal KPI (all four tracked KPIs are higher-is-better).
At any later clock month the twin compares what actually happened, as known then, with the projection made when the
plan was logged. Fixed rule, judged on the average over the months with a settled actual (at most six):
  * worked        average actual above the average upper end of the "as things are" range;
  * other_way     average actual below the average lower end of that range;
  * no_effect     inside the range;
  * too_early     fewer than MIN_MONTHS settled months so far;
  * not_started   the clock is not past the month the plan was logged.
This compares outcome with plan; in a replay of history it does not show that the plan caused the outcome.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from src.twin import feed
from src.twin.ledger import TRACKED

MIN_MONTHS = 3
UNITS = {t.key: t for t in TRACKED}


def settled_through(clock: str, kpi: str) -> str:
    """The last month whose `kpi` value is settled at clock month `clock`."""
    now = feed.window_end(clock)
    if pd.Period(clock, "M") > pd.Period(now, "M"):
        return now
    return str(pd.Period(now, "M") - UNITS[kpi].settle)


def actuals(view: pd.DataFrame, months: list[str], clock: str, kpi: str) -> list[float | None]:
    last = pd.Period(settled_through(clock, kpi), "M")
    v = view.set_index("month")
    out = []
    for m in months:
        ok = pd.Period(m, "M") <= last and m in v.index and not pd.isna(v.at[m, kpi])
        out.append(float(v.at[m, kpi]) if ok else None)
    return out


@dataclass(frozen=True)
class Verdict:
    kind: str                     # worked | no_effect | other_way | too_early | not_started
    months: int                   # months with a settled actual
    actual: float | None          # their average
    low: float | None             # average "as things are" range over the same months
    high: float | None


def verdict(actual: list[float | None], low: np.ndarray, high: np.ndarray, started: bool) -> Verdict:
    if not started:
        return Verdict("not_started", 0, None, None, None)
    idx = [i for i, a in enumerate(actual) if a is not None]
    if len(idx) < MIN_MONTHS:
        return Verdict("too_early", len(idx), None, None, None)
    a = float(np.mean([actual[i] for i in idx]))
    lo, hi = float(np.mean(low[idx])), float(np.mean(high[idx]))
    kind = "worked" if a > hi else "other_way" if a < lo else "no_effect"
    return Verdict(kind, len(idx), a, lo, hi)

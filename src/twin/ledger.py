"""
Prediction-vs-actual tracker.

Every month the twin syncs, it makes one forecast per tracked KPI, and scores the forecast it made the month
before. Forecasts come from src.predict.outlook (the backtested "same as last month" / "average of last three" /
"recent trend" methods, with a likely range taken from past misses), fed only with what the twin knew at the time.

Settling. Orders and net sales of a month are known when the month ends. Delivery and review KPIs are not: about
62% of a month's orders are delivered in that month and 98.5% by the end of the next one. So these two are
forecast and scored one month later (SETTLE_MONTHS = 1). Either way, a forecast made at as-of A is scored at A + 1,
against the value as the twin knew it then.

Drift rule (fixed, like the health rules): a KPI is flagged when its actual value fell outside the likely range in
the two latest scored months in a row.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from src.predict.outlook import outlook
from src.twin.feed import OPERATING_START, RELIABLE_END

LEDGER_VERSION = "ledger-1.0"
MIN_HISTORY = 6          # months before the first backtest forecast; with 3 backtests the first prediction needs 9 months
RECENT = 6               # scored months the trust figures look back over
DRIFT_RUN = 2            # misses outside the range in a row that raise an alert
RANGE_TESTS = 8          # recent backtest misses the likely range is built from
CAPS = {"ratio": 1.0, "score": 5.0}


@dataclass(frozen=True)
class Tracked:
    key: str
    name: str
    unit: str            # "count" | "BRL" | "ratio" | "score"
    settle: int          # months after the month ends before its value is settled
    miss_kind: str       # "relative" (share of the actual) | "absolute" (points)


TRACKED = (
    Tracked("orders", "Orders", "count", 0, "relative"),
    Tracked("net_gmv", "Net sales", "BRL", 0, "relative"),
    Tracked("on_time_rate", "On-time delivery", "ratio", 1, "absolute"),
    Tracked("satisfaction", "Customer satisfaction", "score", 1, "absolute"),
)


@dataclass
class Prediction:
    kpi: str
    made_at: str         # the as-of month when the forecast was made
    month: str           # the month forecast
    forecast: float
    low: float
    high: float
    method: str
    actual: float | None = None
    scored_at: str | None = None

    @property
    def scored(self) -> bool:
        return self.actual is not None

    @property
    def side(self) -> str | None:
        """'above' / 'below' the range, 'inside', or None while not scored."""
        if self.actual is None:
            return None
        if self.actual > self.high + 1e-12:
            return "above"
        if self.actual < self.low - 1e-12:
            return "below"
        return "inside"


def _months(a: str, b: str) -> list[str]:
    return [str(p) for p in pd.period_range(a, b, freq="M")] if pd.Period(a, "M") <= pd.Period(b, "M") else []


def _series(view: pd.DataFrame, key: str, last: str) -> tuple[list[str], list[float]]:
    """Monthly values from OPERATING_START to `last`, as one as-of view knew them. Stops at the first missing month."""
    v = view.set_index("month")
    months, values = [], []
    for m in _months(OPERATING_START, last):
        x = v[key].get(m) if m in v.index else None
        if x is None or pd.isna(x):
            break
        months.append(m)
        values.append(float(x))
    return months, values


def likely_range(t: Tracked, o) -> tuple[float, float]:
    """
    The range from the chosen method's last RANGE_TESTS backtest misses, so it follows the business as it changes
    (the 2017 growth phase stops widening 2018's ranges). It always contains the forecast itself, and rates stay
    inside their possible values.
    """
    rel = [b.actual / b.forecasts[o.method] - 1 for b in o.tests[-RANGE_TESTS:]]
    low, high = o.forecast * (1 + min(min(rel), 0.0)), o.forecast * (1 + max(max(rel), 0.0))
    cap = CAPS.get(t.unit)
    return (max(low, 0.0), min(high, cap) if cap is not None else high)


def build_ledger(views: dict[str, pd.DataFrame]) -> list[Prediction]:
    """
    views: as-of month -> that month's KPIEngine.monthly() frame, built from feed.known_at(data, as_of).
    Returns every prediction made over the clock, scored where the next view exists.
    """
    order = sorted(views, key=lambda m: pd.Period(m, "M"))
    out: list[Prediction] = []
    for a in order:
        nxt = str(pd.Period(a, "M") + 1)
        for t in TRACKED:
            last = str(pd.Period(a, "M") - t.settle)
            target = str(pd.Period(last, "M") + 1)
            if pd.Period(target, "M") > pd.Period(RELIABLE_END, "M"):
                continue
            months, values = _series(views[a], t.key, last)
            if not months or months[-1] != last:
                continue
            o = outlook(months, values, MIN_HISTORY)
            if o.forecast is None:
                continue
            low, high = likely_range(t, o)
            p = Prediction(t.key, a, target, o.forecast, low, high, o.method)
            if nxt in views:
                row = views[nxt].set_index("month")
                if target in row.index and not pd.isna(row.at[target, t.key]):
                    p.actual, p.scored_at = float(row.at[target, t.key]), nxt
            out.append(p)
    return out


def miss(t: Tracked, p: Prediction) -> float | None:
    if p.actual is None:
        return None
    return (p.actual - p.forecast) / p.forecast if t.miss_kind == "relative" else p.actual - p.forecast


def at(ledger: list[Prediction], as_of: str) -> list[Prediction]:
    """The record as the twin saw it at `as_of`: forecasts made by then, scored only if scored by then."""
    a = pd.Period(as_of, "M")
    seen = []
    for p in ledger:
        if pd.Period(p.made_at, "M") > a:
            continue
        q = Prediction(**{k: v for k, v in asdict(p).items()})
        if q.scored_at is not None and pd.Period(q.scored_at, "M") > a:
            q.actual, q.scored_at = None, None
        seen.append(q)
    return seen


@dataclass
class KpiTrack:
    kpi: Tracked
    scored: list[Prediction]
    pending: Prediction | None
    typical_miss: float | None      # mean absolute miss over the last RECENT scored months (share or points)
    in_range: int
    recent: int
    alert: list[Prediction] | None  # the run of misses that raised the alert, oldest first


def summarise(seen: list[Prediction]) -> list[KpiTrack]:
    tracks = []
    for t in TRACKED:
        mine = sorted((p for p in seen if p.kpi == t.key), key=lambda p: pd.Period(p.month, "M"))
        scored = [p for p in mine if p.scored]
        pending = next((p for p in reversed(mine) if not p.scored), None)
        last = scored[-RECENT:]
        typical = float(np.mean([abs(miss(t, p)) for p in last])) if last else None
        tail = scored[-DRIFT_RUN:]
        alert = tail if len(tail) == DRIFT_RUN and all(p.side in ("above", "below") for p in tail) else None
        tracks.append(KpiTrack(t, scored, pending, typical, sum(p.side == "inside" for p in last), len(last), alert))
    return tracks

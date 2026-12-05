"""
Where to act on late deliveries.

For the latest RECENT_MONTHS months, each route (seller state to customer state) or seller is compared with the typical late
rate of ALL delivered orders in the same months. A group counts only if the low end of its 95% range is above that typical
rate, so luck cannot put a group on the list. Its EXCESS is the number of late orders beyond what the typical rate would
give for the same number of orders. That is the most a fix could remove, so it is the honest ceiling.

How much of the excess a fix removes is not in the data. The owner states it; the result is a scenario, not a forecast.
"""
from __future__ import annotations

import pandas as pd

from src.predict.late import wilson

ACTIONS_VERSION = "actions-1.0"
RECENT_MONTHS = 3
MIN_ORDERS = 30            # a group needs this many delivered orders in the recent months
TOP = 10


def recent(frame: pd.DataFrame, months: int = RECENT_MONTHS) -> pd.DataFrame:
    return frame[frame["month"] > frame["month"].max() - months]


def rank_excess(recent_frame: pd.DataFrame, full_frame: pd.DataFrame, key_recent: pd.Series, key_full: pd.Series,
                typical: float, min_orders: int = MIN_ORDERS, top: int = TOP) -> dict:
    """
    Groups clearly above `typical`, largest excess first. Returns the top rows and, over ALL such groups, how many there are
    and their total excess. `full_frame` supplies each group's late rate over the whole period, for context only.
    """
    whole = full_frame.groupby(key_full)["late"].agg(["size", "sum"])
    rows, eligible = [], 0
    for k, g in recent_frame.groupby(key_recent):
        n = len(g)
        if n < min_orders:
            continue
        eligible += 1
        late = int(g["late"].sum())
        lo, hi = wilson(late, n)
        if not lo > typical:
            continue
        w = whole.loc[k] if k in whole.index else None
        rows.append({"key": str(k), "orders": n, "late": late, "rate": late / n, "low": lo, "high": hi,
                     "excess": late - n * typical,
                     "whole_orders": int(w["size"]) if w is not None else 0,
                     "whole_rate": float(w["sum"] / w["size"]) if w is not None and w["size"] else None})
    rows.sort(key=lambda r: (-r["excess"], -r["rate"], r["key"]))
    return {"rows": rows[:top], "clear_count": len(rows), "eligible": eligible, "total_excess": sum(r["excess"] for r in rows)}


def scenario(result: dict, share: float) -> dict:
    """If a fix removes `share` of a group's excess: orders avoided by fixing the top 1, 2, ... groups (cumulative)."""
    if not 0 < share <= 1:
        raise ValueError("share must be above 0 and at most 1")
    steps, cum = [], 0.0
    for i, r in enumerate(result["rows"], 1):
        avoided = share * r["excess"]
        cum += avoided
        steps.append({"rank": i, "key": r["key"], "avoided": avoided, "cumulative": cum})
    return {"steps": steps, "all": share * result["total_excess"]}

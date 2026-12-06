"""
Self-calibration: what the twin re-learns from the data at every clock month, using only what was known then.

Learned (re-measured each month):
  * average review stars in each lateness band (on time, 1-3, 3-7, more than 7 days late) - all reviewed deliveries;
  * share of deliveries that arrive late - the latest PROFILE_MONTHS settled months;
  * share of first-time customers who buy again within 180 days - every first order with a full follow-up;
  * delivery charge as a share of item price, and items per order - the latest 3 months;
  * share of on-time deliveries with a low review (product and seller quality) - the latest PROFILE_MONTHS settled months.
Set (cannot be learned from Olist): how strongly customers react to price, and how quickly they respond.

Shift rule (fixed): a learned value has shifted when it lies more than SHIFT_SD standard deviations from the mean of
its previous SHIFT_WINDOW monthly values, and at least MIN_SHIFT (relative) away from it.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from src.analysis import quality as qa
from src.analysis.drivers import DELAY_BUCKETS, build_order_frame, repeat_cohort
from src.twin import feed
from src.twin.operations import RepeatFacts, band_scores, delivered_orders, repeat_facts

PROFILE_MONTHS = 6
RATIO_MONTHS = 3
SHIFT_WINDOW = 6
SHIFT_SD = 3.0
MIN_SHIFT = 0.02

LEARNED = (
    ("stars_on_time", "Stars when on time", "score"),
    ("stars_late_1_3", "Stars, 1-3 days late", "score"),
    ("stars_late_3_7", "Stars, 3-7 days late", "score"),
    ("stars_late_7", "Stars, 7+ days late", "score"),
    ("late_share", "Late deliveries", "ratio"),
    ("repeat_rate", "Repeat buyers (180 days)", "ratio"),
    ("freight_ratio", "Delivery charge vs price", "ratio"),
    ("items_per_order", "Items per order", "number"),
    ("issue_rate", "Low reviews, on-time orders", "ratio"),
)
assert len(DELAY_BUCKETS) == 4


@dataclass
class Calibration:
    """Everything learned at one clock month. `recent` and `facts` feed the forward simulation directly."""
    as_of: str
    now: str
    band: np.ndarray
    recent: pd.DataFrame          # delivered orders of the latest settled months
    facts: RepeatFacts
    repeat_rate: float | None
    late_share: float
    freight_ratio: float
    lines_per_order: float
    first_share: float
    quality: pd.DataFrame         # reviewed deliveries of the latest settled months (analysis.quality)
    issue_rate: float
    months: list[str]             # the latest settled months, newest first

    def values(self) -> dict[str, float | None]:
        return {"stars_on_time": float(self.band[0]), "stars_late_1_3": float(self.band[1]),
                "stars_late_3_7": float(self.band[2]), "stars_late_7": float(self.band[3]),
                "late_share": self.late_share, "repeat_rate": self.repeat_rate,
                "freight_ratio": self.freight_ratio, "items_per_order": self.lines_per_order,
                "issue_rate": self.issue_rate}


def calibrate(data: dict, as_of: str) -> Calibration:
    """Learn every parameter from what was known at the end of `as_of`."""
    known = feed.known_at(data, as_of)
    now = feed.window_end(as_of)
    last_settled = now if pd.Period(as_of, "M") > pd.Period(now, "M") else str(pd.Period(now, "M") - 1)
    recent_months = [str(pd.Period(last_settled, "M") - k) for k in range(PROFILE_MONTHS)]
    dlv = delivered_orders(known)
    in_window = dlv[(dlv["month"] >= feed.OPERATING_START) & (dlv["month"] <= now)]
    recent = dlv[dlv["month"].isin(recent_months)].reset_index(drop=True)
    frame = build_order_frame(known["orders"], known["items"], known["reviews"], known["customers"])
    window = (feed.OPERATING_START, now)
    cohort = repeat_cohort(frame, window)
    o = known["orders"].assign(month=pd.to_datetime(known["orders"]["order_purchase_timestamp"]).dt.to_period("M").astype(str))
    it = known["items"].merge(o[["order_id", "month"]], on="order_id")
    it3 = it[it["month"].isin([str(pd.Period(now, "M") - k) for k in range(RATIO_MONTHS)])]
    q = qa.quality_frame(known, recent_months).reset_index(drop=True)
    f6 = frame[frame["month"].astype(str).isin([str(pd.Period(now, "M") - k) for k in range(PROFILE_MONTHS)])]
    return Calibration(
        as_of=as_of, now=now, band=band_scores(in_window), recent=recent, facts=repeat_facts(frame, window),
        repeat_rate=float(cohort["repeat"].mean()) if len(cohort) else None,
        late_share=float((recent["delay_days"] > 0).mean()) if len(recent) else 0.0,
        freight_ratio=float(it3["freight_value"].sum() / it3["price"].sum()),
        lines_per_order=float(len(it3) / it3["order_id"].nunique()),
        first_share=float((f6["order_idx"] == 0).mean()) if len(f6) else 1.0,
        quality=q, issue_rate=qa.issue_rate(q, recent_months), months=recent_months,
    )


def shifted(history: list[float], value: float | None) -> bool:
    """The fixed shift rule, applied to a value and the monthly values before it (oldest first)."""
    prev = [v for v in history[-SHIFT_WINDOW:] if v is not None]
    if value is None or len(prev) < SHIFT_WINDOW:
        return False
    mean, sd = float(np.mean(prev)), float(np.std(prev, ddof=1))
    gap = abs(value - mean)
    return gap > SHIFT_SD * sd and gap > MIN_SHIFT * abs(mean)


def series(cals: dict[str, Calibration]) -> dict[str, list[tuple[str, float | None, bool]]]:
    """Per learned parameter: (month, value, shifted) for every clock month, oldest first."""
    months = sorted(cals, key=lambda m: pd.Period(m, "M"))
    out = {}
    for key, _, _ in LEARNED:
        vals, rows = [], []
        for m in months:
            v = cals[m].values()[key]
            rows.append((m, v, shifted(vals, v)))
            vals.append(v)
        out[key] = rows
    return out

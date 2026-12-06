"""
Operations chain: delivery speed -> on-time delivery -> satisfaction -> repeat purchase -> orders.

Delivery -> satisfaction is measured on Olist. Each delivered order's lateness falls in one of the driver
analysis bands (on time, 1-3, 3-7, more than 7 days late), and each band has a measured average review score
(on time about 4.3, more than 7 days late about 1.7). "Deliver X days faster" moves every real delivered order
X days earlier (never earlier than the day after purchase), re-bands it, and moves its review score by the
difference between its new and old band averages. Nothing is invented: the orders, their dates, their scores
and the band averages are all Olist's.

Satisfaction -> repeat purchase -> orders is NOT measurable on Olist (about 3% of customers come back within 180
days, and late vs on-time first deliveries show no distinguishable gap). So that link is a stated setting:
  * measured    no effect (the Olist result, and the default);
  * olist       Olist's own point estimate: a late first delivery goes with 12% fewer repeat customers
                (2.8% vs 3.2%), not statistically distinguishable from zero;
  * literature  Amorim, Eng-Larsson and Rooderkerk (2025, Journal of Retailing): a failed fulfilment delays the
                next order by 7.22% on average, i.e. about 6.7% fewer repeat purchases (1 / 1.0722 - 1).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from src.analysis.drivers import DELAY_BUCKETS, repeat_cohort

FOLLOW_UP_MONTHS = 6                         # the 180-day repeat window, spread evenly over the next six months
LITERATURE = 1 / 1.0722 - 1                  # Amorim et al. (2025): next order delayed by 7.22%
LINK_LABELS = {
    "measured": "No effect (measured on your data)",
    "olist": "Your data's point estimate (not significant)",
    "literature": "Published research (Amorim et al. 2025)",
}


def _band(delay: np.ndarray) -> np.ndarray:
    """Index of the lateness band (0 = on time ... 3 = more than 7 days late), same edges as the driver analysis."""
    edges = [b[1] for b in DELAY_BUCKETS[:-1]]                # 0, 3, 7
    return np.searchsorted(np.asarray(edges, float), delay, side="left")


def delivered_orders(data: dict) -> pd.DataFrame:
    """Delivered orders with both dates: purchase month, days to deliver, days past the estimate, review score."""
    o = data["orders"]
    o = o[(o["order_status"] == "delivered") & o["order_delivered_customer_date"].notna()
          & o["order_estimated_delivery_date"].notna()].copy()
    bought = pd.to_datetime(o["order_purchase_timestamp"])
    got = pd.to_datetime(o["order_delivered_customer_date"])
    due = pd.to_datetime(o["order_estimated_delivery_date"])
    o["month"] = bought.dt.to_period("M").astype(str)
    o["delivery_days"] = (got - bought).dt.total_seconds() / 86400
    o["delay_days"] = (got - due).dt.total_seconds() / 86400
    score = data["reviews"].groupby("order_id")["review_score"].mean()
    o["score"] = o["order_id"].map(score)
    return o[["order_id", "customer_id", "month", "delivery_days", "delay_days", "score"]].reset_index(drop=True)


def band_scores(orders: pd.DataFrame) -> np.ndarray:
    """Average review score per lateness band, from the reviewed delivered orders given."""
    r = orders.dropna(subset=["score"])
    b = _band(r["delay_days"].to_numpy())
    out = np.array([r["score"].to_numpy()[b == i].mean() if (b == i).any() else np.nan for i in range(len(DELAY_BUCKETS))])
    # a band with no reviewed orders takes its neighbour's score, so a shift into it is never undefined
    for i in range(len(out)):
        if np.isnan(out[i]):
            out[i] = out[i - 1] if i > 0 else np.nanmax(out)
    return out


@dataclass(frozen=True)
class FasterResult:
    days: float
    on_time_base: float
    on_time_new: float
    satisfaction_shift: float     # change in the average review score
    late_share_base: float
    late_share_new: float


def deliver_faster(orders: pd.DataFrame, days: float, scores: np.ndarray) -> FasterResult:
    """Move every delivery `days` earlier (not before the day after purchase); re-band; shift review scores."""
    d = orders["delay_days"].to_numpy()
    took = orders["delivery_days"].to_numpy()
    saved = np.clip(np.minimum(days, took - 1.0), 0.0, None)
    d_new = d - saved
    old_b, new_b = _band(d), _band(d_new)
    rated = orders["score"].notna().to_numpy()
    shift = float((scores[new_b[rated]] - scores[old_b[rated]]).mean()) if rated.any() else 0.0
    return FasterResult(days, float((d <= 0).mean()), float((d_new <= 0).mean()), shift,
                        float((d > 0).mean()), float((d_new > 0).mean()))


@dataclass(frozen=True)
class RepeatFacts:
    repeat_rate_on_time: float    # share of first-time customers with an on-time first delivery who buy again in 180 days
    olist_effect: float           # relative gap for a late first delivery (Olist point estimate)


def repeat_facts(frame: pd.DataFrame, window) -> RepeatFacts:
    """frame: src.analysis.drivers.build_order_frame of the known data."""
    c = repeat_cohort(frame, window)
    late = c["delay_days"] > 0
    if (~late).sum() == 0 or late.sum() == 0:            # too early in the clock for a 180-day follow-up
        return RepeatFacts(float(c["repeat"].mean()) if len(c) else 0.0, 0.0)
    on, off = float(c.loc[~late, "repeat"].mean()), float(c.loc[late, "repeat"].mean())
    return RepeatFacts(on, off / on - 1 if on > 0 else 0.0)


def link_effect(link: str, facts: RepeatFacts) -> float:
    """Relative change in repeat purchase for a customer whose delivery was late."""
    if link == "measured":
        return 0.0
    if link == "olist":
        return min(facts.olist_effect, 0.0)
    if link == "literature":
        return LITERATURE
    raise ValueError(f"Unknown repeat link {link!r}.")


def extra_repeat_orders(first_orders: np.ndarray, late_cut: float, facts: RepeatFacts, effect: float) -> np.ndarray:
    """
    Repeat orders gained when `late_cut` (share points) fewer first orders arrive late.
    Each customer moved from late to on time buys again at the on-time rate instead of (1 + effect) times it;
    the gain is spread evenly over the next FOLLOW_UP_MONTHS months. Months past the horizon are dropped.
    """
    gained = first_orders * late_cut * facts.repeat_rate_on_time * (-effect)
    out = np.zeros(len(first_orders))
    for t, g in enumerate(gained):
        for k in range(1, FOLLOW_UP_MONTHS + 1):
            if t + k < len(out):
                out[t + k] += g / FOLLOW_UP_MONTHS
    return out

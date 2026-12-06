"""
Simulated live feed: what the business knew at the end of a given month.

Olist is a finished historical dataset, so the twin replays it as if it arrived month by month. At an
"as of" month A the twin may only use what had happened by the last moment of A:

  * orders placed up to the end of A;
  * delivery, carrier hand-over and approval dates only if they fall on or before the end of A. An order
    marked "delivered" whose delivery came later is shown as "shipped" (still on its way) at A;
  * reviews written up to the end of A;
  * items, payments and customers of the orders that exist at A.

Product, seller and category tables are reference data and are passed through unchanged. Olist records no
cancellation date, so a cancellation is taken as known from the month the order was placed.
"""
from __future__ import annotations

import pandas as pd

from src.data_governance import schema as sc

OPERATING_START = sc.RELIABLE_WINDOW_START      # first month the twin learns from
RELIABLE_END = sc.RELIABLE_WINDOW_END           # last month with full volume
CLOCK_START = "2017-06"                         # first clock stop: six months in, so the 3-vs-3 month comparison exists
LATEST = "latest"

_LATER_DATES = ("order_approved_at", "order_delivered_carrier_date", "order_delivered_customer_date")


def cutoff(as_of: str) -> pd.Timestamp:
    """The last moment of the as-of month."""
    return pd.Period(as_of, "M").end_time


def data_end(data: dict) -> str:
    """The last month with any order: the twin's 'now' when the clock is set to latest."""
    return str(pd.to_datetime(data["orders"]["order_purchase_timestamp"]).max().to_period("M"))


def known_at(data: dict, as_of: str) -> dict:
    """A copy of the data holding only what was known at the end of `as_of`. The input is never changed."""
    end = cutoff(as_of)
    orders = data["orders"]
    o = orders[pd.to_datetime(orders["order_purchase_timestamp"]) <= end].copy()
    delivered_later = pd.Series(False, index=o.index)
    for col in _LATER_DATES:
        if col in o.columns:
            later = pd.to_datetime(o[col]) > end
            if col == "order_delivered_customer_date":
                delivered_later = later
            o.loc[later, col] = None
    o.loc[delivered_later & (o["order_status"] == "delivered"), "order_status"] = "shipped"

    ids = set(o["order_id"])
    out = dict(data)
    out["orders"] = o
    for key in ("items", "payments"):
        if key in data:
            out[key] = data[key][data[key]["order_id"].isin(ids)].copy()
    if "reviews" in data:
        r = data["reviews"]
        out["reviews"] = r[r["order_id"].isin(ids) & (pd.to_datetime(r["review_creation_date"]) <= end)].copy()
    if "customers" in data:
        out["customers"] = data["customers"][data["customers"]["customer_id"].isin(set(o["customer_id"]))].copy()
    return out


def window_end(as_of: str) -> str:
    """The KPI window ends at the as-of month, or at the last full-volume month if the clock is past it."""
    return min(pd.Period(as_of, "M"), pd.Period(RELIABLE_END, "M")).strftime("%Y-%m")


def clock_stops(data: dict) -> list[str]:
    """Clock positions: every month from CLOCK_START to the last full-volume month, then 'latest' (everything known)."""
    months = [str(p) for p in pd.period_range(CLOCK_START, RELIABLE_END, freq="M")]
    return months + [LATEST]


def resolve(as_of: str | None, data: dict) -> str:
    """'latest' or None -> the data's last month; anything else is returned as a month string."""
    return data_end(data) if as_of in (None, LATEST) else str(pd.Period(as_of, "M"))


def month_inflow(data: dict, month: str) -> dict:
    """What arrived during one month: orders placed, deliveries completed and reviews written."""
    p = pd.Period(month, "M")
    in_month = lambda s: pd.to_datetime(s).dt.to_period("M") == p
    o = data["orders"]
    return {"orders": int(in_month(o["order_purchase_timestamp"]).sum()),
            "deliveries": int(in_month(o["order_delivered_customer_date"]).sum()),
            "reviews": int(in_month(data["reviews"]["review_creation_date"]).sum())}

"""Late-delivery summary used by the insight and action rules."""
from __future__ import annotations

import pandas as pd

from src.data_governance import schema as sc

LATE_DAYS = 3.0          # "late" here means delivered more than this many days after the estimate
MIN_SELLER_ORDERS = 30   # sellers need this many delivered orders for a late rate to be meaningful
TOP_SELLERS = 10


def _span(text: str) -> tuple[pd.Period, pd.Period]:
    a, b = text.split(" to ")
    return pd.Period(a, "M"), pd.Period(b, "M")


def lateness_summary(frame: pd.DataFrame, items: pd.DataFrame, current: str, previous: str, window=None,
                     late_days: float = LATE_DAYS, min_orders: int = MIN_SELLER_ORDERS, top_n: int = TOP_SELLERS) -> dict:
    """
    Share of delivered orders delivered more than `late_days` late, in the current and previous
    periods, and how concentrated such orders are among sellers over the reliable window.
    `frame` comes from src.analysis.drivers.build_order_frame.
    """
    w = frame[frame["delivered"] & frame["delay_days"].notna()]

    def share(span: str) -> dict:
        a, b = _span(span)
        g = w[(w["month"] >= a) & (w["month"] <= b)]
        late = int((g["delay_days"] > late_days).sum())
        return {"period": span, "delivered": int(len(g)), "late": late, "share": late / len(g) if len(g) else None}

    wa, wb = (pd.Period(x, "M") for x in (window or (sc.RELIABLE_WINDOW_START, sc.RELIABLE_WINDOW_END)))
    g = w[(w["month"] >= wa) & (w["month"] <= wb)]
    pairs = items[["order_id", "seller_id"]].drop_duplicates().merge(g[["order_id", "delay_days"]], on="order_id")
    pairs["late"] = pairs["delay_days"] > late_days
    s = pairs.groupby("seller_id").agg(n=("late", "size"), late=("late", "sum")).reset_index()
    s["rate"] = s["late"] / s["n"]
    eligible = s[s["n"] >= min_orders]
    top = eligible.sort_values(["rate", "n", "seller_id"], ascending=[False, False, True]).head(top_n)
    all_late_orders = set(pairs.loc[pairs["late"], "order_id"])
    top_late_orders = set(pairs.loc[pairs["late"] & pairs["seller_id"].isin(top["seller_id"]), "order_id"])
    return {
        "late_days": late_days,
        "current": share(current), "previous": share(previous),
        "sellers": {"window": [str(wa), str(wb)], "eligible": int(len(eligible)), "min_orders": min_orders,
                    "top_n": int(len(top)), "late_orders_in_window": len(all_late_orders),
                    "share_of_late_orders": len(top_late_orders) / len(all_late_orders) if all_late_orders else None,
                    "top": [{"seller_id": r.seller_id, "orders": int(r.n), "late": int(r.late), "late_rate": float(r.rate)}
                            for r in top.itertuples()]},
    }

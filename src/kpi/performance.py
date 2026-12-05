"""
Performance KPIs behind the Business Performance page (approved in R3).

All figures cover orders placed in the reliable window. Definitions follow the headline KPIs:
  GMV        item price of all orders placed (before cancellations, excluding freight)
  Net GMV    GMV excluding canceled and unavailable orders
Numbers only: labels, availability and limitations come from the metric catalogue in the API layer.

Deliberately not computed (see docs/metric_availability.md): a separate retention or churn figure
(identical to / the mirror of the repeat-purchase rate in this data), customer segmentation
(about 97% of customers buy once), and a seller-fulfilment proxy (not yet measured).
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from src.data_governance.validator import SPARSE_ORDERS_THRESHOLD

from src.analysis.drivers import DELAY_BUCKETS, build_order_frame, repeat_cohort
from src.assessment.lateness import LATE_DAYS, MIN_SELLER_ORDERS
from src.data_governance import schema as sc

PERFORMANCE_VERSION = "perf-1.1"
EXCLUDED = ("canceled", "unavailable")
IN_PROGRESS = ("shipped", "invoiced", "processing", "created", "approved")
TOP_CATEGORIES = 10
TOP_SELLERS = 10
TOP_SELLER_FRACTION = 0.10
UNCATEGORISED = "Uncategorised"
LATE_RATE_BINS = [(0.0, 0.02, "Under 2%"), (0.02, 0.05, "2% to 5%"), (0.05, 0.10, "5% to 10%"),
                  (0.10, 0.20, "10% to 20%"), (0.20, math.inf, "20% or more")]


def _num(x):
    """NaN to None, numpy to Python."""
    if x is None:
        return None
    f = float(x)
    return None if math.isnan(f) else f


def _status_bucket(status: str) -> str:
    if status == "delivered":
        return "delivered"
    if status in ("canceled", "unavailable"):
        return status
    return "in_progress" if status in IN_PROGRESS else "other"


class PerformanceEngine:
    def __init__(self, orders: pd.DataFrame, items: pd.DataFrame, reviews: pd.DataFrame, customers: pd.DataFrame,
                 products: pd.DataFrame, translation: pd.DataFrame, payments: pd.DataFrame,
                 window: tuple[str, str] | None = None, frame: pd.DataFrame | None = None,
                 min_seller_orders: int = MIN_SELLER_ORDERS) -> None:
        w = window or (sc.RELIABLE_WINDOW_START, sc.RELIABLE_WINDOW_END)
        self.window = (str(pd.Period(w[0], "M")), str(pd.Period(w[1], "M")))
        self.frame = frame if frame is not None else build_order_frame(orders, items, reviews, customers)
        self.items, self.products, self.translation, self.payments = items, products, translation, payments
        self.min_seller_orders = min_seller_orders
        a, b = pd.Period(self.window[0], "M"), pd.Period(self.window[1], "M")
        f = self.frame
        self.w = f[(f["month"] >= a) & (f["month"] <= b)]

    # ---------------------------------------------------------------- sales and customers
    def _customers(self) -> dict:
        w = self.w
        kept = ~w["order_status"].isin(EXCLUDED) & w["has_items"]
        n = int(w["customer_unique_id"].nunique())                       # customers who placed any order
        buying = int(w.loc[kept, "customer_unique_id"].nunique())        # customers with at least one order that was kept
        net = float(w.loc[kept, "price"].sum())
        return {"count": n, "buying_customers": buying, "orders": int(len(w)), "gmv": float(w["price"].sum()), "net_gmv": net,
                "sales_per_customer": net / buying if buying else None, "orders_per_customer": len(w) / n if n else None}

    def _repeat(self) -> dict:
        days = 180
        cohort = repeat_cohort(self.frame, self.window, days)
        return {"rate": _num(cohort["repeat"].mean()) if len(cohort) else None, "cohort_size": int(len(cohort)), "follow_up_days": days}

    def _item_rows(self) -> pd.DataFrame:
        it = self.items[self.items["order_id"].isin(self.w["order_id"])]
        cat = self.products.set_index("product_id")["product_category_name"]
        english = self.translation.set_index("product_category_name")["product_category_name_english"]
        it = it.assign(raw=it["product_id"].map(cat))
        it["category"] = it["raw"].map(english).fillna(it["raw"]).fillna(UNCATEGORISED)
        return it

    def _category(self, it: pd.DataFrame) -> dict:
        total = float(it["price"].sum())
        by = it.groupby("category").agg(gmv=("price", "sum"), orders=("order_id", "nunique")).sort_values("gmv", ascending=False)
        unc = float(by["gmv"].get(UNCATEGORISED, 0.0))
        named = by.drop(index=UNCATEGORISED, errors="ignore")
        top = named.head(TOP_CATEGORIES)
        return {"top": [{"category": c, "gmv": float(r.gmv), "share": float(r.gmv) / total, "orders": int(r.orders)}
                        for c, r in top.iterrows()],
                "other_share": float(named["gmv"].iloc[TOP_CATEGORIES:].sum()) / total,
                "uncategorised_share": unc / total, "named_categories": int(len(named)),
                "top5_share": float(named["gmv"].head(5).sum()) / total, "total_gmv": total}

    def _sellers(self, it: pd.DataFrame) -> dict:
        total = float(it["price"].sum())
        by = it.groupby("seller_id").agg(gmv=("price", "sum"), orders=("order_id", "nunique")).sort_values("gmv", ascending=False)
        k = max(1, math.ceil(TOP_SELLER_FRACTION * len(by)))
        return {"count": int(len(by)), "top_fraction": TOP_SELLER_FRACTION, "top_fraction_sellers": k,
                "top_fraction_share": float(by["gmv"].head(k).sum()) / total, "largest_share": float(by["gmv"].iloc[0]) / total,
                "top": [{"seller_id": s, "gmv": float(r.gmv), "share": float(r.gmv) / total, "orders": int(r.orders)}
                        for s, r in by.head(TOP_SELLERS).iterrows()]}

    def _monthly_sales(self) -> list[dict]:
        w = self.frame                      # every month in the data, so years can be compared; totals above stay on the window
        kept = ~w["order_status"].isin(EXCLUDED) & w["has_items"]
        m = pd.DataFrame({"orders": w.groupby("month").size(), "gmv": w.groupby("month")["price"].sum(),
                          "net_gmv": w[kept].groupby("month")["price"].sum(), "kept": w[kept].groupby("month").size(),
                          "first_time_orders": w[w["order_idx"] == 0].groupby("month").size()}).fillna(0)
        m["repeat_orders"] = m["orders"] - m["first_time_orders"]
        return [{"month": str(i), "orders": int(r.orders), "sparse": bool(r.orders < SPARSE_ORDERS_THRESHOLD), "gmv": float(r.gmv), "net_gmv": float(r.net_gmv),
                 "aov": float(r.net_gmv) / r.kept if r.kept else None,
                 "first_time_orders": int(r.first_time_orders), "repeat_orders": int(r.repeat_orders)} for i, r in m.iterrows()]

    # ---------------------------------------------------------------- orders and operations
    def _status(self) -> dict:
        b = self.w["order_status"].map(_status_bucket)
        order = ["delivered", "canceled", "unavailable", "in_progress", "other"]
        totals = {k: int((b == k).sum()) for k in order}
        every = self.frame["order_status"].map(_status_bucket)
        monthly = pd.crosstab(self.frame["month"], every).reindex(columns=order, fill_value=0)
        return {"totals": totals, "monthly": [{"month": str(i), **{k: int(r[k]) for k in order}} for i, r in monthly.iterrows()]}

    def _delivery(self) -> tuple[dict, pd.DataFrame]:
        dd = self.w[self.w["delivered"] & self.w["delay_days"].notna()]
        n = len(dd)
        days = dd["delivery_days"]
        buckets = []
        for lo, hi, label in DELAY_BUCKETS:
            c = int(((dd["delay_days"] <= hi) if lo == -math.inf else ((dd["delay_days"] > lo) & (dd["delay_days"] <= hi))).sum())
            buckets.append({"label": label, "orders": c, "share": c / n if n else None})
        monthly = []
        every = self.frame[self.frame["delivered"] & self.frame["delay_days"].notna()]
        for month, g in every.groupby("month"):
            monthly.append({"month": str(month), "delivered": int(len(g)), "sparse": bool(len(g) < SPARSE_ORDERS_THRESHOLD), "mean_days": float(g["delivery_days"].mean()),
                            "median_days": float(g["delivery_days"].median()), "p90_days": float(g["delivery_days"].quantile(0.9)),
                            "late_share": float((g["delay_days"] > 0).mean()), "late_3d_share": float((g["delay_days"] > LATE_DAYS).mean())})
        out = {"n": n, "mean_days": _num(days.mean()), "median_days": _num(days.median()), "p90_days": _num(days.quantile(0.9)),
               "late_share": _num((dd["delay_days"] > 0).mean()), "late_3d_share": _num((dd["delay_days"] > LATE_DAYS).mean()),
               "late_days": LATE_DAYS, "buckets": buckets, "monthly": monthly}
        return out, dd

    def _freight_ratio(self) -> float | None:
        w = self.w
        kept = ~w["order_status"].isin(EXCLUDED) & w["has_items"]
        price = float(w.loc[kept, "price"].sum())
        return float(w.loc[kept, "freight"].sum()) / price if price else None

    def _seller_lateness(self, dd: pd.DataFrame) -> dict:
        pairs = self.items[["order_id", "seller_id"]].drop_duplicates().merge(dd[["order_id", "delay_days"]], on="order_id")
        pairs["late"] = pairs["delay_days"] > LATE_DAYS
        s = pairs.groupby("seller_id").agg(n=("late", "size"), late=("late", "sum"))
        s = s[s["n"] >= self.min_seller_orders]
        rate = s["late"] / s["n"]
        bins = [{"label": label, "sellers": int(((rate >= lo) & (rate < hi)).sum())} for lo, hi, label in LATE_RATE_BINS]
        return {"eligible": int(len(s)), "min_orders": self.min_seller_orders, "late_days": LATE_DAYS,
                "median_late_rate": _num(rate.median()) if len(s) else None, "p90_late_rate": _num(rate.quantile(0.9)) if len(s) else None,
                "bins": bins}

    def _payments(self) -> dict:
        p = self.payments[self.payments["order_id"].isin(self.w["order_id"])]
        total = float(p["payment_value"].sum())
        by = p.groupby("payment_type").agg(value=("payment_value", "sum"), payments=("payment_value", "size")).sort_values("value", ascending=False)
        card = p[p["payment_type"] == "credit_card"]["payment_installments"]
        return {"methods": [{"type": t, "value": float(r.value), "share": float(r.value) / total if total else None, "payments": int(r.payments)}
                            for t, r in by.iterrows()],
                "total_value": total, "orders_with_payment": int(p["order_id"].nunique()),
                "avg_card_installments": _num(card.mean()) if len(card) else None}

    # ---------------------------------------------------------------- public
    def compute(self) -> dict:
        if self.w.empty:
            raise ValueError(f"No orders were placed in the window {self.window[0]} to {self.window[1]}.")
        it = self._item_rows()
        delivery, dd = self._delivery()
        return {
            "window": {"start": self.window[0], "end": self.window[1]},
            "customers": self._customers(),
            "sales_customers": {"repeat_180": self._repeat(), "category": self._category(it), "sellers": self._sellers(it),
                                "monthly": self._monthly_sales()},
            "orders_operations": {"delivery": delivery, "freight_ratio": _num(self._freight_ratio()), "status": self._status(),
                                  "sellers": self._seller_lateness(dd), "payments": self._payments()},
        }

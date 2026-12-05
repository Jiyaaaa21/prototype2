"""
KPI engine: the six essential KPIs, computed from the raw Olist tables.

Definitions (approved in P4a):
  GMV                 sum of item price over ALL orders placed in the window
                      (before cancellations; excludes freight). Not accounting revenue.
  Net GMV             GMV excluding orders with status canceled or unavailable.
  Orders              orders placed in the window.
  AOV                 Net GMV / orders that are not canceled/unavailable and have items.
  Cancellation rate   orders with status canceled / orders placed.
  On-time delivery    delivered orders with both dates: delivered <= estimated.
  Satisfaction        delivered orders with a review; one score per order
                      (mean of that order's review scores), then the mean over orders.

Window: reliable window from src.data_governance.schema (2017-01 to 2018-08).
Comparison: last COMPARISON_MONTHS months of the window vs the same number before
(quarter-over-quarter) and vs the same calendar months one year earlier (year-over-year).
The two comparisons are independent: one can be unavailable while the other is valid.
No frontend code calculates KPIs; pages only format what this module returns.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import pandas as pd

from src.data_governance import schema as sc
from src.data_governance.validator import SPARSE_ORDERS_THRESHOLD

FORMULA_VERSION = "kpi-1.3"
COMPARISON_MONTHS = 3
EXCLUDED_STATUSES = ("canceled", "unavailable")
EVIDENCE = "Empirically validated"   # observed historical data, no model involved


@dataclass
class Comparison:
    valid: bool
    reason: str | None
    current_period: str | None = None
    previous_period: str | None = None
    current: float | None = None
    previous: float | None = None
    change: float | None = None       # relative (fraction) or absolute, see change_kind
    change_kind: str = "relative"     # "relative" | "absolute"


@dataclass
class KPIResult:
    key: str
    name: str
    value: float | int | None
    unit: str                         # "BRL" | "count" | "ratio" | "score"
    higher_is_better: bool
    evidence: str
    definition: str
    limitation: str
    sample_size: int
    window: dict
    comparison: Comparison            # current period vs the period just before it
    year_over_year: Comparison        # current period vs the same months one year earlier
    secondary: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def _num(x) -> float | None:
    return None if x is None or pd.isna(x) else float(x)


class KPIEngine:
    def __init__(self, orders: pd.DataFrame, order_items: pd.DataFrame, reviews: pd.DataFrame,
                 window: tuple[str, str] | None = None,
                 comparison_months: int = COMPARISON_MONTHS,
                 min_month_orders: int = SPARSE_ORDERS_THRESHOLD,
                 provenance: dict | None = None) -> None:
        self.window = (pd.Period(window[0], "M"), pd.Period(window[1], "M")) if window else (
            pd.Period(sc.RELIABLE_WINDOW_START, "M"), pd.Period(sc.RELIABLE_WINDOW_END, "M"))
        self.comparison_months = comparison_months
        self.min_month_orders = min_month_orders
        self.provenance = provenance or {}
        self._base = self._build_order_table(orders, order_items, reviews)

    # ------------------------------------------------------------------ data
    @staticmethod
    def _build_order_table(orders, items, reviews) -> pd.DataFrame:
        o = orders[["order_id", "order_status", "order_purchase_timestamp",
                    "order_delivered_customer_date", "order_estimated_delivery_date"]].copy()
        for c in ("order_purchase_timestamp", "order_delivered_customer_date",
                  "order_estimated_delivery_date"):
            o[c] = pd.to_datetime(o[c])
        o["month"] = o["order_purchase_timestamp"].dt.to_period("M")
        agg = items.groupby("order_id")["price"].sum().rename("price")
        o = o.merge(agg, on="order_id", how="left")
        o["has_items"] = o["price"].notna()
        o["price"] = o["price"].fillna(0.0)
        score = reviews.groupby("order_id")["review_score"].mean().rename("score")
        o = o.merge(score, on="order_id", how="left")
        o["delivered"] = o["order_status"] == "delivered"
        have_dates = o["order_delivered_customer_date"].notna() & o["order_estimated_delivery_date"].notna()
        o["on_time"] = pd.Series(pd.NA, index=o.index, dtype="boolean")
        scored = o["delivered"] & have_dates
        o.loc[scored, "on_time"] = (o.loc[scored, "order_delivered_customer_date"]
                                    <= o.loc[scored, "order_estimated_delivery_date"])
        return o

    # --------------------------------------------------------------- metrics
    @staticmethod
    def _metrics(df: pd.DataFrame) -> dict:
        n = len(df)
        kept = ~df["order_status"].isin(EXCLUDED_STATUSES)
        net_orders = int((kept & df["has_items"]).sum())
        net_gmv = float(df.loc[kept, "price"].sum())
        ot = df["on_time"].dropna()
        sat = df.loc[df["delivered"], "score"].dropna()
        return {
            "orders": n,
            "gmv": float(df["price"].sum()),
            "net_gmv": net_gmv,
            "aov": net_gmv / net_orders if net_orders else None,
            "aov_orders": net_orders,
            "cancellation_rate": float((df["order_status"] == "canceled").mean()) if n else None,
            "canceled": int((df["order_status"] == "canceled").sum()),
            "on_time_rate": float(ot.astype(float).mean()) if len(ot) else None,
            "on_time_n": int(len(ot)),
            "satisfaction": float(sat.mean()) if len(sat) else None,
            "satisfaction_n": int(len(sat)),
        }

    def _in(self, start: pd.Period, end: pd.Period) -> pd.DataFrame:
        m = self._base["month"]
        return self._base[(m >= start) & (m <= end)]

    # ------------------------------------------------------------ comparison
    def _periods(self) -> tuple[tuple[pd.Period, pd.Period], tuple[pd.Period, pd.Period], str | None]:
        k = self.comparison_months
        w0, w1 = self.window
        cur = (w1 - (k - 1), w1)
        prev = (w1 - (2 * k - 1), w1 - k)
        reason = None
        if prev[0] < w0:
            reason = (f"The reliable window is too short for two {k}-month periods "
                      f"({w0} to {w1}).")
        else:
            counts = self._base.groupby("month").size()
            thin = [str(m) for m in pd.period_range(prev[0], cur[1], freq="M")
                    if counts.get(m, 0) < self.min_month_orders]
            if thin:
                reason = (f"Months with fewer than {self.min_month_orders} orders: "
                          f"{', '.join(thin)}.")
        return cur, prev, reason

    def _yoy_periods(self, cur: tuple[pd.Period, pd.Period]
                     ) -> tuple[tuple[pd.Period, pd.Period], str | None]:
        """The same calendar months one year earlier, and why they cannot be used (if so)."""
        yago = (cur[0] - 12, cur[1] - 12)
        w0, w1 = self.window
        if yago[0] < w0:
            return yago, (f"The reliable window ({w0} to {w1}) does not reach the same months "
                          f"a year earlier ({yago[0]} to {yago[1]}).")
        counts = self._base.groupby("month").size()
        thin = [str(m) for m in list(pd.period_range(yago[0], yago[1], freq="M"))
                + list(pd.period_range(cur[0], cur[1], freq="M"))
                if counts.get(m, 0) < self.min_month_orders]
        if thin:
            return yago, (f"Months with fewer than {self.min_month_orders} orders "
                          f"(needed for the year earlier comparison): {', '.join(thin)}.")
        return yago, None

    def _compare(self, key: str, kind: str, cur_m: dict, prev_m: dict,
                 cur: tuple, prev: tuple, reason: str | None) -> Comparison:
        label = lambda p: f"{p[0]} to {p[1]}"
        base = Comparison(valid=False, reason=reason, current_period=label(cur),
                          previous_period=label(prev), change_kind=kind)
        if reason:
            return base
        c, p = cur_m[key], prev_m[key]
        if c is None or p is None:
            base.reason = "Not enough data in one of the periods."
            return base
        base.valid, base.reason, base.current, base.previous = True, None, c, p
        if kind == "relative":
            base.change = (c - p) / p if p else None
            if p == 0:
                base.valid, base.reason = False, "Previous period value is zero."
        else:
            base.change = c - p
        return base

    # ---------------------------------------------------------------- public
    def compute(self) -> dict[str, KPIResult]:
        w0, w1 = self.window
        win = self._metrics(self._in(w0, w1))
        cur, prev, reason = self._periods()
        cm = self._metrics(self._in(*cur))
        pm = self._metrics(self._in(*prev))
        yago, yoy_reason = self._yoy_periods(cur)
        ym = self._metrics(self._in(*yago))
        window = {"start": str(w0), "end": str(w1)}
        mk = lambda **kw: KPIResult(evidence=EVIDENCE, window=window, **kw)
        cmp_ = lambda key, kind: self._compare(key, kind, cm, pm, cur, prev, reason)
        yoy_ = lambda key, kind: self._compare(key, kind, cm, ym, cur, yago, yoy_reason)

        return {
            "gmv": mk(
                key="gmv", name="Total sales (GMV)", value=win["gmv"], unit="BRL",
                higher_is_better=True, sample_size=win["orders"],
                definition="Item prices of all orders placed in the period, before "
                           "cancellations. Excludes freight.",
                limitation="Merchandise value, not accounting revenue or profit.",
                comparison=cmp_("gmv", "relative"),
                year_over_year=yoy_("gmv", "relative"),
                secondary={"net_gmv": win["net_gmv"],
                           "net_label": "After removing canceled and unavailable orders"}),
            "orders": mk(
                key="orders", name="Orders", value=win["orders"], unit="count",
                higher_is_better=True, sample_size=win["orders"],
                definition="Orders placed in the period, all statuses.",
                limitation="Includes canceled and unavailable orders.",
                comparison=cmp_("orders", "relative"),
                year_over_year=yoy_("orders", "relative")),
            "aov": mk(
                key="aov", name="Average order value", value=win["aov"], unit="BRL",
                higher_is_better=True, sample_size=win["aov_orders"],
                definition="Item value per order, excluding freight, canceled and unavailable orders.",
                limitation="Orders are counted once whatever their number of items.",
                comparison=cmp_("aov", "relative"),
                year_over_year=yoy_("aov", "relative")),
            "cancellation_rate": mk(
                key="cancellation_rate", name="Cancellation rate", value=win["cancellation_rate"],
                unit="ratio", higher_is_better=False, sample_size=win["orders"],
                definition="Share of orders placed that were canceled.",
                limitation="Unavailable orders are a separate status and not counted here. "
                           "No cancellation reason is recorded.",
                comparison=cmp_("cancellation_rate", "absolute"),
                year_over_year=yoy_("cancellation_rate", "absolute"),
                secondary={"canceled": win["canceled"]}),
            "on_time_rate": mk(
                key="on_time_rate", name="On-time delivery", value=win["on_time_rate"],
                unit="ratio", higher_is_better=True, sample_size=win["on_time_n"],
                definition="Share of delivered orders that arrived on or before the estimated date.",
                limitation="Orders not yet delivered are not counted, which can flatter the most "
                           "recent months. The estimate is set by the platform at purchase.",
                comparison=cmp_("on_time_rate", "absolute"),
                year_over_year=yoy_("on_time_rate", "absolute")),
            "satisfaction": mk(
                key="satisfaction", name="Customer satisfaction", value=win["satisfaction"],
                unit="score", higher_is_better=True, sample_size=win["satisfaction_n"],
                definition="Average review score (1 to 5) of delivered orders, one score per order.",
                limitation="Reviews are voluntary. Orders with several reviews use their average.",
                comparison=cmp_("satisfaction", "absolute"),
                year_over_year=yoy_("satisfaction", "absolute")),
        }

    def monthly(self) -> pd.DataFrame:
        """Per-month KPIs for charts, over the full data span, flagged by window."""
        rows = []
        for month, g in self._base.groupby("month"):
            m = self._metrics(g)
            rows.append({"month": str(month), **{k: m[k] for k in (
                "orders", "gmv", "net_gmv", "aov", "cancellation_rate", "on_time_rate", "satisfaction")},
                "removed_gmv": m["gmv"] - m["net_gmv"],
                "in_window": bool(self.window[0] <= month <= self.window[1]),
                "sparse": bool(len(g) < self.min_month_orders)})
        return pd.DataFrame(rows)

    def years_view(self) -> dict | None:
        """The latest calendar year of the window against the one before it, on the months both have.

        Only months that fall inside the reliable window in BOTH years and are not sparse are used, so a part
        year is never set against a full one. Returns None when no month qualifies. Quarters are included only
        when all three of their months qualify. Every figure is a KPI computed by `_metrics`.
        """
        w0, w1 = self.window
        late, early = w1.year, w1.year - 1
        counts = self._base.groupby("month").size()
        ok = lambda p: w0 <= p <= w1 and counts.get(p, 0) >= self.min_month_orders
        months = [m for m in range(1, 13) if ok(pd.Period(year=early, month=m, freq="M"))
                  and ok(pd.Period(year=late, month=m, freq="M"))]
        if not months:
            return None
        pick = lambda y, ms: self._base[self._base["month"].isin([pd.Period(year=y, month=m, freq="M") for m in ms])]
        both = lambda ms: (self._metrics(pick(early, ms)), self._metrics(pick(late, ms)))
        by_year = {}
        for y in sorted({p.year for p in counts.index}):
            span = [m for m in range(1, 13) if counts.get(pd.Period(year=y, month=m, freq="M"), 0) > 0]
            if span:
                by_year[y] = (span, self._metrics(pick(y, span)))
        return {"early": early, "late": late, "months": months, "matched": both(months),
                "by_month": [(m, *both([m])) for m in months],
                "by_quarter": [(q, *both(list(range(3 * q - 2, 3 * q + 1)))) for q in range(1, 5)
                               if all(m in months for m in range(3 * q - 2, 3 * q + 1))],
                "by_year": by_year}

    def to_dict(self) -> dict:
        return {
            "formula_version": FORMULA_VERSION,
            "window": {"start": str(self.window[0]), "end": str(self.window[1])},
            "comparison_months": self.comparison_months,
            "provenance": self.provenance,
            "kpis": {k: v.to_dict() for k, v in self.compute().items()},
        }

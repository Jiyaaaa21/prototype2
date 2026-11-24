"""
Which KPIs and drivers matter most, and which can safely be controlled.

Three lenses, because "biggest impact" depends on the question:
 1. lever_tornado          counterfactual impact of each driver on the platform's KPIs
                           (local: per +1 percentage point; range: over a plausible range)
 2. controllability_screen whether a KPI/lever pair has a gain SIGN that survives the
                           unknown elasticity. A PI loop on a pair whose sign can flip has
                           positive feedback for part of the plausible range.
 3. historical_driver_ranking what Olist's own monthly history says about operational
                           KPIs (delivery, reviews, freight...) and next-month demand,
                           with bootstrap intervals. Short history: indicative only.
"""
from __future__ import annotations

from dataclasses import replace

import numpy as np
import pandas as pd

from src.control.plant import Levers, PlantParams, static_kpis

OUTCOMES = {
    "commission_revenue": "Platform commission revenue",
    "seller_margin": "Seller margin (proxy)",
    "orders": "Orders",
    "customer_outlay": "Customer outlay",
}
LEVER_FIELDS = {"discount": "discount", "price": "price_adj", "freight": "freight_adj",
                "commission": "commission"}


def _scaled(base, lv, params, shock=1.0):
    k = static_kpis(base, lv, params)
    return {n: k[n] * shock for n in OUTCOMES}


RANGE_BASIS = {"price": "What-if range", "discount": "What-if range", "freight": "What-if range",
               "shock": "What-if range", "elasticity": "Literature", "cost": "External (IBGE)"}
REFERENCE_DISCOUNT = 0.05   # elasticity only acts once a lever moves, so it is judged at a 5% discount


def lever_tornado(base: pd.DataFrame, params: PlantParams,
                  ranges: dict | None = None) -> pd.DataFrame:
    """
    Impact of each driver on each outcome. Ranges are what-if ranges, not forecasts.
    Elasticity has NO effect at baseline levers (outlay factor = 1), so its swing is
    measured with a REFERENCE_DISCOUNT applied, relative to that intervention.
    """
    b = Levers.baseline()
    ranges = ranges or {
        "Product price (-10% to +10%)": ("price", -0.10, 0.10),
        "Discount (0% to 10%)": ("discount", 0.0, 0.10),
        "Freight charge (-20% to +20%)": ("freight", -0.20, 0.20),
        "Commission (19% to 21%, published range)": ("commission", 0.19, 0.21),
        "Commission (10% to 25%, policy bounds)": ("commission", 0.10, 0.25),
        "Demand shock (-10% to +10%)": ("shock", -0.10, 0.10),
        "Price elasticity (-2.62 to -0.80, judged at a 5% discount)": ("elasticity", -2.62, -0.80),
        "Seller cost rate (IBGE 2016-18 range)": ("cost", 1 / 1.391, 1 / 1.376),
    }
    ref0 = _scaled(base, b, params)
    ref_promo = _scaled(base, replace(b, discount=REFERENCE_DISCOUNT), params)
    rows = []
    for label, (kind, lo, hi) in ranges.items():
        res = {}
        ref = ref_promo if kind == "elasticity" else ref0
        for tag, v in (("lo", lo), ("hi", hi)):
            lv, p, sh = (replace(b, discount=REFERENCE_DISCOUNT) if kind == "elasticity" else b), params, 1.0
            if kind in LEVER_FIELDS:
                lv = replace(b, **{LEVER_FIELDS[kind]: v})
            elif kind == "shock":
                sh = 1.0 + v
            elif kind == "elasticity":
                p = replace(params, elasticity=v)
            elif kind == "cost":
                p = replace(params, seller_cost_rate=v)
            res[tag] = _scaled(base, lv, p, sh)
        basis = RANGE_BASIS.get(kind)
        if kind == "commission":
            basis = "External (published 19-21%)" if hi <= 0.21 else "Policy bounds (user-set)"
        row = {"Driver": label, "kind": kind, "Range basis": basis}
        for n, nice in OUTCOMES.items():
            row[f"Swing % - {nice}"] = 100 * abs(res["hi"][n] - res["lo"][n]) / abs(ref[n])
        # local effect of +1 percentage point (levers only)
        if kind in LEVER_FIELDS:
            up = _scaled(base, replace(b, **{LEVER_FIELDS[kind]: getattr(b, LEVER_FIELDS[kind]) + 0.01}), params)
            for n, nice in OUTCOMES.items():
                row[f"Per +1pp % - {nice}"] = 100 * (up[n] - ref[n]) / abs(ref[n])
        rows.append(row)
    t = pd.DataFrame(rows)
    return t


def rank_drivers(tornado: pd.DataFrame, outcome: str = "commission_revenue") -> pd.DataFrame:
    col = f"Swing % - {OUTCOMES[outcome]}"
    t = tornado.sort_values(col, ascending=False).reset_index(drop=True)
    t.insert(0, "Rank", np.arange(1, len(t) + 1))
    return t


def composite_driver_rank(tornado: pd.DataFrame, weights: dict | None = None) -> pd.DataFrame:
    """Weighted mean of normalised swings (each outcome scaled by its largest swing)."""
    w = weights or {"commission_revenue": 0.4, "seller_margin": 0.3, "orders": 0.3}
    t = tornado.copy()
    score = 0.0
    for n, wt in w.items():
        col = f"Swing % - {OUTCOMES[n]}"
        score = score + wt * t[col] / max(t[col].max(), 1e-12)
    t["Composite impact (0-100)"] = 100 * score / sum(w.values())
    t = t.sort_values("Composite impact (0-100)", ascending=False).reset_index(drop=True)
    t.insert(0, "Rank", np.arange(1, len(t) + 1))
    return t


def controllability_screen(base: pd.DataFrame, params: PlantParams,
                           elasticities=(-0.5, -0.8, -1.0, -1.2, -1.76, -2.62)) -> pd.DataFrame:
    """Gain of KPI per +1pp of lever across the plausible elasticity range."""
    b = Levers.baseline()
    rows = []
    for lever, field in LEVER_FIELDS.items():
        for n, nice in OUTCOMES.items():
            gains = []
            for e in elasticities:
                p = replace(params, elasticity=e)
                r0 = _scaled(base, b, p)[n]
                r1 = _scaled(base, replace(b, **{field: getattr(b, field) + 0.01}), p)[n]
                gains.append(100 * (r1 - r0) / abs(r0))
            g = np.array(gains)
            flips = bool(np.any(g > 1e-9) and np.any(g < -1e-9))
            dead = bool(np.all(np.abs(g) < 1e-9))
            rows.append({"Lever": lever, "KPI": nice, "Gain min (%/pp)": g.min(), "Gain max (%/pp)": g.max(),
                         "Sign flips": flips, "No effect": dead,
                         "Sign-robust": (not flips) and (not dead),
                         "Flip elasticity": _flip_point(base, params, lever, field, n, elasticities) if flips else np.nan})
    t = pd.DataFrame(rows)
    t["Verdict"] = np.where(t["No effect"], "no link in the model",
                   np.where(t["Sign flips"], "unsafe for a PI loop (gain sign depends on elasticity)",
                            "sign-robust: usable for a PI loop"))
    return t


def _flip_point(base, params, lever, field, n, elasticities) -> float:
    b = Levers.baseline()

    def g(e):
        p = replace(params, elasticity=e)
        r0 = _scaled(base, b, p)[n]
        r1 = _scaled(base, replace(b, **{field: getattr(b, field) + 0.01}), p)[n]
        return (r1 - r0) / abs(r0)

    lo, hi = min(elasticities), max(elasticities)
    glo, ghi = g(lo), g(hi)
    if glo * ghi > 0:
        return np.nan
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        gm = g(mid)
        if gm * glo > 0:
            lo, glo = mid, gm
        else:
            hi = mid
    return 0.5 * (lo + hi)


# ------------------------------------------------------------------ historical lens
def monthly_operational_kpis(data: dict, start="2017-01", end="2018-08") -> pd.DataFrame:
    o = data["orders"].copy()
    for c in ("order_purchase_timestamp", "order_delivered_customer_date", "order_estimated_delivery_date"):
        o[c] = pd.to_datetime(o[c], errors="coerce")
    o["month"] = o["order_purchase_timestamp"].dt.to_period("M")
    items = data["items"].groupby("order_id").agg(P=("price", "sum"), F=("freight_value", "sum")).reset_index()
    x = o.merge(items, on="order_id", how="inner")
    x["days"] = (x["order_delivered_customer_date"] - x["order_purchase_timestamp"]).dt.total_seconds() / 86400
    x["late"] = (x["order_delivered_customer_date"] > x["order_estimated_delivery_date"]).astype(float)
    x.loc[x["order_delivered_customer_date"].isna(), ["days", "late"]] = np.nan
    r = data["reviews"].groupby("order_id")["review_score"].mean().rename("score").reset_index()
    x = x.merge(r, on="order_id", how="left")
    first = data["customers"][["customer_id", "customer_unique_id"]]
    x = x.merge(first, on="customer_id", how="left")
    fm = x.groupby("customer_unique_id")["month"].transform("min")
    x["new_cust"] = (x["month"] == fm).astype(float)
    g = x.groupby("month").agg(orders=("order_id", "nunique"), P=("P", "sum"), F=("F", "sum"),
                               delivery_days=("days", "mean"), late_share=("late", "mean"),
                               review_score=("score", "mean"), new_customer_share=("new_cust", "mean"))
    g["avg_order_value"] = g["P"] / g["orders"]
    g["freight_ratio"] = g["F"] / g["P"]
    g = g.loc[(g.index >= pd.Period(start)) & (g.index <= pd.Period(end))].drop(columns=["P", "F"])
    g.index = g.index.astype(str)
    return g


def _spearman(a: np.ndarray, b: np.ndarray) -> float:
    ra, rb = pd.Series(a).rank().values, pd.Series(b).rank().values
    if np.std(ra) == 0 or np.std(rb) == 0:
        return 0.0
    return float(np.corrcoef(ra, rb)[0, 1])


def historical_driver_ranking(monthly: pd.DataFrame, n_boot: int = 2000, seed: int = 11) -> pd.DataFrame:
    """
    Spearman correlation between month-over-month change in each operational KPI (lag 1:
    cause precedes effect) and the change in log orders. Growth trend is removed by
    differencing. Bootstrap 90% interval; 'Distinguishable from 0' means it excludes 0.
    """
    dep = np.log(monthly["orders"]).diff()
    rng = np.random.default_rng(seed)
    rows = []
    for c in [c for c in monthly.columns if c != "orders"]:
        x = monthly[c].diff().shift(1)
        d = pd.concat([x, dep], axis=1).dropna()
        a, b = d.iloc[:, 0].values, d.iloc[:, 1].values
        if len(a) < 8:
            continue
        rho = _spearman(a, b)
        bs = []
        for _ in range(n_boot):
            i = rng.integers(0, len(a), len(a))
            bs.append(_spearman(a[i], b[i]))
        lo, hi = np.percentile(bs, [5, 95])
        rows.append({"KPI (lag 1 month)": c, "Spearman rho": rho, "90% low": lo, "90% high": hi,
                     "n months": len(a), "Distinguishable from 0": bool(lo > 0 or hi < 0)})
    t = pd.DataFrame(rows)
    t["abs rho"] = t["Spearman rho"].abs()
    t = t.sort_values("abs rho", ascending=False).drop(columns="abs rho").reset_index(drop=True)
    t.insert(0, "Rank", np.arange(1, len(t) + 1))
    return t

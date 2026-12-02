"""
Driver analysis on the Olist history (reliable window only).

Every function measures something and reports it with an uncertainty interval
and an evidence label. Nothing here is causal: the data holds no experiment and
no instrument, so effects are observational associations, and are worded so.

Evidence labels (spec): "Empirically validated" (exact accounting identity),
"Model-based estimate" (statistical estimate from observational data),
"Insufficient evidence".
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from src.data_governance import schema as sc

EXCLUDED_STATUSES = ("canceled", "unavailable")
Z95 = 1.959964
FREIGHT_RATIO_CAP = 2.0       # freight/price above this is treated as 2.0 (a few extreme tiny-price orders)
DELAY_BUCKETS = [(-np.inf, 0, "On time"), (0, 3, "1-3 days late"),
                 (3, 7, "3-7 days late"), (7, np.inf, "More than 7 days late")]
EV_IDENTITY, EV_MODEL, EV_NONE = "Empirically validated", "Model-based estimate", "Insufficient evidence"


@dataclass
class Effect:
    id: str
    cause: str
    outcome: str
    kind: str                 # identity | association
    estimate: float | None
    unit: str
    ci_low: float | None
    ci_high: float | None
    n: int
    method: str
    distinguishable: bool     # interval excludes zero (identities: True by construction)
    evidence: str
    controls: str = ""
    note: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def _window(window):
    w = window or (sc.RELIABLE_WINDOW_START, sc.RELIABLE_WINDOW_END)
    return pd.Period(w[0], "M"), pd.Period(w[1], "M")


# --------------------------------------------------------------------------
# Order-level table
# --------------------------------------------------------------------------

def build_order_frame(orders: pd.DataFrame, items: pd.DataFrame, reviews: pd.DataFrame,
                      customers: pd.DataFrame) -> pd.DataFrame:
    """One row per order with value, delivery, review and customer-sequence fields."""
    o = orders[["order_id", "customer_id", "order_status", "order_purchase_timestamp",
                "order_delivered_customer_date", "order_estimated_delivery_date"]].copy()
    for c in ("order_purchase_timestamp", "order_delivered_customer_date", "order_estimated_delivery_date"):
        o[c] = pd.to_datetime(o[c])
    o["month"] = o["order_purchase_timestamp"].dt.to_period("M")
    agg = items.groupby("order_id").agg(price=("price", "sum"), freight=("freight_value", "sum"),
                                        n_items=("price", "size")).reset_index()
    o = o.merge(agg, on="order_id", how="left")
    o["has_items"] = o["price"].notna()
    o[["price", "freight", "n_items"]] = o[["price", "freight", "n_items"]].fillna(0)
    score = reviews.groupby("order_id")["review_score"].mean().rename("score").reset_index()
    o = o.merge(score, on="order_id", how="left")
    o = o.merge(customers[["customer_id", "customer_unique_id"]], on="customer_id", how="left")
    o = o.sort_values(["customer_unique_id", "order_purchase_timestamp", "order_id"]).reset_index(drop=True)
    o["order_idx"] = o.groupby("customer_unique_id").cumcount()
    o["delivered"] = o["order_status"] == "delivered"
    o["delay_days"] = (o["order_delivered_customer_date"] - o["order_estimated_delivery_date"]
                       ).dt.total_seconds() / 86400
    o["delivery_days"] = (o["order_delivered_customer_date"] - o["order_purchase_timestamp"]
                          ).dt.total_seconds() / 86400
    return o


def _in_window(frame: pd.DataFrame, window) -> pd.DataFrame:
    a, b = _window(window)
    return frame[(frame["month"] >= a) & (frame["month"] <= b)]


# --------------------------------------------------------------------------
# 1. Exact decomposition of sales movement
# --------------------------------------------------------------------------

def _shares(d: pd.DataFrame, total: str, parts: list[str]) -> dict[str, float]:
    """Variance shares; NaN for every part when the total does not vary (shares are undefined)."""
    var = d[total].var(ddof=1)
    if not var > 0:
        return {p: float("nan") for p in parts}
    return {p: float(np.cov(d[p], d[total], ddof=1)[0, 1] / var) for p in parts}


def gmv_decomposition(frame: pd.DataFrame, window=None, n_boot: int = 2000, seed: int = 11) -> dict:
    """
    Net GMV = Orders x Completion x AOV (exact):
        Completion = kept orders / orders, kept = not canceled/unavailable and has items
        AOV        = net GMV / kept orders
    Shares of the variance of month-to-month log change in net GMV, summing to 100%.
    Orders are further split additively into first-time and repeat-customer orders.
    """
    f = _in_window(frame, window)
    kept = ~f["order_status"].isin(EXCLUDED_STATUSES) & f["has_items"]
    g = pd.DataFrame({
        "orders": f.groupby("month").size(),
        "kept": f[kept].groupby("month").size(),
        "net_gmv": f[kept].groupby("month")["price"].sum(),
        "new": f[f["order_idx"] == 0].groupby("month").size(),
    }).fillna(0)
    if (g[["orders", "kept", "net_gmv"]] <= 0).any().any() or len(g) < 4:
        raise ValueError("Not enough monthly data for the decomposition.")
    g["repeat"] = g["orders"] - g["new"]
    g["completion"] = g["kept"] / g["orders"]
    g["aov"] = g["net_gmv"] / g["kept"]

    d = pd.DataFrame({"net_gmv": np.log(g["net_gmv"]).diff(), "orders": np.log(g["orders"]).diff(),
                      "completion": np.log(g["completion"]).diff(), "aov": np.log(g["aov"]).diff()}).dropna()
    gap = (d["net_gmv"] - d[["orders", "completion", "aov"]].sum(axis=1)).abs().max()
    assert gap < 1e-9, f"identity violated: {gap}"
    parts = ["orders", "completion", "aov"]
    point = _shares(d, "net_gmv", parts)
    if any(np.isnan(v) for v in point.values()):
        raise ValueError("Net sales do not vary across months; the decomposition is undefined.")

    dd = g[["orders", "new", "repeat"]].diff().dropna()
    split = _shares(dd, "orders", ["new", "repeat"])
    split_defined = not any(np.isnan(v) for v in split.values())

    rng = np.random.default_rng(seed)
    boot = {p: [] for p in parts}
    boot_s = {p: [] for p in ("new", "repeat")}
    for _ in range(n_boot):
        i = rng.integers(0, len(d), len(d))
        s = _shares(d.iloc[i].reset_index(drop=True), "net_gmv", parts)
        for p in parts:
            boot[p].append(s[p])
        if split_defined:
            s2 = _shares(dd.iloc[rng.integers(0, len(dd), len(dd))].reset_index(drop=True), "orders", ["new", "repeat"])
            for p in boot_s:
                boot_s[p].append(s2[p])
    ci = lambda v: [float(x) for x in np.nanpercentile(v, [2.5, 97.5])]
    price_all = f["price"].sum()
    return {
        "n_changes": int(len(d)), "months": [str(m) for m in g.index],
        "factors": {p: {"share": point[p], "ci": ci(boot[p])} for p in parts},
        "orders_split": ({p: {"share": split[p], "ci": ci(boot_s[p])} for p in ("new", "repeat")}
                         if split_defined else None),
        "facts": {
            "net_gmv": float(g["net_gmv"].sum()),
            "gmv": float(price_all),
            "canceled_unavailable_gmv_share": float(1 - g["net_gmv"].sum() / price_all),
            "repeat_order_share": float(g["repeat"].sum() / g["orders"].sum()),
            "repeat_gmv_share": float(f.loc[f["order_idx"] > 0, "price"].sum() / price_all),
            "completion": float(g["kept"].sum() / g["orders"].sum()),
            "aov": float(g["net_gmv"].sum() / g["kept"].sum()),
            "orders": int(g["orders"].sum()),
        },
    }


# --------------------------------------------------------------------------
# 2. Delivery performance and satisfaction
# --------------------------------------------------------------------------

def ols_robust(X: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    """OLS with heteroskedasticity-robust (HC1) standard errors. Returns (coef, se, R2)."""
    n, k = X.shape
    if not np.var(y) > 0:
        raise ValueError("The outcome does not vary; the regression is undefined.")
    if np.linalg.matrix_rank(X) < k:
        raise ValueError("A predictor is constant or perfectly collinear with another; the regression is undefined.")
    xtx_inv = np.linalg.inv(X.T @ X)
    beta = xtx_inv @ X.T @ y
    e = y - X @ beta
    meat = (X * (e ** 2)[:, None]).T @ X
    cov = (n / (n - k)) * xtx_inv @ meat @ xtx_inv
    r2 = 1 - (e @ e) / ((y - y.mean()) @ (y - y.mean()))
    return beta, np.sqrt(np.diag(cov)), float(r2)


PREDICTORS = {
    "late_days": "Days delivered after the estimate (0 if on time)",
    "delivery_days": "Days from purchase to delivery",
    "freight_ratio": "Freight as a share of item price",
    "log_price": "Order value (log of price + 1)",
    "n_items": "Items in the order",
}


def delivery_to_satisfaction(frame: pd.DataFrame, window=None) -> dict:
    f = _in_window(frame, window)
    s = f[f["delivered"] & f["delay_days"].notna() & f["score"].notna() & (f["price"] > 0)].copy()
    s["late_days"] = s["delay_days"].clip(lower=0)
    s["freight_ratio"] = (s["freight"] / s["price"]).clip(upper=FREIGHT_RATIO_CAP)
    s["log_price"] = np.log1p(s["price"])

    buckets = []
    for lo, hi, label in DELAY_BUCKETS:
        sel = s[(s["delay_days"] > lo) & (s["delay_days"] <= hi)] if lo != -np.inf else s[s["delay_days"] <= hi]
        n = len(sel)
        m = float(sel["score"].mean()) if n else None
        h = Z95 * float(sel["score"].std(ddof=1)) / np.sqrt(n) if n > 1 else None
        buckets.append({"bucket": label, "n": int(n), "mean_score": m,
                        "ci": [m - h, m + h] if h is not None else None})

    names = list(PREDICTORS)
    X = np.column_stack([np.ones(len(s))] + [s[c].to_numpy(float) for c in names])
    y = s["score"].to_numpy(float)
    beta, se, r2 = ols_robust(X, y)
    sy = y.std(ddof=1)
    ols = []
    for j, name in enumerate(names, start=1):
        sx = X[:, j].std(ddof=1)
        lo, hi = beta[j] - Z95 * se[j], beta[j] + Z95 * se[j]
        ols.append({"name": name, "label": PREDICTORS[name], "coef": float(beta[j]), "se": float(se[j]),
                    "ci": [float(lo), float(hi)], "std_coef": float(beta[j] * sx / sy),
                    "std_ci": [float(lo * sx / sy), float(hi * sx / sy)],
                    "distinguishable": bool(lo > 0 or hi < 0)})
    return {"n": int(len(s)), "r2": r2, "buckets": buckets, "ols": ols,
            "facts": {"avg_delivery_days": float(s["delivery_days"].mean()),
                      "avg_late_days": float(s["late_days"].mean()),
                      "share_late": float((s["delay_days"] > 0).mean()),
                      "late_vs_delivery_days_corr": float(np.corrcoef(s["late_days"], s["delivery_days"])[0, 1]),
                      "avg_items": float(s["n_items"].mean()),
                      "freight_to_price": float(s["freight"].sum() / s["price"].sum()),
                      "avg_score": float(s["score"].mean())}}


# --------------------------------------------------------------------------
# 3. Does experience predict repeat purchase?
# --------------------------------------------------------------------------

def _rate_diff(a: pd.Series, b: pd.Series) -> dict:
    if len(a) == 0 or len(b) == 0:
        raise ValueError("Not enough customers in one of the two comparison groups.")
    p1, p2 = float(a.mean()), float(b.mean())
    se = np.sqrt(p1 * (1 - p1) / len(a) + p2 * (1 - p2) / len(b))
    d = p1 - p2
    return {"rate_a": p1, "rate_b": p2, "n_a": int(len(a)), "n_b": int(len(b)), "diff": d,
            "ci": [d - Z95 * se, d + Z95 * se], "distinguishable": bool(d - Z95 * se > 0 or d + Z95 * se < 0)}


def repeat_cohort(frame: pd.DataFrame, window=None, follow_up_days: int = 180) -> pd.DataFrame:
    """
    Repeat = the customer places another order within follow_up_days of their first.
    Cohort: first orders (delivered) placed early enough that the full follow-up lies
    inside the window, so recent customers are not mislabelled as non-repeaters.
    One row per customer with a boolean `repeat` column.
    """
    a, b = _window(window)
    start, end = a.start_time, b.end_time
    first = frame[frame["order_idx"] == 0].set_index("customer_unique_id")
    second = frame[frame["order_idx"] == 1].set_index("customer_unique_id")["order_purchase_timestamp"]
    first = first.assign(second_ts=second.reindex(first.index))
    first["repeat"] = (first["second_ts"] - first["order_purchase_timestamp"]) <= pd.Timedelta(days=follow_up_days)
    cohort = first[(first["order_purchase_timestamp"] >= start)
                   & (first["order_purchase_timestamp"] <= end - pd.Timedelta(days=follow_up_days))
                   & first["delivered"] & first["delay_days"].notna()]
    return cohort


def repeat_purchase_gaps(frame: pd.DataFrame, window=None, follow_up_days: int = 180) -> dict:
    """Repeat-rate differences between customers with a late vs on-time first delivery, and a low vs high first review."""
    cohort = repeat_cohort(frame, window, follow_up_days)
    late = cohort["delay_days"] > 0
    rated = cohort[cohort["score"].notna()]
    out = {
        "cohort_size": int(len(cohort)), "follow_up_days": follow_up_days,
        "overall_repeat_rate": float(cohort["repeat"].mean()),
        "late_vs_on_time": _rate_diff(cohort.loc[late, "repeat"], cohort.loc[~late, "repeat"]),
        "low_vs_high_score": _rate_diff(rated.loc[rated["score"] <= 2, "repeat"],
                                        rated.loc[rated["score"] >= 4, "repeat"]),
    }
    return out


# --------------------------------------------------------------------------
# 4. Seller level link
# --------------------------------------------------------------------------

def seller_delivery_link(frame: pd.DataFrame, items: pd.DataFrame, window=None, min_orders: int = 30,
                         n_boot: int = 2000, seed: int = 11) -> dict:
    f = _in_window(frame, window)
    f = f[f["delivered"] & f["delay_days"].notna() & f["score"].notna()]
    pairs = items[["order_id", "seller_id"]].drop_duplicates()
    m = pairs.merge(f[["order_id", "delay_days", "score"]], on="order_id")
    m["late"] = (m["delay_days"] > 0).astype(float)
    g = m.groupby("seller_id").agg(n=("order_id", "size"), late=("late", "mean"), score=("score", "mean"))
    g = g[g["n"] >= min_orders]
    rank = lambda s: s.rank().to_numpy()
    rho = float(np.corrcoef(rank(g["late"]), rank(g["score"]))[0, 1])
    rng = np.random.default_rng(seed)
    bs = []
    la, sc_ = rank(g["late"]), rank(g["score"])
    for _ in range(n_boot):
        i = rng.integers(0, len(g), len(g))
        bs.append(np.corrcoef(pd.Series(g["late"].to_numpy()[i]).rank(), pd.Series(g["score"].to_numpy()[i]).rank())[0, 1])
    lo, hi = np.nanpercentile(bs, [2.5, 97.5])
    return {"n_sellers": int(len(g)), "min_orders": min_orders, "spearman": rho,
            "ci": [float(lo), float(hi)], "distinguishable": bool(lo > 0 or hi < 0)}


# --------------------------------------------------------------------------
# All effects as a flat list
# --------------------------------------------------------------------------

def compute_effects(frame: pd.DataFrame, items: pd.DataFrame, window=None, n_boot: int = 2000) -> dict:
    dec = gmv_decomposition(frame, window, n_boot=n_boot)
    sat = delivery_to_satisfaction(frame, window)
    rep = repeat_purchase_gaps(frame, window)
    sel = seller_delivery_link(frame, items, window, n_boot=n_boot)
    eff: list[Effect] = []
    labels = {"orders": "Order volume", "completion": "Order completion", "aov": "Average order value"}
    for k, v in dec["factors"].items():
        eff.append(Effect(f"decomp_{k}", labels[k], "Net sales (GMV) movement", "identity", v["share"],
                          "share of month-to-month variance", v["ci"][0], v["ci"][1], dec["n_changes"],
                          "Exact log decomposition of net GMV (Orders x Completion x AOV)", True, EV_IDENTITY,
                          note="Describes this history, not a forecast. The interval resamples months."))
    for k, v in (dec["orders_split"] or {}).items():
        eff.append(Effect(f"split_{k}", f"{'First-time' if k == 'new' else 'Repeat'}-customer orders",
                          "Order volume movement", "identity", v["share"], "share of month-to-month variance",
                          v["ci"][0], v["ci"][1], dec["n_changes"], "Additive split of monthly orders",
                          True, EV_IDENTITY))
    for o in sat["ols"]:
        eff.append(Effect(f"sat_{o['name']}", PREDICTORS[o["name"]], "Review score", "association",
                          o["std_coef"], "score SD per 1 SD of the KPI", o["std_ci"][0], o["std_ci"][1], sat["n"],
                          "OLS, robust (HC1) standard errors", o["distinguishable"],
                          EV_MODEL, controls=", ".join(p for p in PREDICTORS if p != o["name"]),
                          note=f"Raw effect {o['coef']:+.4f} score points per unit."))
    for key, label in (("late_vs_on_time", "Late first delivery"), ("low_vs_high_score", "Low first review score")):
        v = rep[key]
        eff.append(Effect(f"repeat_{key}", label, "Repeat purchase within 180 days", "association", v["diff"],
                          "percentage points (as fraction)", v["ci"][0], v["ci"][1], v["n_a"] + v["n_b"],
                          "Difference in repeat rates, normal-approximation interval", v["distinguishable"],
                          EV_MODEL, note="Cohort restricted so the full follow-up is observed."))
    eff.append(Effect("seller_late_vs_score", "Seller late-delivery rate", "Seller average review score",
                      "association", sel["spearman"], "Spearman rho", sel["ci"][0], sel["ci"][1], sel["n_sellers"],
                      f"Rank correlation across sellers with {sel['min_orders']}+ orders, bootstrap interval",
                      sel["distinguishable"], EV_MODEL))
    return {"effects": eff, "decomposition": dec, "satisfaction": sat, "repeat": rep, "seller": sel}

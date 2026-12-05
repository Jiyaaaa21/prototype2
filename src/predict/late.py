"""
Late-delivery risk.

An order is "late" when it arrives more than LATE_DAYS after the date promised to the customer (the same definition the
rest of the twin uses). Only facts known when the order is placed are used: the seller's state, the customer's state,
the product category and the number of days promised for delivery.

Nothing is shown unless it has been tested on months the model never saw:
    train       earliest months       the model is fitted here
    calibrate   the 2 months after    recent months, used to anchor the risk bands to today's level
    test        the latest 3 months   everything reported is measured here

The model must rank orders better than a plain route table (seller state to customer state late rate), with a margin
larger than chance, and its risk bands must run in order on the test months (a dip smaller than the noise is tolerated). Whether it can also state an exact chance
is judged separately: its calibrated probabilities must beat simply quoting the recent late rate for every order.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy.stats import rankdata
from sklearn.linear_model import LogisticRegression

LATE_VERSION = "late-1.0"
LATE_DAYS = 3.0
TEST_MONTHS = 3
CAL_MONTHS = 2
MIN_TRAIN = 500            # fewer training orders than this: no model
MIN_LATE = 30              # fewer late orders than this in train or test: no model
MIN_ROUTE = 20             # a route needs this many training orders before its own rate is used by the baseline
TOP_CATEGORIES = 25
BANDS = 4
BAND_LABELS = ["Lowest", "Lower", "Higher", "Highest"]
C = 0.1                    # fixed in advance (regularisation strength)
N_BOOT = 300
SEED = 11
Z95 = 1.959963984540054


# ----------------------------------------------------------------------------------------------------------------- data
def build_table(orders, items, products, sellers, customers, translation, window: tuple[str, str]) -> pd.DataFrame:
    """One row per delivered order placed in the window, with only purchase-time facts plus the outcome."""
    o = orders[["order_id", "customer_id", "order_purchase_timestamp", "order_delivered_customer_date",
                "order_estimated_delivery_date", "order_status"]].copy()
    for c in ("order_purchase_timestamp", "order_delivered_customer_date", "order_estimated_delivery_date"):
        o[c] = pd.to_datetime(o[c])
    o = o[(o["order_status"] == "delivered") & o["order_delivered_customer_date"].notna()].copy()
    o["delay_days"] = (o["order_delivered_customer_date"] - o["order_estimated_delivery_date"]).dt.total_seconds() / 86400
    o["promised_days"] = (o["order_estimated_delivery_date"] - o["order_purchase_timestamp"]).dt.total_seconds() / 86400
    o["late"] = o["delay_days"] > LATE_DAYS
    o["month"] = o["order_purchase_timestamp"].dt.to_period("M")
    w0, w1 = pd.Period(window[0], "M"), pd.Period(window[1], "M")
    o = o[(o["month"] >= w0) & (o["month"] <= w1)]

    cat = products[["product_id", "product_category_name"]].merge(translation, on="product_category_name", how="left")
    cat["category"] = cat["product_category_name_english"].fillna(cat["product_category_name"]).fillna("uncategorised")
    first = (items.sort_values(["order_id", "order_item_id"]).drop_duplicates("order_id")[["order_id", "seller_id", "product_id"]]
             .merge(sellers[["seller_id", "seller_state"]], on="seller_id", how="left")
             .merge(cat[["product_id", "category"]], on="product_id", how="left"))
    first["category"] = first["category"].fillna("uncategorised")
    o = (o.merge(first[["order_id", "seller_state", "category"]], on="order_id", how="inner")
          .merge(customers[["customer_id", "customer_state"]], on="customer_id", how="left"))
    o = o.dropna(subset=["seller_state", "customer_state", "promised_days"])
    return o[["order_id", "month", "late", "promised_days", "seller_state", "customer_state", "category"]].reset_index(drop=True)


def split(table: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Time-ordered: test = last TEST_MONTHS months, calibrate = CAL_MONTHS before that, train = everything earlier."""
    months = sorted(table["month"].unique())
    if len(months) < TEST_MONTHS + CAL_MONTHS + 1:
        raise ValueError("not enough months")
    test_from, cal_from = months[-TEST_MONTHS], months[-TEST_MONTHS - CAL_MONTHS]
    m = table["month"]
    return table[m < cal_from], table[(m >= cal_from) & (m < test_from)], table[m >= test_from]


# ------------------------------------------------------------------------------------------------------------ baseline
class RouteBaseline:
    """The simple comparison: each seller-state to customer-state route's own late rate; the overall rate when a route is rare."""

    def __init__(self, train: pd.DataFrame, min_route: int = MIN_ROUTE) -> None:
        key = train["seller_state"] + ">" + train["customer_state"]
        g = train.groupby(key)["late"].agg(["sum", "size"])
        self.rate = {k: r["sum"] / r["size"] for k, r in g.iterrows() if r["size"] >= min_route}
        self.overall = float(train["late"].mean())

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        key = df["seller_state"] + ">" + df["customer_state"]
        return key.map(self.rate).fillna(self.overall).to_numpy(dtype=float)


# --------------------------------------------------------------------------------------------------------------- model
GROUPS = ("Route", "Product category", "Promised delivery time")


class LateModel:
    """Logistic regression on: promised days, same-state flag, seller state, customer state, product category."""

    def __init__(self, train: pd.DataFrame) -> None:
        self.sellers = sorted(train["seller_state"].unique())
        self.customers = sorted(train["customer_state"].unique())
        counts = train["category"].value_counts()
        self.categories = sorted(counts.index[:TOP_CATEGORIES])
        self.all_categories = sorted(counts.index)
        self.mean_days, self.std_days = float(train["promised_days"].mean()), float(train["promised_days"].std(ddof=0)) or 1.0
        self.min_days, self.max_days = float(train["promised_days"].min()), float(train["promised_days"].max())
        self.names = (["days"] + ["same"] + [f"s:{s}" for s in self.sellers] + [f"c:{c}" for c in self.customers]
                      + [f"k:{k}" for k in self.categories])
        self.group = ["Promised delivery time"] + ["Route"] * (1 + len(self.sellers) + len(self.customers)) + ["Product category"] * len(self.categories)
        x = self.matrix(train)
        self.mean_x = x.mean(axis=0)
        self.lr = LogisticRegression(C=C, max_iter=5000).fit(x, train["late"].astype(int))

    def matrix(self, df: pd.DataFrame) -> np.ndarray:
        cols = [((df["promised_days"] - self.mean_days) / self.std_days).to_numpy(float),
                (df["seller_state"] == df["customer_state"]).to_numpy(float)]
        cols += [(df["seller_state"] == s).to_numpy(float) for s in self.sellers]
        cols += [(df["customer_state"] == c).to_numpy(float) for c in self.customers]
        cols += [(df["category"] == k).to_numpy(float) for k in self.categories]
        return np.column_stack(cols)

    def score(self, df: pd.DataFrame) -> np.ndarray:
        """Log-odds of being late; higher is riskier."""
        return self.lr.decision_function(self.matrix(df))

    def contributions(self, df: pd.DataFrame) -> dict[str, float]:
        """For one order: how each group of facts moves the log-odds compared with the average training order."""
        x = self.matrix(df)[0] - self.mean_x
        w = self.lr.coef_[0] * x
        return {g: float(sum(v for v, gg in zip(w, self.group) if gg == g)) for g in GROUPS}


# ---------------------------------------------------------------------------------------------------------------- stats
def auc(y: np.ndarray, s: np.ndarray) -> float:
    """Area under the ROC curve: the chance a random late order is scored riskier than a random on-time order (ties count half)."""
    y = np.asarray(y, bool)
    n1, n0 = int(y.sum()), int((~y).sum())
    if n1 == 0 or n0 == 0:
        return float("nan")
    r = rankdata(s)
    return float((r[y].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def auc_difference_interval(y, a, b, n_boot: int = N_BOOT, seed: int = SEED) -> tuple[float, float]:
    """95% interval for auc(a) - auc(b) by resampling orders."""
    y, a, b = np.asarray(y, bool), np.asarray(a, float), np.asarray(b, float)
    rng = np.random.default_rng(seed)
    d = []
    for _ in range(n_boot):
        i = rng.integers(0, len(y), len(y))
        if y[i].all() or not y[i].any():
            continue
        d.append(auc(y[i], a[i]) - auc(y[i], b[i]))
    return float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))


def wilson(late: int, n: int) -> tuple[float, float]:
    """95% interval for a late rate from `late` out of `n` orders."""
    if n == 0:
        return float("nan"), float("nan")
    p, z2 = late / n, Z95 ** 2
    centre = (p + z2 / (2 * n)) / (1 + z2 / n)
    half = Z95 * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / (1 + z2 / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def brier(y, p) -> float:
    return float(np.mean((np.asarray(p, float) - np.asarray(y, float)) ** 2))


def _shift_to_mean(z: np.ndarray, target: float) -> float:
    """The constant added to log-odds so the average predicted chance equals `target`."""
    lo, hi = -20.0, 20.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if (1 / (1 + np.exp(-(z + mid)))).mean() < target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


# ---------------------------------------------------------------------------------------------------------- evaluation
@dataclass
class Band:
    label: str
    orders: int
    late: int
    rate: float
    low: float
    high: float


@dataclass
class LateResult:
    status: str                       # validated | not_better_than_baseline | insufficient_evidence
    reason: str | None
    periods: dict = field(default_factory=dict)       # train/calibrate/test -> (first month, last month, orders, late rate)
    auc_model: float | None = None
    auc_baseline: float | None = None
    auc_gain: tuple[float, float] | None = None       # 95% interval for model minus baseline
    cuts: list[float] = field(default_factory=list)   # band edges on the model score, from the calibration months
    bands: list[Band] = field(default_factory=list)   # observed on the test months
    bands_ordered: bool = False
    brier_model: float | None = None                  # after shifting to the calibration months' late rate
    brier_flat: float | None = None                   # quoting the calibration months' late rate for every order
    brier_baseline: float | None = None
    probabilities_reliable: bool = False
    shift: float | None = None
    mean_predicted: float | None = None               # calibrated, on the test months
    model: LateModel | None = None
    test_rate: float | None = None


def band_of(score, cuts: list[float]):
    return np.searchsorted(np.asarray(cuts), score, side="right")


def bands_in_order(bands: list[Band]) -> bool:
    """
    Each band's late rate is at least the one below it, except where a dip is within the noise (the two 95% intervals overlap);
    and the top band is clearly above the bottom band (their intervals do not overlap).
    """
    if any(b.orders == 0 for b in bands):
        return False
    steps = all(bands[i + 1].rate >= bands[i].rate or bands[i + 1].high >= bands[i].low for i in range(len(bands) - 1))
    return steps and bands[-1].low > bands[0].high


def evaluate(table: pd.DataFrame) -> LateResult:
    try:
        train, cal, test = split(table)
    except ValueError:
        return LateResult("insufficient_evidence", "There are too few months of delivered orders to hold back test months.")
    periods = {name: (str(d["month"].min()), str(d["month"].max()), int(len(d)), float(d["late"].mean()) if len(d) else None)
               for name, d in (("train", train), ("calibrate", cal), ("test", test))}
    if len(train) < MIN_TRAIN or min(int(train["late"].sum()), int(test["late"].sum()), int(cal["late"].sum())) < MIN_LATE:
        return LateResult("insufficient_evidence", "There are too few late orders to learn from and test fairly.", periods)

    model = LateModel(train)
    base = RouteBaseline(train)
    y = test["late"].to_numpy(bool)
    z_test, z_cal = model.score(test), model.score(cal)
    b_test = base.predict(test)
    a_model, a_base = auc(y, z_test), auc(y, b_test)
    gain = auc_difference_interval(y, z_test, b_test)

    cuts = [float(q) for q in np.quantile(z_cal, np.linspace(0, 1, BANDS + 1)[1:-1])]
    idx = band_of(z_test, cuts)
    bands = []
    for i in range(BANDS):
        m = idx == i
        n, late = int(m.sum()), int(y[m].sum())
        lo, hi = wilson(late, n)
        bands.append(Band(BAND_LABELS[i], n, late, late / n if n else float("nan"), lo, hi))
    ordered = bands_in_order(bands)

    cal_rate = float(cal["late"].mean())
    shift = _shift_to_mean(z_cal, cal_rate)
    p_model = 1 / (1 + np.exp(-(z_test + shift)))
    brier_model, brier_flat = brier(y, p_model), brier(y, np.full(len(y), cal_rate))
    res = LateResult("validated", None, periods, a_model, a_base, gain, cuts, bands, ordered, brier_model, brier_flat,
                     brier(y, b_test), brier_model < brier_flat, shift, float(p_model.mean()), model, float(y.mean()))
    if not (gain[0] > 0 and ordered):
        res.status = "not_better_than_baseline"
        res.reason = ("The model did not rank orders clearly better than the route table." if not gain[0] > 0
                      else "The model's risk bands did not run in order on the test months.")
    return res


# -------------------------------------------------------------------------------------------------------------- rankings
def rank_groups(table: pd.DataFrame, key: pd.Series, min_orders: int, recent_months: int = 3, top: int = 10) -> list[dict]:
    """
    Groups ordered by the LOW end of their late-rate interval, so a group with few orders cannot top the list on luck.
    Each row: orders, late orders, late rate, 95% interval, and the late rate in the latest `recent_months` months.
    """
    last = table["month"].max()
    recent = table["month"] > last - recent_months
    out = []
    for k, g in table.groupby(key.reindex(table.index)):
        n, late = len(g), int(g["late"].sum())
        if n < min_orders:
            continue
        lo, hi = wilson(late, n)
        rg = g[g["month"] > last - recent_months]
        out.append({"key": str(k), "orders": n, "late": late, "rate": late / n, "low": lo, "high": hi,
                    "recent_orders": int(len(rg)), "recent_rate": float(rg["late"].mean()) if len(rg) else None})
    out.sort(key=lambda r: (-r["low"], -r["orders"], r["key"]))
    return out[:top]

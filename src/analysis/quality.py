"""
Product and seller quality: the part of customer experience that delivery does not explain.

A delivered order with a review is "low" when its average review is LOW_STARS or fewer. Orders that arrived on time
(on or before the estimate) and still got a low review are the quality issues: the product, the listing or the seller,
not the delivery. Everything here is measured from the reviews known at the twin clock month.

  * split     - low reviews from late deliveries vs on-time deliveries, and the issue rate (low share of on-time orders);
  * reasons   - complaint reasons in the review comments of the on-time low reviews, by fixed Portuguese keyword rules
                (a comment can give more than one reason; comments that match no rule are counted as "other");
  * hotspots  - sellers and categories whose issue rate is clearly above the typical rate (one-sided binomial test,
                p < P_CUT, minimum order counts), with their extra low reviews over the typical rate;
  * fix       - the "fix problem sellers" lever: a chosen share of the flagged sellers' extra low reviews goes away
                (assumption: the size of the fix is not in the data). Stars rise because those reviews move to the
                average of the on-time reviews that were not low. Repeat orders: in Olist a low review on an on-time
                first order is not followed by measurably fewer repeat orders (Fisher test), so no repeat effect is added.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.stats import binom

LOW_STARS = 2
P_CUT = 0.001
SELLER_MIN = 30
CATEGORY_MIN = 200
TOP = 8

REASONS = (
    ("not_received", "Not received", r"nao (recebi|chegou|foi entregue)|ainda nao (recebi|chegou)|nunca (recebi|chegou)"),
    ("wrong_item", "Wrong or different item", r"diferente|errad|trocad|outro produto|nao era o|nao e o (produto|que)"),
    ("missing", "Missing items", r"faltando|falt(ou|a) |incomplet|so (veio|recebi|chegou) |apenas (um|uma|1)|somente (um|uma|1)|veio (so|apenas)"),
    ("defect", "Defective or damaged", r"defeit|quebrad|danific|nao funciona|parou de funcionar|estragad|amassad|rasgad|riscad|vazad"),
    ("poor_quality", "Poor quality", r"qualidade|pessim|ruim|fragil|frageis|fraco|vagabund|mal acabad"),
)
_RX = [(k, re.compile(p)) for k, _, p in REASONS]


def _plain(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def quality_frame(data: dict, months: list[str] | None = None) -> pd.DataFrame:
    """Delivered, reviewed orders: month, late, score, low, comment, seller (first item), seller state, category.
    `months`: only these purchase months (faster when only a recent window is needed)."""
    o = data["orders"]
    o = o[(o["order_status"] == "delivered") & o["order_delivered_customer_date"].notna()
          & o["order_estimated_delivery_date"].notna()].copy()
    o["month"] = pd.to_datetime(o["order_purchase_timestamp"]).dt.to_period("M").astype(str)
    if months is not None:
        o = o[o["month"].isin(months)]
    o["late"] = pd.to_datetime(o["order_delivered_customer_date"]) > pd.to_datetime(o["order_estimated_delivery_date"])
    r = data["reviews"]
    score = r.groupby("order_id")["review_score"].mean()
    o["score"] = o["order_id"].map(score)
    o = o[o["score"].notna()]
    o["low"] = o["score"] <= LOW_STARS
    # comments are only read for low reviews: join them for those orders alone (a Python join over every order is slow)
    c = r[r["order_id"].isin(o.loc[o["low"], "order_id"]) & r["review_comment_message"].notna()]
    text = c.groupby("order_id")["review_comment_message"].agg(lambda s: " ".join(map(str, s)))
    o["comment"] = o["order_id"].map(text)
    first = data["items"].sort_values("order_item_id").drop_duplicates("order_id")[["order_id", "seller_id", "product_id"]]
    o = o.merge(first, on="order_id", how="left")
    cat = data["products"].set_index("product_id")["product_category_name"]
    if "translation" in data:
        tr = data["translation"].set_index("product_category_name")["product_category_name_english"]
        cat = cat.map(tr).fillna(cat)
    o["category"] = o["product_id"].map(cat).fillna("unknown")
    if "sellers" in data:
        o["seller_state"] = o["seller_id"].map(data["sellers"].set_index("seller_id")["seller_state"])
    else:
        o["seller_state"] = None
    return o[["order_id", "month", "late", "score", "low", "comment", "seller_id", "seller_state", "category"]].reset_index(drop=True)


def _in(q: pd.DataFrame, months: list[str]) -> pd.DataFrame:
    return q[q["month"].isin(months)]


def split(q: pd.DataFrame, months: list[str]) -> dict:
    g = _in(q, months)
    late, on = g[g["late"]], g[~g["late"]]
    low_late, low_on = int(late["low"].sum()), int(on["low"].sum())
    total = low_late + low_on
    return {"reviewed": int(len(g)), "on_time": int(len(on)), "late": int(len(late)),
            "low_late": low_late, "low_on_time": low_on,
            "share_on_time": low_on / total if total else 0.0,
            "issue_rate": float(on["low"].mean()) if len(on) else np.nan,
            "late_low_rate": float(late["low"].mean()) if len(late) else np.nan}


def issue_rate(q: pd.DataFrame, months: list[str]) -> float:
    on = _in(q, months)
    on = on[~on["late"]]
    return float(on["low"].mean()) if len(on) else np.nan


def reasons(q: pd.DataFrame, months: list[str]) -> dict:
    g = _in(q, months)
    g = g[~g["late"] & g["low"]]
    texts = g["comment"].dropna().map(_plain)
    hits = {k: texts.map(lambda t, rx=rx: bool(rx.search(t))) for k, rx in _RX}
    any_hit = pd.concat(hits.values(), axis=1).any(axis=1) if len(texts) else pd.Series(dtype=bool)
    rows = [{"key": k, "label": lab, "orders": int(hits[k].sum())} for k, lab, _ in REASONS]
    rows.sort(key=lambda r: -r["orders"])
    return {"low_on_time": int(len(g)), "with_comment": int(len(texts)),
            "other": int((~any_hit).sum()) if len(texts) else 0, "no_comment": int(len(g) - len(texts)), "reasons": rows}


def _flagged(on: pd.DataFrame, by: str, min_n: int) -> tuple[pd.DataFrame, float]:
    base = float(on["low"].mean()) if len(on) else 0.0
    g = on.groupby(by).agg(orders=("low", "size"), low=("low", "sum"))
    g = g[g["orders"] >= min_n].copy()
    if g.empty or base <= 0:
        return g.assign(rate=[], p=[], excess=[]).iloc[0:0], base
    g["rate"] = g["low"] / g["orders"]
    g["p"] = binom.sf(g["low"] - 1, g["orders"], base)
    g["excess"] = g["low"] - g["orders"] * base
    return g[(g["p"] < P_CUT) & (g["rate"] > base)].sort_values("excess", ascending=False), base


def _label_seller(sid: str, state) -> str:
    return f"Seller {sid[:6]}" + (f" ({state})" if isinstance(state, str) else "")


def _label_category(c: str) -> str:
    return c.replace("_", " ").capitalize()


def hotspots(q: pd.DataFrame, months: list[str]) -> dict:
    """Sellers and categories with clearly more low reviews on on-time orders than typical."""
    on = _in(q, months)
    on = on[~on["late"]]
    out = {"typical_rate": float(on["low"].mean()) if len(on) else 0.0}
    state = on.drop_duplicates("seller_id").set_index("seller_id")["seller_state"]
    for by, min_n, label in (("seller_id", SELLER_MIN, lambda k: _label_seller(k, state.get(k))),
                             ("category", CATEGORY_MIN, _label_category)):
        f, base = _flagged(on, by, min_n)
        low_total = on["low"].sum()
        out[by] = {
            "flagged": int(len(f)),
            "order_share": float(on[by].isin(f.index).mean()) if len(on) else 0.0,
            "low_share": float(on.loc[on[by].isin(f.index), "low"].sum() / low_total) if low_total else 0.0,
            "excess": float(f["excess"].sum()),
            "rows": [{"id": str(k), "name": label(k), "orders": int(r.orders), "low": int(r.low), "rate": float(r.rate),
                      "excess": float(r.excess)} for k, r in f.head(TOP).iterrows()],
        }
    return out


@dataclass(frozen=True)
class FixResult:
    share: float
    issue_rate_base: float
    issue_rate_new: float
    stars_shift: float          # change in the average review score of all reviewed deliveries
    removed: float              # low reviews avoided over the window
    sellers: int


def fix_sellers(q: pd.DataFrame, months: list[str], share: float) -> FixResult:
    """A share (0..1) of the flagged sellers' extra low reviews on on-time orders goes away."""
    g = _in(q, months)
    on = g[~g["late"]]
    f, _ = _flagged(on, "seller_id", SELLER_MIN)
    removed = float(share * f["excess"].clip(lower=0).sum())
    base_rate = float(on["low"].mean()) if len(on) else 0.0
    new_rate = (on["low"].sum() - removed) / len(on) if len(on) else 0.0
    ok = on.loc[~on["low"], "score"]
    bad = on.loc[on["low"] & on["seller_id"].isin(f.index), "score"]
    lift = float(ok.mean() - bad.mean()) if len(ok) and len(bad) else 0.0
    shift = removed * lift / len(g) if len(g) else 0.0
    return FixResult(share, base_rate, float(new_rate), shift, removed, int(len(f)))

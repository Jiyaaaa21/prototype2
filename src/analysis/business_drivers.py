"""
What drives sales: the driver tree, what moved net sales, a driver simulator and rule-based advice.

Driver tree (an exact identity on the order table):
    net sales        = orders x completion x order value
    orders           = first-time orders + repeat orders
    order value      = items per order x price per item
    service branch   = delivery days -> share of late deliveries -> review stars (measured link, src.twin.operations)
Definitions: orders = all orders placed; completed = not canceled/unavailable and with items; completion =
completed / orders; net sales = item value of completed orders; order value = net sales / completed orders.
Service measures use delivered orders and, at a clock month that is not settled yet, the window ending the month before.

What moved net sales: the log change of net sales splits exactly into the log changes of its three factors; each
factor's share of the total is reported, and its contribution in percentage points of the total change.

Simulator: changes to the drivers recompute net sales through the identity. A price change also moves orders through
the approved demand response (outlay factor ** elasticity, src.control.plant); faster delivery re-bands real
deliveries (src.twin.operations). Results are for the latest three months, as an "if this had been different" view.

Advice: fixed rules on the computed numbers (see `advise`); every card carries its evidence label and, for published
research, its source.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from src.twin import feed
from src.twin.operations import deliver_faster

PERIOD = 3
SOURCE_SHIPPING = ("Lewis, Singh and Fay (2006), Marketing Science 25(1): shoppers are very sensitive to delivery "
                   "charges, which affect both whether they order and how much; free delivery above an order-size "
                   "threshold raised sales.")


def periods(as_of: str) -> dict[str, list[str]]:
    """Latest three months and the three before, for sales measures and (settled) service measures."""
    now = pd.Period(feed.window_end(as_of), "M")
    settled = now if pd.Period(as_of, "M") > now else now - 1
    span = lambda end: [str(end - k) for k in range(PERIOD - 1, -1, -1)]
    return {"cur": span(now), "prev": span(now - PERIOD), "svc_cur": span(settled), "svc_prev": span(settled - PERIOD)}


def _kept(g: pd.DataFrame) -> pd.Series:
    return ~g["order_status"].isin(["canceled", "unavailable"]) & g["has_items"]


def sales_measures(frame: pd.DataFrame, months: list[str]) -> dict[str, float]:
    g = frame[frame["month"].astype(str).isin(months)]
    k = _kept(g)
    done = int(k.sum())
    net = float(g.loc[k, "price"].sum())
    items = float(g.loc[k, "n_items"].sum())
    first = int((g["order_idx"] == 0).sum())
    return {"orders": float(len(g)), "first_orders": float(first), "repeat_orders": float(len(g) - first),
            "completion": done / len(g) if len(g) else np.nan, "net_sales": net,
            "order_value": net / done if done else np.nan, "items_per_order": items / done if done else np.nan,
            "price_per_item": net / items if items else np.nan,
            "freight_ratio": float(g.loc[k, "freight"].sum()) / net if net else np.nan}


def service_measures(frame: pd.DataFrame, months: list[str]) -> dict[str, float]:
    g = frame[frame["month"].astype(str).isin(months) & frame["delivered"] & frame["delay_days"].notna()]
    return {"delivery_days": float(g["delivery_days"].mean()) if len(g) else np.nan,
            "late_share": float((g["delay_days"] > 0).mean()) if len(g) else np.nan,
            "stars": float(g["score"].mean()) if g["score"].notna().any() else np.nan}


def split(cur: dict, prev: dict) -> dict:
    """Exact log split of the net-sales change into orders, completion and order value (shares sum to 1)."""
    parts = {k: float(np.log(cur[k] / prev[k])) for k in ("orders", "completion", "order_value")}
    total = float(np.log(cur["net_sales"] / prev["net_sales"]))
    change = cur["net_sales"] / prev["net_sales"] - 1
    shares = {k: (v / total if total else 0.0) for k, v in parts.items()}
    d_orders = cur["orders"] - prev["orders"]
    order_parts = {k: ((cur[k] - prev[k]) / d_orders if d_orders else 0.0) for k in ("first_orders", "repeat_orders")}
    value_parts = {k: float(np.log(cur[k] / prev[k])) for k in ("items_per_order", "price_per_item")}
    return {"change": change, "shares": shares, "points": {k: s * change for k, s in shares.items()},
            "orders_split": order_parts, "value_split": value_parts}


@dataclass(frozen=True)
class SimChanges:
    new_customers_pct: float = 0.0      # first-time orders
    repeat_pct: float = 0.0             # repeat orders
    items_pct: float = 0.0              # items per order
    price_pct: float = 0.0              # price per item (customers react through the demand response)
    completion_pts: float = 0.0         # percentage points of orders completed
    faster_days: float = 0.0
    fix_sellers_pct: float = 0.0       # share of the problem sellers' extra low reviews removed (analysis.quality)


def simulate(cur: dict, svc: dict, recent: pd.DataFrame, band: np.ndarray, elasticity: float, ch: SimChanges,
             quality=None) -> dict:
    """`quality`: a callable share -> analysis.quality.FixResult over the same months, or None."""
    """The latest three months recomputed through the driver tree with the given changes."""
    fr = cur["freight_ratio"]
    f = ((1 + ch.price_pct / 100) + fr) / (1 + fr)            # what customers pay, items + delivery, relative to today
    demand = f ** elasticity
    orders = (cur["first_orders"] * (1 + ch.new_customers_pct / 100) + cur["repeat_orders"] * (1 + ch.repeat_pct / 100)) * demand
    completion = min(cur["completion"] + ch.completion_pts / 100, 1.0)
    value = cur["order_value"] * (1 + ch.items_pct / 100) * (1 + ch.price_pct / 100)
    net = orders * completion * value
    fast = deliver_faster(recent, ch.faster_days, band)
    fix = quality(ch.fix_sellers_pct / 100) if quality is not None else None
    q_shift = fix.stars_shift if fix is not None else 0.0
    return {"orders": [cur["orders"], orders], "completion": [cur["completion"], completion],
            "order_value": [cur["order_value"], value], "net_sales": [cur["net_sales"], net],
            "net_change": net / cur["net_sales"] - 1,
            "late_share": [fast.late_share_base, fast.late_share_new],
            "stars": [svc["stars"], min(svc["stars"] + fast.satisfaction_shift + q_shift, 5.0)],
            "issue_rate": [fix.issue_rate_base, fix.issue_rate_new] if fix is not None else None}


SENSITIVITY = (
    ("new", "10% more new customers", SimChanges(new_customers_pct=10)),
    ("repeat", "10% more repeat orders", SimChanges(repeat_pct=10)),
    ("items", "10% more items per order", SimChanges(items_pct=10)),
    ("price_up", "10% higher prices", SimChanges(price_pct=10)),
    ("price_down", "10% lower prices", SimChanges(price_pct=-10)),
    ("cancel", "Half of cancellations avoided", None),
    ("faster", "Deliver 3 days faster", SimChanges(faster_days=3)),
)


def sensitivity(cur: dict, svc: dict, recent: pd.DataFrame, band: np.ndarray, elasticity: float) -> list[dict]:
    """Net sales and stars after each typical change, largest net-sales effect first."""
    rows = []
    for key, label, ch in SENSITIVITY:
        if ch is None:
            ch = SimChanges(completion_pts=(1 - cur["completion"]) * 50)
        r = simulate(cur, svc, recent, band, elasticity, ch)
        evidence = "Published research" if key.startswith("price") else "Measured" if key == "faster" else "Arithmetic"
        rows.append({"key": key, "label": label, "net_change": r["net_change"], "net_sales": r["net_sales"][1] - r["net_sales"][0],
                     "stars_change": r["stars"][1] - r["stars"][0], "evidence": evidence})
    return sorted(rows, key=lambda x: -abs(x["net_change"]))


# ------------------------------------------------------------------ advice (fixed rules)
STEADY = 0.03          # a net-sales change smaller than this is "steady"
SERVICE_PTS = 0.02     # a late-share move of two points or more is reported
FREIGHT_PTS = 0.01     # a delivery-charge move of one point of price or more is reported
REPEAT_LOW = 0.10      # repeat orders under this share of all orders
CONCENTRATED = 0.50    # top 10% of sellers above this share of net sales

DRIVER_WORDS = {"orders": "fewer orders", "completion": "more cancellations", "order_value": "smaller orders"}
DRIVER_WORDS_UP = {"orders": "more orders", "completion": "fewer cancellations", "order_value": "bigger orders"}


def _pct(v: float, d: int = 1) -> str:
    return f"{v * 100:.{d}f}%"


def _signed(v: float, d: int = 1) -> str:
    return f"{v * 100:+.{d}f}%"


def advise(cur: dict, prev: dict, svc_cur: dict, svc_prev: dict, sp: dict, sens: list[dict], band: np.ndarray,
           top_seller_share: float | None) -> list[dict]:
    cards = []
    ch = sp["change"]
    main = max(sp["shares"], key=lambda k: sp["shares"][k])      # the factor that carried most of the change, in its direction
    if abs(ch) >= STEADY:
        down = ch < 0
        names = {"orders": "orders", "completion": "completed orders", "order_value": "order value"}
        parts = [f"{names[k]} {sp['points'][k] * 100:+.1f} pts"
                 for k in sorted(sp["points"], key=lambda k: -abs(sp["points"][k])) if abs(sp["points"][k]) >= 0.001]
        action = {"orders": f"Focus on winning customers, not basket size: {_pct(cur['first_orders'] / cur['orders'], 0)} of orders are first purchases.",
                  "order_value": "Grow the basket: test bundles or free delivery above an order size.",
                  "completion": "Cut cancellations: look at the sellers and categories with the most canceled orders."}[main]
        cards.append({"id": "sales", "tone": "bad" if down else "good",
                      "title": f"Net sales {'down' if down else 'up'} {_pct(abs(ch))}",
                      "finding": f"Of the {_signed(ch)}: " + ", ".join(parts) + ".", "action": action if down else "Keep doing what drives it: " + DRIVER_WORDS_UP[main] + ".",
                      "evidence": "Arithmetic", "source": None, "link": None})
    else:
        cards.append({"id": "sales", "tone": "info", "title": f"Net sales steady ({_signed(ch)})",
                      "finding": f"Orders {_signed(cur['orders'] / prev['orders'] - 1)}, order value {_signed(cur['order_value'] / prev['order_value'] - 1)}.",
                      "action": "Look for growth in the drivers below.", "evidence": "Arithmetic", "source": None, "link": None})

    dl = svc_cur["late_share"] - svc_prev["late_share"]
    if dl <= -SERVICE_PTS:
        cards.append({"id": "service", "tone": "good", "title": "Delivery much better",
                      "finding": f"Late deliveries {_pct(svc_prev['late_share'])} → {_pct(svc_cur['late_share'])}, "
                                 f"delivery time {svc_prev['delivery_days']:.1f} → {svc_cur['delivery_days']:.1f} days, "
                                 f"stars {svc_prev['stars']:.2f} → {svc_cur['stars']:.2f}.",
                      "action": "Delivery is not what holds sales back now; keep it at this level." if ch < 0 else "Keep delivery at this level.",
                      "evidence": "Measured", "source": None, "link": None})
    elif dl >= SERVICE_PTS:
        cards.append({"id": "service", "tone": "bad", "title": "Late deliveries rising",
                      "finding": f"Late deliveries {_pct(svc_prev['late_share'])} → {_pct(svc_cur['late_share'])}; orders more than 7 days late "
                                 f"average {band[3]:.1f} stars against {band[0]:.1f} on time.",
                      "action": "Act on the sellers and routes with the most late orders.",
                      "evidence": "Measured", "source": None, "link": {"label": "Late-delivery risk", "path": "/predictive"}})

    dfr = cur["freight_ratio"] - prev["freight_ratio"]
    if dfr >= FREIGHT_PTS:
        cards.append({"id": "freight", "tone": "watch", "title": f"Delivery charge up to {_pct(cur['freight_ratio'])} of price",
                      "finding": f"From {_pct(prev['freight_ratio'])} three months earlier, while orders changed {_signed(cur['orders'] / prev['orders'] - 1)}. "
                                 "Shoppers are very sensitive to delivery charges.",
                      "action": "Test a lower delivery charge or free delivery above an order size.",
                      "evidence": "Published research", "source": SOURCE_SHIPPING,
                      "link": {"label": "Try it in What-If", "path": "/what-if"}})

    rep = cur["repeat_orders"] / cur["orders"]
    if rep < REPEAT_LOW:
        r10 = next((s for s in sens if s["key"] == "repeat"), None)
        cards.append({"id": "repeat", "tone": "info", "title": f"Only {_pct(rep)} of orders from returning customers",
                      "finding": f"Growth depends on new customers; 10% more repeat orders would add {_signed(r10['net_change'], 2)} to net sales."
                                 if r10 else "Growth depends on new customers.",
                      "action": "Retention is untapped: a simple re-purchase offer after delivery is a low-cost test.",
                      "evidence": "Measured", "source": None, "link": None})

    if top_seller_share is not None and top_seller_share >= CONCENTRATED:
        cards.append({"id": "sellers", "tone": "watch", "title": f"Top 10% of sellers make {_pct(top_seller_share, 0)} of sales",
                      "finding": "A problem at a few large sellers would show quickly in total sales.",
                      "action": "Watch the largest sellers' delivery and stock closely.",
                      "evidence": "Measured", "source": None, "link": None})
    order = {"bad": 0, "watch": 1, "good": 2, "info": 3}
    return sorted(cards, key=lambda c: order[c["tone"]])


def top_seller_share(frame: pd.DataFrame, items: pd.DataFrame, months: list[str]) -> float | None:
    g = frame[frame["month"].astype(str).isin(months)]
    ids = set(g.loc[_kept(g), "order_id"])
    it = items[items["order_id"].isin(ids)]
    if it.empty:
        return None
    by = it.groupby("seller_id")["price"].sum().sort_values(ascending=False)
    n = max(1, int(np.ceil(len(by) * 0.10)))
    return float(by.iloc[:n].sum() / by.sum())


def monthly_series(frame: pd.DataFrame, months: list[str]) -> dict[str, list[tuple[str, float]]]:
    out: dict[str, list[tuple[str, float]]] = {}
    for m in months:
        s = sales_measures(frame, [m])
        v = service_measures(frame, [m])
        for k, x in {**s, **v}.items():
            if x is not None and np.isfinite(x):
                out.setdefault(k, []).append((m, float(x)))
    return out

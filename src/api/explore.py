"""
Explore: the interactive reads behind the dashboard.

  * GET /api/explore/month?month=&as_of=        one month in detail, from what was known at the clock month;
  * GET /api/explore/period?start=&end=&as_of=  the six key numbers for a chosen period against the period before it
                                                (same length), using the KPI engine's own formulas;
  * GET /api/explore/filters                    the categories and states a Business Performance slice can use;
  * slice_data()                                the data restricted to one category, customer state and/or seller state,
                                                used by the Performance and driver endpoints when a slice is chosen.

A slice keeps an order when its customer is in the customer state and it has at least one item in the category from
a seller in the seller state; only those items are kept, so sales are the slice's own sales.
"""
from __future__ import annotations

import threading
from collections import OrderedDict
from typing import Callable

import numpy as np
import pandas as pd

from src.analysis.quality import _label_category
from src.api.overview import clean
from src.api.service import NotReady
from src.api.twin import _label
from src.kpi.engine import KPIEngine
from src.twin import feed
from src.data_governance import schema as sc

EXPLORE_VERSION = "explore-1.0"
TOP = 5
FEW_ORDERS = 300          # a slice with fewer orders in its latest 3 months is marked as thin
KEYS = (("gmv", "Total sales (GMV)", "BRL", "relative", True), ("orders", "Orders", "count", "relative", True),
        ("aov", "Average order value", "BRL", "relative", True),
        ("cancellation_rate", "Cancellation rate", "ratio", "absolute", False),
        ("on_time_rate", "On-time delivery", "ratio", "absolute", True),
        ("satisfaction", "Customer satisfaction", "score", "absolute", True))


class BadExplore(ValueError):
    pass


def _cat_name(data: dict) -> pd.Series:
    cat = data["products"].set_index("product_id")["product_category_name"]
    if "translation" in data:
        tr = data["translation"].set_index("product_category_name")["product_category_name_english"]
        cat = cat.map(tr).fillna(cat)
    return cat.fillna("unknown")


def slice_data(data: dict, category: str | None = None, customer_state: str | None = None,
               seller_state: str | None = None) -> dict:
    """The data restricted to a slice (see the module note). With no filter the input is returned unchanged."""
    if not (category or customer_state or seller_state):
        return data
    items = data["items"]
    if category:
        items = items[items["product_id"].map(_cat_name(data)) == category]
    if seller_state:
        st = data["sellers"].set_index("seller_id")["seller_state"]
        items = items[items["seller_id"].map(st) == seller_state]
    orders = data["orders"]
    if customer_state:
        cs = data["customers"].set_index("customer_id")["customer_state"]
        orders = orders[orders["customer_id"].map(cs) == customer_state]
    if category or seller_state:
        orders = orders[orders["order_id"].isin(set(items["order_id"]))]
    ids = set(orders["order_id"])
    out = dict(data)
    out["orders"] = orders.copy()
    out["items"] = items[items["order_id"].isin(ids)].copy()
    for key in ("payments", "reviews"):
        if key in data:
            out[key] = data[key][data[key]["order_id"].isin(ids)].copy()
    out["customers"] = data["customers"][data["customers"]["customer_id"].isin(set(orders["customer_id"]))].copy()
    return out


def slice_label(category: str | None, customer_state: str | None, seller_state: str | None) -> str | None:
    parts = []
    if category:
        parts.append(_label_category(category))
    if customer_state:
        parts.append(f"customers in {customer_state}")
    if seller_state:
        parts.append(f"sellers in {seller_state}")
    return ", ".join(parts) if parts else None


def slice_size(data: dict, end: str = sc.RELIABLE_WINDOW_END) -> int:
    """Orders placed in the latest 3 months of the reliable window."""
    m = pd.to_datetime(data["orders"]["order_purchase_timestamp"]).dt.to_period("M")
    e = pd.Period(end, "M")
    return int(((m > e - 3) & (m <= e)).sum())


def _change(kind: str, c, p):
    if c is None or p is None:
        return None
    if kind == "relative":
        return None if not p else c / p - 1
    return c - p


class ExploreService:
    def __init__(self, loader: Callable[[], dict]) -> None:
        self._loader = loader
        self._lock = threading.Lock()
        self._state, self._detail = "preparing", None
        self._data = None
        self._engines: OrderedDict[str, tuple] = OrderedDict()
        self._months: dict[tuple, dict] = {}
        self._perf: OrderedDict[tuple, dict] = OrderedDict()
        self._thread: threading.Thread | None = None
        self._done = threading.Event()

    def start(self) -> None:
        with self._lock:
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="explore", daemon=True)
                self._thread.start()

    def wait(self, timeout: float | None = None) -> bool:
        return self._done.wait(timeout)

    def _run(self) -> None:
        try:
            data = self._loader()
            with self._lock:
                self._data, self._state = data, "ready"
        except Exception as exc:                 # noqa: BLE001 - reported to the client
            with self._lock:
                self._state, self._detail = "failed", f"{type(exc).__name__}: {exc}"
        finally:
            self._done.set()

    def _ready(self) -> dict:
        with self._lock:
            if self._state != "ready":
                raise NotReady(self._state, self._detail)
            return self._data

    def data(self) -> dict:
        return self._ready()

    def _stop(self, as_of: str | None) -> tuple[str, str, dict]:
        data = self._ready()
        stop = as_of or feed.LATEST
        if stop != feed.LATEST and stop not in feed.clock_stops(data):
            raise KeyError(f"The twin clock has no month {as_of}.")
        month = feed.resolve(stop, data)
        return stop, month, data

    def _engine(self, month: str, data: dict):
        if month not in self._engines:
            known = feed.known_at(data, month)
            end = feed.window_end(month)
            eng = KPIEngine(known["orders"], known["items"], known["reviews"], window=(sc.RELIABLE_WINDOW_START, end))
            self._engines[month] = (eng, known, end)
            while len(self._engines) > 6:
                self._engines.popitem(last=False)
        return self._engines[month]

    # ------------------------------------------------------------ a chosen period vs the one before
    def period(self, start: str, end: str, as_of: str | None) -> dict:
        stop, month, data = self._stop(as_of)
        eng, _, last = self._engine(month, data)
        w0, w1 = eng.window
        try:
            a, b = pd.Period(start, "M"), pd.Period(end, "M")
        except ValueError as exc:
            raise BadExplore("Months are written as YYYY-MM.") from exc
        if a > b:
            a, b = b, a
        if a < w0 or b > w1:
            raise BadExplore(f"Choose months between {_label(str(w0))} and {_label(str(w1))}.")
        n = (b - a).n + 1
        pa, pb = a - n, a - 1
        cur = eng._metrics(eng._in(a, b))
        prev = eng._metrics(eng._in(pa, pb)) if pa >= w0 else None
        rows = []
        for key, name, unit, kind, hib in KEYS:
            c = cur[key]
            p = prev[key] if prev else None
            rows.append({"key": key, "name": name, "unit": unit, "change_kind": kind, "higher_is_better": hib,
                         "current": c, "previous": p, "change": _change(kind, c, p)})
        lab = lambda x, y: _label(str(x)) if x == y else f"{_label(str(x))} to {_label(str(y))}"
        return clean({"as_of": stop, "start": str(a), "end": str(b), "months": n,
                      "label": lab(a, b), "previous_label": lab(pa, pb) if prev else None,
                      "previous_reason": None if prev else f"There is no full {n}-month period before {_label(str(a))} in the data.",
                      "kpis": rows})

    # ------------------------------------------------------------ one month in detail
    def month(self, month_: str, as_of: str | None) -> dict:
        stop, month, data = self._stop(as_of)
        key = (month, month_)
        if key in self._months:
            return self._months[key]
        eng, known, end = self._engine(month, data)
        try:
            m = pd.Period(month_, "M")
        except ValueError as exc:
            raise BadExplore("Months are written as YYYY-MM.") from exc
        if m > pd.Period(end, "M") or m < pd.Period(sc.RELIABLE_WINDOW_START, "M"):
            raise BadExplore(f"Choose a month between {_label(sc.RELIABLE_WINDOW_START)} and {_label(end)}.")
        cur = eng._metrics(eng._in(m, m))
        prev = eng._metrics(eng._in(m - 1, m - 1)) if m - 1 >= eng.window[0] else None
        ly = eng._metrics(eng._in(m - 12, m - 12)) if m - 12 >= eng.window[0] else None
        kpis = []
        for k, name, unit, kind, hib in KEYS:
            c = cur[k]
            kpis.append({"key": k, "name": name, "unit": unit, "change_kind": kind, "higher_is_better": hib, "value": c,
                         "vs_previous": _change(kind, c, prev[k]) if prev else None,
                         "vs_last_year": _change(kind, c, ly[k]) if ly else None})

        o = known["orders"]
        o = o[pd.to_datetime(o["order_purchase_timestamp"]).dt.to_period("M") == m]
        ids = set(o["order_id"])
        it = known["items"][known["items"]["order_id"].isin(ids)]
        total = float(it["price"].sum()) or 1.0
        cats = it.assign(cat=it["product_id"].map(_cat_name(known))).groupby("cat")["price"].agg(["sum", "size"])
        cats = cats.sort_values("sum", ascending=False)
        cs = known["customers"].set_index("customer_id")["customer_state"]
        st = o.assign(s=o["customer_id"].map(cs)).merge(it.groupby("order_id")["price"].sum().rename("p"),
                                                          left_on="order_id", right_index=True, how="left")
        states = st.groupby("s").agg(orders=("order_id", "size"), sales=("p", "sum")).sort_values("orders", ascending=False)
        sstate = known["sellers"].set_index("seller_id")["seller_state"] if "sellers" in known else pd.Series(dtype=str)
        sel = it.groupby("seller_id")["price"].agg(["sum", "size"]).sort_values("sum", ascending=False)

        delivered = o[o["order_status"] == "delivered"]
        dd = (pd.to_datetime(delivered["order_delivered_customer_date"])
              - pd.to_datetime(delivered["order_purchase_timestamp"])).dt.total_seconds() / 86400
        dd = dd.dropna()
        out = clean({
            "as_of": stop, "month": str(m), "label": _label(str(m)), "kpis": kpis,
            "delivery_days": float(dd.mean()) if len(dd) else None,
            "categories": [{"name": _label_category(k), "sales": float(r["sum"]), "share": float(r["sum"] / total),
                            "items": int(r["size"])} for k, r in cats.head(TOP).iterrows()],
            "states": [{"name": str(k), "orders": int(r.orders), "sales": float(r.sales or 0.0),
                        "share": float(r.orders / max(len(o), 1))} for k, r in states.head(TOP).iterrows()],
            "sellers": [{"name": f"Seller {str(k)[:6]}" + (f" ({sstate.get(k)})" if isinstance(sstate.get(k), str) else ""),
                         "sales": float(r["sum"]), "share": float(r["sum"] / total), "items": int(r["size"])}
                        for k, r in sel.head(TOP).iterrows()],
        })
        self._months[key] = out
        return out

    # ------------------------------------------------------------ Business Performance for a slice
    def performance(self, category: str | None, customer_state: str | None, seller_state: str | None, fingerprint: str) -> dict:
        from src.api.performance import build_performance_payload
        key = (category, customer_state, seller_state)
        if key not in self._perf:
            data = slice_data(self._ready(), *key)
            if not len(data["orders"]):
                raise BadExplore("No orders match this selection.")
            p = build_performance_payload(data, fingerprint)
            n = slice_size(data)
            p["slice"] = {"label": slice_label(*key), "orders_recent": n, "few": n < FEW_ORDERS}
            self._perf[key] = p
            while len(self._perf) > 8:
                self._perf.popitem(last=False)
        return self._perf[key]

    # ------------------------------------------------------------ slice options
    def filters(self) -> dict:
        data = self._ready()
        it = data["items"]
        cat = it["product_id"].map(_cat_name(data))
        cats = cat.groupby(cat).size().sort_values(ascending=False)
        cs = data["orders"]["customer_id"].map(data["customers"].set_index("customer_id")["customer_state"])
        ss = it["seller_id"].map(data["sellers"].set_index("seller_id")["seller_state"])
        count = lambda s: s.groupby(s).size().sort_values(ascending=False)
        return clean({
            "categories": [{"id": str(k), "label": _label_category(str(k)), "items": int(v)} for k, v in cats.items() if k != "unknown"],
            "customer_states": [{"id": str(k), "label": str(k), "items": int(v)} for k, v in count(cs).items()],
            "seller_states": [{"id": str(k), "label": str(k), "items": int(v)} for k, v in count(ss).items()],
            "few_orders": FEW_ORDERS,
        })

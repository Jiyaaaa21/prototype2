"""
"What drives sales" API: GET /api/performance/drivers?as_of=... and POST /api/performance/drivers-sim.
Data is loaded once in the background; each clock month is worked out once (about a second) and kept in memory.
"""
from __future__ import annotations

import threading
from typing import Callable

import pandas as pd

from src.analysis import business_drivers as bd
from src.analysis import quality as qa
from src.api.explore import FEW_ORDERS, BadExplore, slice_data, slice_label, slice_size
from src.analysis.drivers import build_order_frame
from src.api.overview import clean
from src.api.service import NotReady
from src.api.twin import _label
from src.twin import feed
from src.twin.calibration import calibrate

DRIVERS_VERSION = "drivers-view-1.0"
NODES = (
    ("net_sales", "Net sales", "BRL", None, "relative"),
    ("orders", "Orders", "count", "net_sales", "relative"),
    ("completion", "Completed orders", "ratio", "net_sales", "absolute"),
    ("order_value", "Order value", "BRL", "net_sales", "relative"),
    ("first_orders", "First-time orders", "count", "orders", "relative"),
    ("repeat_orders", "Repeat orders", "count", "orders", "relative"),
    ("items_per_order", "Items per order", "number", "order_value", "relative"),
    ("price_per_item", "Price per item", "BRL", "order_value", "relative"),
    ("delivery_days", "Delivery time", "days", None, "relative"),
    ("late_share", "Late deliveries", "ratio", "delivery_days", "absolute"),
    ("stars", "Review stars", "score", "late_share", "absolute"),
    ("issue_rate", "Low reviews, on-time orders", "ratio", "stars", "absolute"),
)
SERVICE = {"delivery_days", "late_share", "stars", "issue_rate"}
QUALITY_ADVICE = 0.5    # report when at least half of the low reviews come from on-time orders


FIX_LEVER = {"key": "fix_sellers_pct", "label": "Fix problem sellers",
             "help": "Share of the flagged sellers' extra low reviews that a fix removes.",
             "unit": "%", "min": 0, "max": 100, "step": 10, "default": 0, "assumption": True}


class DriversService:
    def __init__(self, loader: Callable[[], dict], elasticity: Callable[[], float]) -> None:
        self._loader, self._elasticity = loader, elasticity
        self._lock = threading.Lock()
        self._state, self._detail, self._data = "preparing", None, None
        self._ctx: dict[str, dict] = {}
        self._thread: threading.Thread | None = None
        self._done = threading.Event()

    def start(self) -> None:
        with self._lock:
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="drivers", daemon=True)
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

    def _stop(self, as_of: str | None) -> tuple[str, str]:
        data = self._ready()
        stop = as_of or feed.LATEST
        if stop != feed.LATEST and stop not in feed.clock_stops(data):
            raise KeyError(f"The twin clock has no month {as_of}.")
        return stop, feed.resolve(stop, data)

    def context(self, month: str, slice_: tuple = (None, None, None)) -> dict:
        key = (month, *slice_)
        if key in self._ctx:
            return self._ctx[key]
        data = slice_data(self._ready(), *slice_)
        if not len(data["orders"]):
            raise BadExplore("No orders match this selection.")
        known = feed.known_at(data, month)
        frame = build_order_frame(known["orders"], known["items"], known["reviews"], known["customers"])
        p = bd.periods(month)
        cal = calibrate(data, month)
        recent = cal.recent[cal.recent["month"].isin(p["svc_cur"])].reset_index(drop=True)
        q_all = qa.quality_frame(known)
        svc_cur = bd.service_measures(frame, p["svc_cur"]) | {"issue_rate": qa.issue_rate(q_all, p["svc_cur"])}
        svc_prev = bd.service_measures(frame, p["svc_prev"]) | {"issue_rate": qa.issue_rate(q_all, p["svc_prev"])}
        qm = cal.months
        ctx = {"quality": q_all, "quality_months": qm, "fix": lambda share, q=q_all, m=qm: qa.fix_sellers(q, m, share),
               "frame": frame, "items": known["items"], "periods": p, "band": cal.band, "recent": recent,
               "cur": bd.sales_measures(frame, p["cur"]), "prev": bd.sales_measures(frame, p["prev"]),
               "svc_cur": svc_cur, "svc_prev": svc_prev}
        if any(slice_):
            n = slice_size(known, feed.window_end(month))
            ctx["slice"] = {"label": slice_label(*slice_), "orders_recent": n, "few": n < FEW_ORDERS}
            if len([k for k in self._ctx if any(k[1:])]) >= 6:          # keep a few slices, drop the oldest
                self._ctx.pop(next(k for k in self._ctx if any(k[1:])))
        self._ctx[key] = ctx
        return ctx

    def drivers(self, as_of: str | None, slice_: tuple = (None, None, None)) -> dict:
        try:
            return self._drivers(as_of, slice_)
        except (ZeroDivisionError, ValueError, IndexError) as exc:
            if not any(slice_):
                raise
            raise BadExplore("Too few orders in this selection to analyse. Widen it: fewer filters or a larger category.") from exc

    def _drivers(self, as_of: str | None, slice_: tuple) -> dict:
        stop, month = self._stop(as_of)
        c = self.context(month, slice_)
        e = self._elasticity()
        sp = bd.split(c["cur"], c["prev"])
        sens = bd.sensitivity(c["cur"], c["svc_cur"], c["recent"], c["band"], e)
        p = c["periods"]
        first = pd.Period(feed.CLOCK_START, "M") - 5
        months = [str(m) for m in pd.period_range(first, p["cur"][-1], freq="M")]
        series = bd.monthly_series(c["frame"], months)
        qf = c["quality"]
        on = qf[~qf["late"] & qf["month"].isin(months)].groupby("month")["low"].mean()
        series["issue_rate"] = [(m, float(on[m])) for m in months if m in on.index]
        settled = pd.Period(p["svc_cur"][-1], "M")
        nodes = []
        for key, name, unit, parent, kind in NODES:
            svc = key in SERVICE
            now, before = (c["svc_cur"], c["svc_prev"]) if svc else (c["cur"], c["prev"])
            v, b = now[key], before[key]
            pts = [{"month": m, "value": x} for m, x in series.get(key, []) if not svc or pd.Period(m, "M") <= settled]
            nodes.append({"key": key, "name": name, "unit": unit, "parent": parent, "value": v, "previous": b,
                          "change": (v / b - 1) if kind == "relative" else (v - b), "change_kind": kind,
                          "service": svc, "series": pts})
        label = lambda ms: f"{_label(ms[0])} to {_label(ms[-1])}"
        qm = c["quality_months"]
        qsplit = qa.split(qf, qm)
        hot = qa.hotspots(qf, qm)
        advice = bd.advise(c["cur"], c["prev"], c["svc_cur"], c["svc_prev"], sp, sens, c["band"],
                           bd.top_seller_share(c["frame"], c["items"], p["cur"]))
        sel = hot["seller_id"]
        if qsplit["share_on_time"] >= QUALITY_ADVICE and qsplit["low_on_time"]:
            advice.append({
                "id": "quality", "tone": "watch", "title": "Most low reviews are not about delivery",
                "finding": (f"{qsplit['share_on_time'] * 100:.0f}% of 1-2 star reviews came from orders that arrived on time. "
                            + (f"{sel['flagged']} sellers with {sel['order_share'] * 100:.0f}% of on-time orders gave "
                               f"{sel['low_share'] * 100:.0f}% of those reviews." if sel["flagged"] else "")),
                "action": "Review the flagged sellers and the top complaint reasons first." if sel["flagged"]
                          else "Look at the top complaint reasons.",
                "evidence": "Measured", "source": None, "link": None})
        names = {"orders": "Orders", "completion": "Completed orders", "order_value": "Order value"}
        return clean({
            "meta": {"version": DRIVERS_VERSION},
            "clock": {"as_of": stop, "month": month, "label": _label(month)},
            "periods": {"cur": label(p["cur"]), "prev": label(p["prev"]), "svc_cur": label(p["svc_cur"]), "svc_prev": label(p["svc_prev"])},
            "nodes": nodes,
            "moved": {"change": sp["change"],
                      "bars": [{"key": k, "name": names[k], "points": sp["points"][k], "share": sp["shares"][k]} for k in names]},
            "sensitivity": sens,
            "advice": advice,
            "quality": {"period": label(sorted(qm)), "split": qsplit, "reasons": qa.reasons(qf, qm),
                        "typical_rate": hot["typical_rate"],
                        "sellers": hot["seller_id"], "categories": hot["category"]},
            "levers": self._levers(c["cur"]),
            "elasticity": e,
            "slice": c.get("slice"),
        })

    @staticmethod
    def _levers(cur: dict) -> list[dict]:
        head = round((1 - cur["completion"]) * 100, 1)
        return [
            {"key": "new_customers_pct", "label": "New customers", "help": "Change in first-time orders.", "unit": "%", "min": -30, "max": 30, "step": 1, "default": 0},
            {"key": "repeat_pct", "label": "Repeat orders", "help": "Change in orders from returning customers.", "unit": "%", "min": -50, "max": 100, "step": 5, "default": 0},
            {"key": "items_pct", "label": "Items per order", "help": "Change in items per order.", "unit": "%", "min": -20, "max": 20, "step": 1, "default": 0},
            {"key": "price_pct", "label": "Price per item", "help": "Change in item prices; customers react.", "unit": "%", "min": -20, "max": 20, "step": 1, "default": 0},
            {"key": "completion_pts", "label": "Completed orders", "help": "Points of orders completed instead of canceled.", "unit": "pts", "min": -2, "max": max(head, 0.1), "step": 0.1, "default": 0},
            {"key": "faster_days", "label": "Deliver faster", "help": "Deliver every order this many days sooner.", "unit": "days", "min": 0, "max": 10, "step": 1, "default": 0},
            FIX_LEVER,
        ]

    def simulate(self, req) -> dict:
        _, month = self._stop(req.as_of)
        c = self.context(month, (req.category, req.customer_state, req.seller_state))
        ch = bd.SimChanges(req.new_customers_pct, req.repeat_pct, req.items_pct, req.price_pct, req.completion_pts, req.faster_days,
                           req.fix_sellers_pct)
        return clean(bd.simulate(c["cur"], c["svc_cur"], c["recent"], c["band"], self._elasticity(), ch, c["fix"]))

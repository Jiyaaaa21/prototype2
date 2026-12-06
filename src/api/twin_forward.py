"""
Forward simulation API (POST /api/twin/forward): what the next six months look like from the twin clock month,
with and without the owner's changes. Data is loaded once in the background; each run takes well under a second.
"""
from __future__ import annotations

import threading
from typing import Callable

import numpy as np
import pandas as pd

from src.api.overview import clean
from src.api.service import NotReady
from src.api.twin import build_views, _label
from src.twin import feed
from src.twin.forward import Changes, NotEnoughHistory, project
from src.twin.ledger import TRACKED, build_ledger
from src.predict.detailed import detailed
from src.twin.actions import actuals, verdict
from src.analysis import quality as qa
from src.twin.calibration import calibrate
from src.twin.operations import LINK_LABELS, link_effect

FORWARD_VERSION = "forward-1.0"
HISTORY_SHOWN = 8          # months of actuals drawn before 'now'

LEVERS = [
    {"key": "price_change_pct", "label": "Price", "help": "Change every item price by this much.", "unit": "%", "min": -30, "max": 30, "step": 1, "default": 0},
    {"key": "discount_pct", "label": "Discount", "help": "A discount on every order.", "unit": "%", "min": 0, "max": 30, "step": 1, "default": 0},
    {"key": "freight_change_pct", "label": "Delivery charge", "help": "Change what customers pay for delivery.", "unit": "%", "min": -100, "max": 100, "step": 5, "default": 0},
    {"key": "faster_days", "label": "Deliver faster", "help": "Deliver every order this many days sooner.", "unit": "days", "min": 0, "max": 10, "step": 1, "default": 0},
    {"key": "fix_sellers_pct", "label": "Fix problem sellers", "help": "Share of the flagged sellers' extra low reviews that a fix removes.",
     "unit": "%", "min": 0, "max": 100, "step": 10, "default": 0, "assumption": True},
]


class BadForward(ValueError):
    pass


class ForwardService:
    def __init__(self, loader: Callable[[], dict], elasticity: Callable[[], float]) -> None:
        self._loader, self._elasticity = loader, elasticity
        self._lock = threading.Lock()
        self._state, self._detail = "preparing", None
        self._data = self._views = None
        self._ctx: dict[str, dict] = {}
        self._ledger = None
        self._detail_cache: dict[str, dict] = {}
        self._thread: threading.Thread | None = None
        self._done = threading.Event()

    def start(self) -> None:
        with self._lock:
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="twin-forward", daemon=True)
                self._thread.start()

    def wait(self, timeout: float | None = None) -> bool:
        return self._done.wait(timeout)

    def _run(self) -> None:
        try:
            data = self._loader()
            views = build_views(data)
            ledger = build_ledger(views)
            with self._lock:
                self._data, self._views, self._ledger, self._state = data, views, ledger, "ready"
        except Exception as exc:                 # noqa: BLE001 - reported to the client
            with self._lock:
                self._state, self._detail = "failed", f"{type(exc).__name__}: {exc}"
        finally:
            self._done.set()

    def _ready(self):
        with self._lock:
            if self._state != "ready":
                raise NotReady(self._state, self._detail)
            return self._data, self._views

    def context(self, as_of: str) -> dict:
        """Everything a run needs at one clock month, from what was known then. Built once per month."""
        if as_of in self._ctx:
            return self._ctx[as_of]
        data, views = self._ready()
        c = calibrate(data, as_of)
        ctx = {"view": views[as_of], "final": views[feed.data_end(data)], "recent": c.recent, "band": c.band,
               "facts": c.facts, "freight_ratio": c.freight_ratio, "lines_per_order": c.lines_per_order,
               "first_share": c.first_share,
               "fix": lambda share, q=c.quality, m=c.months: qa.fix_sellers(q, m, share)}
        self._ctx[as_of] = ctx
        return ctx

    def run(self, req) -> dict:
        data, _ = self._ready()
        stop = req.as_of or feed.LATEST
        if stop != feed.LATEST and stop not in feed.clock_stops(data):
            raise KeyError(f"The twin clock has no month {req.as_of}.")
        as_of = feed.resolve(stop, data)
        ch = Changes(req.price_change_pct, req.discount_pct, req.freight_change_pct, req.faster_days, req.repeat_link, req.fix_sellers_pct)
        ctx = self.context(as_of)
        try:
            p = project(ctx["view"], as_of, ctx["recent"], ctx["band"], ctx["facts"], ctx["freight_ratio"],
                        ctx["lines_per_order"], ctx["first_share"], self._elasticity(), ch, ctx["fix"])
        except NotEnoughHistory as exc:
            raise BadForward(f"{exc} The first clock month that can look ahead is Oct 2017.") from exc
        return clean(self._payload(stop, as_of, p, ctx, ch))

    def outlook(self, as_of: str | None) -> dict:
        """The detailed 6-month outlook at a clock month (GET /api/predictive/outlook)."""
        data, views = self._ready()
        stop = as_of or feed.LATEST
        if stop != feed.LATEST and stop not in feed.clock_stops(data):
            raise KeyError(f"The twin clock has no month {as_of}.")
        month = feed.resolve(stop, data)
        if month not in self._detail_cache:
            try:
                r = detailed(data, views[month], month, self._ledger)
            except NotEnoughHistory as exc:
                raise BadForward(f"{exc} The first clock month that can look ahead is Oct 2017.") from exc
            self._detail_cache[month] = r
        r = self._detail_cache[month]
        return clean({**r, "clock": {"as_of": stop, "now": r["now"], "now_label": _label(r["now"])}})

    def check(self, req) -> dict:
        """A logged plan seen from the current clock month: its projection then, what happened since, and the verdict."""
        data, views = self._ready()
        stops = feed.clock_stops(data)
        for key in (req.made_at, req.as_of or feed.LATEST):
            if key != feed.LATEST and key not in stops:
                raise KeyError(f"The twin clock has no month {key}.")
        made = feed.resolve(req.made_at, data)
        clock = feed.resolve(req.as_of or feed.LATEST, data)
        ctx = self.context(made)
        ch = Changes(req.price_change_pct, req.discount_pct, req.freight_change_pct, req.faster_days, req.repeat_link, req.fix_sellers_pct)
        try:
            p = project(ctx["view"], made, ctx["recent"], ctx["band"], ctx["facts"], ctx["freight_ratio"],
                        ctx["lines_per_order"], ctx["first_share"], self._elasticity(), ch, ctx["fix"])
        except NotEnoughHistory as exc:
            raise BadForward(f"{exc} The first clock month that can look ahead is Oct 2017.") from exc
        b = p.base[req.goal]
        months = b.months
        act = actuals(views[clock], months, clock, req.goal)
        v = verdict(act, b.low, b.high, started=pd.Period(clock, "M") > pd.Period(made, "M"))
        t = next(x for x in TRACKED if x.key == req.goal)
        return clean({
            "made_at": req.made_at, "made_label": _label(made), "now": p.now, "clock": req.as_of or feed.LATEST,
            "goal": t.key, "goal_name": t.name, "unit": t.unit,
            "rows": [{"month": m, "baseline": float(b.forecast[i]), "low": float(b.low[i]), "high": float(b.high[i]),
                      "changed": float(p.changed[t.key][i]), "actual": act[i]} for i, m in enumerate(months)],
            "verdict": {"kind": v.kind, "months": v.months, "actual": v.actual, "low": v.low, "high": v.high},
        })

    def _payload(self, stop: str, as_of: str, p, ctx: dict, ch: Changes) -> dict:
        view, final = ctx["view"].set_index("month"), ctx["final"].set_index("month")
        months = p.base["orders"].months
        kpis = []
        for t in TRACKED:
            b = p.base[t.key]
            first = str(pd.Period(p.now, "M") - (HISTORY_SHOWN - 1))
            hist = [m for m in [str(x) for x in pd.period_range(first, p.now, freq="M")]
                    if m in view.index and not (t.settle and pd.Period(as_of, "M") <= pd.Period(p.now, "M") and m == p.now)]
            rows = [{"month": m, "actual": float(view.at[m, t.key]), "baseline": None, "low": None, "high": None, "changed": None}
                    for m in hist if not pd.isna(view.at[m, t.key])]
            if not rows or rows[-1]["month"] != p.now:          # 'now' not settled yet: keep its place on the time axis
                rows.append({"month": p.now, "actual": None, "baseline": None, "low": None, "high": None, "changed": None})
            for i, m in enumerate(months):
                known = pd.Period(m, "M") <= pd.Period(feed.RELIABLE_END, "M") and m in final.index
                rows.append({"month": m, "actual": float(final.at[m, t.key]) if known else None,
                             "baseline": float(b.forecast[i]), "low": float(b.low[i]), "high": float(b.high[i]),
                             "changed": float(p.changed[t.key][i])})
            total = t.unit in ("count", "BRL")
            agg = (lambda a: float(np.sum(a))) if total else (lambda a: float(np.mean(a)))
            base_v, new_v = agg(b.forecast), agg(p.changed[t.key])
            kpis.append({"key": t.key, "name": t.name, "unit": t.unit, "summary": "total" if total else "average",
                         "baseline": base_v, "changed": new_v,
                         "change": (new_v / base_v - 1) if total and base_v else (new_v - base_v),
                         "change_kind": "relative" if total else "absolute", "rows": rows})
        fr = p.faster
        sat = next(k for k in kpis if k["key"] == "satisfaction")
        return {
            "meta": {"version": FORWARD_VERSION},
            "clock": {"as_of": stop, "now": p.now, "now_label": _label(p.now)},
            "months": months,
            "levers": LEVERS,
            "links": [{"id": k, "label": v, "effect": link_effect(k, ctx["facts"])} for k, v in LINK_LABELS.items()],
            "kpis": kpis,
            "chain": {
                "faster_days": ch.faster_days, "repeat_link": ch.repeat_link,
                "on_time": [fr.on_time_base, fr.on_time_new],
                "satisfaction": [sat["baseline"], sat["changed"]],
                "late_share": [fr.late_share_base, fr.late_share_new],
                "repeat_rate": [ctx["facts"].repeat_rate_on_time * (1 + p.link_effect * fr.late_share_base),
                                ctx["facts"].repeat_rate_on_time * (1 + p.link_effect * fr.late_share_new)],
                "extra_orders": float(np.sum(p.extra_orders)),
            },
        }

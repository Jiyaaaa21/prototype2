"""
PI Control API: the controller family (GET /api/control/setup), every variant on the same target and shock
(POST /api/control/compare), and the Autopilot from the twin clock month (POST /api/control/autopilot).
"""
from __future__ import annotations

import threading
from typing import Callable

import numpy as np
import pandas as pd

from src.api.dynamic import CONTROLLER_PLAIN, RULE_PLAIN
from src.api.overview import clean
from src.api.service import NotReady
from src.api.twin import _label, build_views
from src.control import autopilot as ap
from src.control.closed_loop import Design, derivative_time, loop_metrics, make_scenario, nominal_from, run_closed_loop, tuning_model
from src.control.controllers import DESCRIPTIONS_EXTENDED, EXTENDED
from src.control.plant import PlantParams, monthly_baseline
from src.control.tuning import RULE_REFERENCES, RULES, gains_for
from src.twin import feed
from src.twin.calibration import calibrate
from src.twin.forward import NotEnoughHistory

CONTROL_VERSION = "control-1.0"
PLAIN = {**CONTROLLER_PLAIN,
         "PID": ("Corrector that watches the trend", "Also reacts to how fast the gap is changing, to damp the swing."),
         "PI-Smith": ("Corrector that allows for the delay", "Uses a model of how slowly customers respond, so it does not over-push while waiting."),
         "PI-Cascade": ("Two correctors in a chain", "One sets a target for the other: review stars set the on-time target, on-time sets delivery speed.")}
ORDER = ["P", "PI", "PI-AW", "PI-Velocity", "PI-2DOF", "PI-FF", "PI-GS", "PI-Deadband", "PID", "PI-Smith", "PI-Cascade"]
GOALS = {
    "orders": {"label": "Orders per month", "unit": "count", "lever": "Discount", "min": 1000, "max": 20000, "step": 100},
    "on_time": {"label": "On-time delivery", "unit": "ratio", "lever": "Days faster", "min": 0.5, "max": 1.0, "step": 0.005},
    "satisfaction": {"label": "Review stars", "unit": "score", "lever": "Days faster", "min": 3.0, "max": 5.0, "step": 0.01},
}


class BadControl(ValueError):
    pass


def default_target(goal: str, base: dict) -> float:
    if goal == "orders":
        return float(round(1.08 * base["orders"].values.mean() / 100) * 100)
    return 0.96 if goal == "on_time" else 4.4


class ControlService:
    def __init__(self, loader: Callable[[], dict], elasticity: Callable[[], float]) -> None:
        self._loader, self._elasticity = loader, elasticity
        self._lock = threading.Lock()
        self._state, self._detail = "preparing", None
        self._data = self._views = self._hist = None
        self._cal: dict = {}
        self._thread: threading.Thread | None = None
        self._done = threading.Event()

    def start(self) -> None:
        with self._lock:
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="control", daemon=True)
                self._thread.start()

    def wait(self, timeout: float | None = None) -> bool:
        return self._done.wait(timeout)

    def _run(self) -> None:
        try:
            data = self._loader()
            views, hist = build_views(data), monthly_baseline(data)
            with self._lock:
                self._data, self._views, self._hist, self._state = data, views, hist, "ready"
        except Exception as exc:                 # noqa: BLE001 - reported to the client
            with self._lock:
                self._state, self._detail = "failed", f"{type(exc).__name__}: {exc}"
        finally:
            self._done.set()

    def _ready(self):
        with self._lock:
            if self._state != "ready":
                raise NotReady(self._state, self._detail)
            return self._data, self._views, self._hist

    def _nominal(self):
        _, _, hist = self._ready()
        p = PlantParams(elasticity=self._elasticity())
        return hist, p, nominal_from(hist, p)

    # ------------------------------------------------------------ family
    def setup(self, rule: str) -> dict:
        if rule not in RULES:
            raise KeyError("Unknown tuning rule.")
        hist, p, nm = self._nominal()
        m = nm.orders_loop
        fam = []
        for k in ORDER:
            row = {"kind": k, "name": PLAIN[k][0], "plain": PLAIN[k][1], "technical": DESCRIPTIONS_EXTENDED[k],
                   "kp": None, "ki": None, "kd": None, "goals": ["satisfaction"] if k == "PI-Cascade" else ["orders", "on_time", "satisfaction"]}
            if k != "PI-Cascade":
                kp, ki = gains_for(rule, tuning_model(k, m))
                row.update(kp=kp, ki=0.0 if k == "P" else ki, kd=kp * derivative_time(m) if k == "PID" else None)
            fam.append(row)
        return clean({"meta": {"version": CONTROL_VERSION}, "rule": rule,
                      "rules": [{"id": r, "label": r, "plain": RULE_PLAIN[r], "technical": RULE_REFERENCES[r]} for r in RULES],
                      "family": fam, "model": {"gain": m.K, "tau": m.tau, "dead_time": m.theta},
                      "goals": [{"id": g, **v} for g, v in GOALS.items()], "default_kind": "PI-AW"})

    # ------------------------------------------------------------ comparison on the replay
    def compare(self, req) -> dict:
        if req.rule not in RULES:
            raise KeyError("Unknown tuning rule.")
        hist, p, nm = self._nominal()
        T = len(hist)
        scn = make_scenario(T, uplift=req.target_pct / 100, step_at=3, shock_pct=req.shock_pct / 100, shock_at=10)
        rows = []
        for k in ORDER:
            if k == "PI-Cascade":
                continue
            df = run_closed_loop(hist, p, scn, nm, Design(kind1=k, kind2="PI-AW", rule=req.rule, loop2=False))
            mt = loop_metrics(df["orders_index"].values, df["target"].values, df["discount"].values, 3, 10,
                              df["sat_orders_loop"].values, 0.03)
            stable = bool(np.isfinite(df["orders_index"]).all() and df["orders_index"].abs().max() < 5)
            rows.append({"kind": k, "name": PLAIN[k][0], "stable": stable,
                         "orders_index": df["orders_index"].tolist(), "discount": (df["discount"] * 100).tolist(),
                         "itae": mt["ITAE"], "overshoot": mt["Overshoot %"], "settling": mt["Settling (months)"],
                         "recovery": mt["Shock recovery (months)"], "saturated": mt["Saturated months %"],
                         "effort": mt["Control effort (TV)"] * 100, "final_error": mt["Final error"] * 100})
        rows.sort(key=lambda r: (not r["stable"], r["itae"]))
        for i, r in enumerate(rows, 1):
            r["rank"] = i
        return clean({"months": [str(m) for m in hist.index], "target": scn.target.tolist(), "shock_month": str(hist.index[10]),
                      "target_month": str(hist.index[3]), "variants": rows})

    # ------------------------------------------------------------ autopilot from now
    def _calibration(self, month: str):
        if month not in self._cal:
            data, _, _ = self._ready()
            self._cal[month] = calibrate(data, month)
        return self._cal[month]

    def autopilot(self, req) -> dict:
        data, views, _ = self._ready()
        stop = req.as_of or feed.LATEST
        if stop != feed.LATEST and stop not in feed.clock_stops(data):
            raise KeyError(f"The twin clock has no month {req.as_of}.")
        if req.rule not in RULES:
            raise KeyError("Unknown tuning rule.")
        if req.kind not in EXTENDED and req.kind != "PI-Cascade":
            raise KeyError("Unknown controller.")
        g = GOALS[req.goal]
        month = feed.resolve(stop, data)
        try:
            base = ap.baseline12(views[month], month)
        except NotEnoughHistory as exc:
            raise BadControl(f"{exc} The first clock month that can look ahead is Oct 2017.") from exc
        target = req.target if req.target is not None else default_target(req.goal, base)
        if not g["min"] <= target <= g["max"]:
            raise BadControl(f"Set a target between {g['min']:g} and {g['max']:g}.")
        req = req.model_copy(update={"target": target})
        cal = self._calibration(month)
        months = base["orders"].months
        try:
            if req.goal == "orders":
                if req.kind == "PI-Cascade":
                    raise BadControl("Cascade PI is used for the review-stars goal.")
                res = ap.orders_autopilot(base, req.target, req.kind, req.rule, self._elasticity(), cal.freight_ratio, cal.lines_per_order,
                                           req.max_discount / 100)
                side = {"net_sales_change": float(res["net_sales"].sum() / res["net_sales_base"].sum() - 1)}
            else:
                res = ap.ops_autopilot(base, cal.recent, cal.band, req.goal, req.target, req.kind, req.rule, req.max_days)
                side = {"on_time_avg": float(np.mean(res["on_time"])), "stars_avg": float(np.mean(res["stars"]))}
        except ValueError as exc:
            raise BadControl(str(exc)) from exc
        s = ap.summarise(res, req.target, months, req.goal)
        m = res["model"]
        return clean({
            "clock": {"as_of": stop, "now": feed.window_end(month), "now_label": _label(feed.window_end(month))},
            "goal": req.goal, "goal_label": g["label"], "unit": g["unit"], "target": req.target, "kind": req.kind,
            "lever_name": res["lever_name"], "lever_unit": res["lever_unit"],
            "rows": [{"month": mo, "value": float(res["value"][i]), "baseline": float(res["baseline"][i]),
                      "lever": float(res["lever"][i]), "at_limit": bool(res["at_limit"][i])} for i, mo in enumerate(months)],
            "summary": {**s, "settle_label": _label(s["settle_month"]) if s["settle_month"] else None, **side},
            "model": {"gain": m.K, "tau": m.tau, "dead_time": m.theta},
        })

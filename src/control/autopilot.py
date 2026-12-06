"""
Autopilot: PI control of the live twin, month by month from the twin clock month.

The months ahead start from the twin's own "as things are" path (src.twin.forward, with the values learned at that
month by src.twin.calibration). A controller then moves one lever every month to hold a goal:

  orders        lever: discount (0 to the owner's largest discount, at most 20%). Plant: the month-by-month marketplace plant
                (src.control.plant: approved accounting, demand response with lag and checkout delay), built on
                the projected months. Same loop as the What-If month-by-month view, but from "now".
  on_time       lever: days faster delivery (0 to max_days). Plant: the measured lateness bands of the latest
                settled deliveries (src.twin.operations), reached through a first-order lag (OPS_TAU months).
  satisfaction  same lever and plant. With PI-Cascade, an outer PI on review stars sets the on-time target of an
                inner PI on on-time delivery; any other variant drives stars directly.

Delivery speed is a stated assumption: Olist records no lever for it, so "deliver X days faster" means every order
arriving X days sooner, as in the forward simulation.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from src.control.closed_loop import Design, NominalModel, Scenario, derivative_time, run_closed_loop, tuning_model
from src.control.controllers import make_controller
from src.control.plant import PlantParams
from src.control.tuning import FOPDT, gains_for, identify_margin_loop, identify_orders_loop
from src.twin.ledger import TRACKED, _series
from src.twin.forward import NotEnoughHistory, _ahead, now_month
from src.twin.operations import deliver_faster

HORIZON = 12
OPS_TAU = 1.0                   # months for a delivery change to show fully (assumption)
GRID = np.arange(0.0, 10.01, 0.25)


@dataclass
class Path12:
    months: list[str]
    values: np.ndarray


def baseline12(view: pd.DataFrame, as_of: str) -> dict[str, Path12]:
    """The twin's "as things are" path for twelve months after now (same method as the forward simulation)."""
    now = now_month(as_of)
    out = {}
    for t in TRACKED:
        settled = now if pd.Period(as_of, "M") > pd.Period(now, "M") else str(pd.Period(now, "M") - t.settle)
        months, values = _series(view, t.key, settled)
        if not months or months[-1] != settled:
            raise NotEnoughHistory(f"No settled {t.name.lower()} for {settled}.")
        gap = (pd.Period(now, "M") - pd.Period(settled, "M")).n
        p = _ahead(t, months, values, settled, HORIZON + gap)
        out[t.key] = Path12(p.months[gap:], p.forecast[gap:])
    return out


def _extras(kind: str, m: FOPDT, rule: str) -> dict:
    if kind == "PID":
        return {"kd": gains_for(rule, m)[0] * derivative_time(m)}
    if kind == "PI-Smith":
        return {"model_k": m.K, "model_tau": m.tau, "delay_samples": max(1, int(round(m.theta_eff)))}
    if kind == "PI-2DOF":
        return {"b": 0.5}
    if kind in ("PI-FF",):
        return {"ff_tau": m.tau + m.theta_eff}
    if kind == "PI-Velocity":
        return {"rate_limit": 0.03}
    if kind == "PI-Deadband":
        return {"deadband": 0.02, "rate_limit": 0.03}
    return {}


# ------------------------------------------------------------------ orders via discount
def orders_autopilot(base: dict[str, Path12], target: float, kind: str, rule: str, elasticity: float,
                     freight_ratio: float, lines_per_order: float, max_discount: float = 0.20) -> dict:
    N, P = base["orders"].values, base["net_gmv"].values
    frame = pd.DataFrame({"P": P, "F": P * freight_ratio, "N": N, "L": N * lines_per_order}, index=base["orders"].months)
    params = PlantParams(elasticity=elasticity)
    nm = NominalModel(elasticity, params.seller_cost_rate, identify_orders_loop(frame, params), identify_margin_loop(frame, params))
    T = len(frame)
    scn = Scenario(target=np.asarray(target / N, float), margin_target=0.1, shock=np.ones(T), shock_forecast=np.ones(T),
                   step_at=0, shock_at=T)
    df = run_closed_loop(frame, params, scn, nm, Design(kind1=kind, kind2="PI-AW", rule=rule, loop2=False, d_max=max_discount))
    return {"value": df["orders"].to_numpy(), "baseline": N, "lever": df["discount"].to_numpy() * 100,
            "lever_name": "Discount", "lever_unit": "%", "at_limit": df["sat_orders_loop"].to_numpy(),
            "net_sales": df["nmv"].to_numpy(), "net_sales_base": P,
            "model": nm.orders_loop}


# ------------------------------------------------------------------ on-time / satisfaction via delivery speed
class OpsPlant:
    """On-time and stars respond to delivery speed through the measured lateness bands, with a first-order lag."""

    def __init__(self, recent: pd.DataFrame, band: np.ndarray, base_on_time: np.ndarray, base_stars: np.ndarray):
        effects = [deliver_faster(recent, x, band) for x in GRID]
        self.d_on_time = np.array([e.on_time_new - e.on_time_base for e in effects])
        self.d_stars = np.array([e.satisfaction_shift for e in effects])
        self.base_on_time, self.base_stars = base_on_time, base_stars
        self.phi = float(np.exp(-1.0 / OPS_TAU))
        self.z, self.t = 0.0, 0

    def steady(self, x: float) -> tuple[float, float]:
        return float(np.interp(x, GRID, self.d_on_time)), float(np.interp(x, GRID, self.d_stars))

    def advance(self, x: float) -> tuple[float, float]:
        self.z = self.phi * self.z + (1 - self.phi) * x
        dot, dst = self.steady(self.z)
        t = self.t
        self.t += 1
        return min(self.base_on_time[t] + dot, 1.0), min(self.base_stars[t] + dst, 5.0)

    def model(self, which: str) -> FOPDT:
        """First-order model of the chosen output against days faster, from the slope over the first two days."""
        y = self.d_on_time if which == "on_time" else self.d_stars
        k = float(np.interp(2.0, GRID, y) - y[0]) / 2.0
        return FOPDT(K=max(k, 1e-6), tau=OPS_TAU, theta=0.0)


def ops_autopilot(base: dict[str, Path12], recent: pd.DataFrame, band: np.ndarray, goal: str, target: float,
                  kind: str, rule: str, max_days: float) -> dict:
    T = len(base["orders"].months)
    plant = OpsPlant(recent, band, base["on_time_rate"].values, base["satisfaction"].values)
    if kind == "PI-Cascade" and goal != "satisfaction":
        raise ValueError("Cascade PI is used for the satisfaction goal: review stars set the on-time target.")
    outer = None
    if kind == "PI-Cascade":
        m_in, m_out = plant.model("on_time"), plant.model("satisfaction")
        # outer loop: stars -> on-time target; its plant is the stars change per on-time point, slower by the inner loop
        k_out = m_out.K / m_in.K
        m_outer = FOPDT(K=k_out, tau=OPS_TAU * 2, theta=0.0)
        kp_o, ki_o = gains_for(rule, m_outer)
        outer = make_controller("PI-AW", kp_o, ki_o, float(base["on_time_rate"].values[0]), 0.0, 1.0)
        kp_i, ki_i = gains_for(rule, m_in)
        inner = make_controller("PI-AW", kp_i, ki_i, 0.0, 0.0, max_days)
        model = m_in
    else:
        model = plant.model(goal)
        kp, ki = gains_for(rule, tuning_model(kind, model))
        inner = make_controller(kind, kp, ki, 0.0, 0.0, max_days, **_extras(kind, model, rule))
    y_ot, y_st = float(base["on_time_rate"].values[0]), float(base["satisfaction"].values[0])
    vals, lever, sat, ot_path, st_path = [], [], [], [], []
    for t in range(T):
        if outer is not None:
            r_inner = outer.update(target, y_st)
            x = inner.update(r_inner, y_ot)
        else:
            y = y_ot if goal == "on_time" else y_st
            ctx = {"u_ff": float(np.interp(target - (plant.base_on_time[t] if goal == "on_time" else plant.base_stars[t]),
                                           plant.d_on_time if goal == "on_time" else plant.d_stars, GRID)),
                   "gain_ratio": 1.0}
            x = inner.update(target, y, ctx)
        y_ot, y_st = plant.advance(x)
        ot_path.append(y_ot); st_path.append(y_st); lever.append(x); sat.append(inner.saturated)
        vals.append(y_ot if goal == "on_time" else y_st)
    b = base["on_time_rate"].values if goal == "on_time" else base["satisfaction"].values
    return {"value": np.array(vals), "baseline": np.asarray(b), "lever": np.array(lever), "lever_name": "Days faster",
            "lever_unit": "days", "at_limit": np.array(sat), "on_time": np.array(ot_path), "stars": np.array(st_path),
            "model": model}


TOLERANCE = {"orders": ("relative", 0.03), "on_time": ("absolute", 0.005), "satisfaction": ("absolute", 0.02)}


def summarise(res: dict, target: float, months: list[str], goal: str) -> dict:
    """Average gap over the last six months, the month from which the goal stays within tolerance, and lever use."""
    v = res["value"]
    gap = np.abs(v - target)
    kind, tol = TOLERANCE[goal]
    ok = (gap / max(abs(target), 1e-9) if kind == "relative" else gap) <= tol
    settle = next((i for i in range(len(ok)) if ok[i:].all()), None)
    return {"avg_gap": float(np.mean(gap[-6:])), "settle_month": months[settle] if settle is not None else None,
            "months_at_limit": int(np.sum(res["at_limit"])), "lever_avg": float(np.mean(res["lever"])),
            "lever_last": float(res["lever"][-1])}

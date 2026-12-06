"""
Closed-loop simulation: controllers + plant + scenario, and the metrics to judge them.

Two loops (chosen because their gain SIGN does not depend on the unknown elasticity,
see src/insights/kpi_ranking.py):
    Loop 1  orders index        <- discount     (growth target, reverse of volume loss)
    Loop 2  seller margin rate  <- commission   (protect seller viability)
Loop 1 acts on loop 2 (a seller-funded discount squeezes margin); the reverse
interaction exists only if commission changes pass through to prices.

Each month: controllers read LAST month's measurements, set the levers, the plant
advances one month. Monitored KPIs (revenue, margin, orders) are recorded.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np
import pandas as pd

from config.assumptions import get_baseline_parameters
from src.control.controllers import make_controller
from src.control.plant import (
    Levers, MarketplacePlant, PlantParams, margin_rate,
)
from src.control.tuning import FOPDT, gains_for, identify_margin_loop, identify_orders_loop

D_BOUNDS = (0.0, 0.20)       # discount policy bounds        (user-set)
K_BOUNDS = (0.10, 0.25)      # commission policy bounds      (user-set; evidence range 19-21%)
RATE_D, RATE_K = 0.03, 0.02  # per-month move limits for the rate-limited variants


@dataclass(frozen=True)
class Scenario:
    target: np.ndarray                    # orders-index setpoint per month
    margin_target: float                  # seller margin-rate setpoint
    shock: np.ndarray                     # true demand shock (multiplier on plan)
    shock_forecast: np.ndarray            # what the feedforward controller is told
    step_at: int = 3
    shock_at: int = 10

    @property
    def T(self) -> int:
        return len(self.target)


def make_scenario(T: int, uplift: float = 0.10, step_at: int = 3, shock_pct: float = -0.10,
                  shock_at: int = 10, forecast_known: bool = False,
                  margin_target: float | None = None, cost_rate: float | None = None) -> Scenario:
    if not 0 <= step_at < T or not 0 <= shock_at <= T:
        raise ValueError("step_at and shock_at must lie inside the horizon.")
    b = get_baseline_parameters()
    c = float(b["seller_cost_rate"] if cost_rate is None else cost_rate)
    mt = margin_rate(Levers.baseline(), c) if margin_target is None else margin_target
    target = np.ones(T)
    target[step_at:] = 1.0 + uplift
    shock = np.ones(T)
    if shock_at < T:
        shock[shock_at:] = 1.0 + shock_pct
    return Scenario(target, float(mt), shock, shock.copy() if forecast_known else np.ones(T),
                    step_at, shock_at)


@dataclass(frozen=True)
class NominalModel:
    """What the controller BELIEVES (may differ from the true plant)."""
    elasticity: float
    cost_rate: float
    orders_loop: FOPDT
    margin_loop: FOPDT


def nominal_from(base: pd.DataFrame, assumed: PlantParams) -> NominalModel:
    return NominalModel(assumed.elasticity, assumed.seller_cost_rate,
                        identify_orders_loop(base, assumed), identify_margin_loop(base, assumed))


@dataclass(frozen=True)
class Design:
    kind1: str = "PI-AW"
    kind2: str = "PI-AW"
    rule: str = "SIMC"
    kp1: float | None = None   # None -> taken from the tuning rule
    ki1: float | None = None
    kp2: float | None = None
    ki2: float | None = None
    b: float = 0.5
    deadband1: float = 0.02
    deadband2: float = 0.003
    d_max: float = D_BOUNDS[1]     # the largest discount the owner allows, within D_BOUNDS
    ff_tau1: float | None = None   # None -> tau + theta_eff of the identified orders loop
    ff_tau2: float | None = None   # None -> same for the margin loop
    loop1: bool = True
    loop2: bool = True


def tuning_model(kind: str, m: FOPDT) -> FOPDT:
    """The model a variant is tuned on. A Smith predictor removes the plant's dead time from the loop."""
    return replace(m, theta=0.0) if kind == "PI-Smith" else m


def derivative_time(m: FOPDT) -> float:
    """IMC-PID derivative time (Rivera, Morari & Skogestad 1986): tau * theta / (2 tau + theta)."""
    th = m.theta_eff
    return m.tau * th / (2 * m.tau + th)


def _gains(design: Design, nm: NominalModel):
    g1 = gains_for(design.rule, tuning_model(design.kind1, nm.orders_loop))
    g2 = gains_for(design.rule, tuning_model(design.kind2, nm.margin_loop))
    return (design.kp1 if design.kp1 is not None else g1[0],
            design.ki1 if design.ki1 is not None else g1[1],
            design.kp2 if design.kp2 is not None else g2[0],
            design.ki2 if design.ki2 is not None else g2[1])


def _extra(kind: str, design: Design, loop: int, nm: "NominalModel") -> dict:
    if kind == "PI-2DOF":
        return {"b": design.b}
    if kind == "PI-FF":
        m = nm.orders_loop if loop == 1 else nm.margin_loop
        given = design.ff_tau1 if loop == 1 else design.ff_tau2
        return {"ff_tau": m.tau + m.theta_eff if given is None else given}
    if kind in ("PID", "PI-Smith"):
        m = nm.orders_loop if loop == 1 else nm.margin_loop
        if kind == "PID":
            kp = gains_for(design.rule, m)[0] if (design.kp1 if loop == 1 else design.kp2) is None else (design.kp1 if loop == 1 else design.kp2)
            return {"kd": kp * derivative_time(m)}
        return {"model_k": m.K, "model_tau": m.tau, "delay_samples": max(1, int(round(m.theta_eff)))}
    if kind == "PI-Velocity":
        return {"rate_limit": RATE_D if loop == 1 else RATE_K}
    if kind == "PI-Deadband":
        return {"deadband": design.deadband1 if loop == 1 else design.deadband2,
                "rate_limit": RATE_D if loop == 1 else RATE_K}
    return {}


def build_controllers(design: Design, nm: NominalModel):
    b = Levers.baseline()
    kp1, ki1, kp2, ki2 = _gains(design, nm)
    c1 = make_controller(design.kind1, kp1, ki1, b.discount, D_BOUNDS[0], min(design.d_max, D_BOUNDS[1]), direction=+1,
                         **_extra(design.kind1, design, 1, nm)) if design.loop1 else None
    c2 = make_controller(design.kind2, kp2, ki2, b.commission, *K_BOUNDS, direction=-1,
                         **_extra(design.kind2, design, 2, nm)) if design.loop2 else None
    return c1, c2


def _ff_discount(P, F, r, shock_hat, e_nom, d_max: float = D_BOUNDS[1]) -> float:
    """Lever that would deliver orders index r if the plant were exactly the nominal model."""
    m_needed = max(r / max(shock_hat, 1e-6), 1e-6)
    f = m_needed ** (1.0 / e_nom)
    return float(np.clip(1.0 - (f * (P + F) - F) / P, D_BOUNDS[0], d_max))


def _ff_commission(d, margin_target, cost_rate) -> float:
    """Static decoupler: commission that holds margin_target given this month's discount."""
    return float(np.clip(1.0 - (margin_target + cost_rate) / max(1.0 - d, 1e-6), *K_BOUNDS))


def run_closed_loop(base: pd.DataFrame, params: PlantParams, scn: Scenario,
                    nm: NominalModel, design: Design) -> pd.DataFrame:
    if len(base) != scn.T:
        raise ValueError("Scenario horizon must equal the number of months.")
    c1, c2 = build_controllers(design, nm)
    plant = MarketplacePlant(base, params, shock=scn.shock)
    ref = MarketplacePlant(base, params, shock=scn.shock)       # uncontrolled counterfactual
    lv0 = Levers.baseline()
    y1, y2 = 1.0, margin_rate(lv0, params.seller_cost_rate, params.pass_through)
    d_prev = lv0.discount
    rows = []
    for t in range(scn.T):
        P, F = base["P"].iloc[t], base["F"].iloc[t]
        s_t = F / (P + F)
        d, k = lv0.discount, lv0.commission
        sat1 = sat2 = False
        if c1 is not None:
            f_op = (1 - d_prev) * (1 - s_t) + s_t
            k_op = -nm.elasticity * (1 - s_t) * f_op ** (nm.elasticity - 1)
            ctx = {"u_ff": _ff_discount(P, F, scn.target[t], scn.shock_forecast[t], nm.elasticity, design.d_max),
                   "gain_ratio": nm.orders_loop.gain / max(k_op, 1e-9)}
            d = c1.update(scn.target[t], y1, ctx)
            sat1 = c1.saturated
        if c2 is not None:
            ctx2 = {"u_ff": _ff_commission(d, scn.margin_target, nm.cost_rate), "gain_ratio": 1.0}
            k = c2.update(scn.margin_target, y2, ctx2)
            sat2 = c2.saturated
        lv = Levers(0.0, d, 0.0, k)
        out = plant.advance(lv)
        rf = ref.advance(lv0)
        y1, y2, d_prev = out["orders_index"], out["seller_margin_rate"], d
        rows.append({
            "month": out["month"], "target": scn.target[t], "orders_index": out["orders_index"],
            "discount": d, "commission": k, "margin_rate": out["seller_margin_rate"],
            "margin_target": scn.margin_target, "orders": out["orders"], "nmv": out["nmv"],
            "commission_revenue": out["commission_revenue"], "seller_margin": out["seller_margin"],
            "customer_outlay": out["customer_outlay"], "plan_orders": out["plan_orders"],
            "shock": scn.shock[t], "sat_orders_loop": sat1, "sat_margin_loop": sat2,
            "base_orders": rf["orders"], "base_commission_revenue": rf["commission_revenue"],
            "base_seller_margin": rf["seller_margin"], "base_nmv": rf["nmv"],
        })
    return pd.DataFrame(rows).set_index("month")


# --------------------------------------------------------------------------- metrics
def loop_metrics(y: np.ndarray, r: np.ndarray, u: np.ndarray, step_at: int, shock_at: int,
                 sat: np.ndarray, band: float, ts: float = 1.0) -> dict:
    e = r - y
    t = np.arange(len(y)) * ts
    step = r[step_at] - r[max(step_at - 1, 0)] if step_at > 0 else 0.0
    win = slice(step_at, max(shock_at, step_at + 1))
    over = 0.0
    if abs(step) > 1e-12:
        over = max(0.0, (np.max((y[win] - r[win]) * np.sign(step))) / abs(step)) * 100.0
    # settling: first month after the step from which |e| stays inside the band until the shock
    settle = np.nan
    seg = np.abs(e[win]) <= band
    for i in range(len(seg)):
        if seg[i:].all():
            settle = float(i * ts)
            break
    rec = np.nan                                  # recovery after the shock
    if shock_at < len(y):
        seg2 = np.abs(e[shock_at:]) <= band
        for i in range(len(seg2)):
            if seg2[i:].all():
                rec = float(i * ts)
                break
    return {
        "IAE": float(np.sum(np.abs(e)) * ts), "ITAE": float(np.sum(t * np.abs(e)) * ts),
        "ISE": float(np.sum(e ** 2) * ts), "Overshoot %": over,
        "Settling (months)": settle, "Shock recovery (months)": rec,
        "Final error": float(np.mean(np.abs(e[-3:]))),
        "Control effort (TV)": float(np.sum(np.abs(np.diff(u)))),
        "Saturated months %": float(np.mean(sat) * 100.0),
    }


def business_metrics(df: pd.DataFrame) -> dict:
    d_comm = df["commission_revenue"].sum() - df["base_commission_revenue"].sum()
    d_ord = df["orders"].sum() - df["base_orders"].sum()
    floor = 0.9 * df["margin_target"].iloc[0]
    return {
        "Commission revenue vs uncontrolled %": 100 * d_comm / df["base_commission_revenue"].sum(),
        "Orders vs uncontrolled %": 100 * d_ord / df["base_orders"].sum(),
        "Seller margin vs uncontrolled %": 100 * (df["seller_margin"].sum() - df["base_seller_margin"].sum())
                                           / abs(df["base_seller_margin"].sum()),
        "Commission change per extra order (R$)": d_comm / d_ord if abs(d_ord) > 1e-9 else np.nan,
        "Months margin below 90% of target": int((df["margin_rate"] < floor).sum()),
    }


def evaluate(base: pd.DataFrame, params: PlantParams, scn: Scenario, nm: NominalModel,
             design: Design, noise_sd: float = 0.02, seeds: int = 5) -> dict:
    """Deterministic performance + Monte-Carlo noise robustness."""
    clean = replace(params, noise_sd=0.0)
    df = run_closed_loop(base, clean, scn, nm, design)
    band = 0.03
    m1 = loop_metrics(df["orders_index"].values, df["target"].values, df["discount"].values,
                      scn.step_at, scn.shock_at, df["sat_orders_loop"].values, band)
    m2 = loop_metrics(df["margin_rate"].values, df["margin_target"].values, df["commission"].values,
                      scn.step_at, scn.shock_at, df["sat_margin_loop"].values,
                      0.1 * scn.margin_target)
    tv_noisy, iae_noisy = [], []
    for s in range(seeds):
        dn = run_closed_loop(base, replace(params, noise_sd=noise_sd, seed=100 + s), scn, nm, design)
        mm = loop_metrics(dn["orders_index"].values, dn["target"].values, dn["discount"].values,
                          scn.step_at, scn.shock_at, dn["sat_orders_loop"].values, band)
        tv_noisy.append(mm["Control effort (TV)"])
        iae_noisy.append(mm["IAE"])
    out = {f"orders {k}": v for k, v in m1.items()}
    out.update({f"margin {k}": v for k, v in m2.items()})
    out.update(business_metrics(df))
    out["orders TV (noisy)"] = float(np.mean(tv_noisy))
    out["orders IAE (noisy)"] = float(np.mean(iae_noisy))
    stable = bool(np.all(np.isfinite(df["orders_index"])) and df["orders_index"].abs().max() < 5)
    out["stable"] = stable
    return out


def rank_designs(table: pd.DataFrame) -> pd.DataFrame:
    """Transparent rank-sum over tracking, overshoot, activity and margin protection."""
    cols = {"orders ITAE": 1, "orders Overshoot %": 1, "orders TV (noisy)": 1,
            "Months margin below 90% of target": 1, "margin IAE": 1}
    t = table.copy()
    t["Rank score"] = sum(t[c].rank(method="min") * w for c, w in cols.items())
    t.loc[~t["stable"], "Rank score"] = np.inf
    return t.sort_values("Rank score")


def compare_controllers(base, params, scn, nm, kinds=None, rule="SIMC", **design_kw) -> pd.DataFrame:
    from src.control.controllers import CONTROLLERS
    kinds = kinds or list(CONTROLLERS)
    rows = {}
    for k in kinds:
        rows[k] = evaluate(base, params, scn, nm, Design(kind1=k, kind2=k, rule=rule, **design_kw))
    return pd.DataFrame(rows).T


def compare_rules(base, params, scn, nm, kind="PI-AW", rules=None) -> pd.DataFrame:
    from src.control.tuning import RULES
    rules = rules or list(RULES)
    return pd.DataFrame({r: evaluate(base, params, scn, nm, Design(kind1=kind, kind2=kind, rule=r))
                         for r in rules}).T


def robustness_grid(base, true_elasticities, scn, nm, design: Design, base_params: PlantParams,
                    tau_factors=(0.6, 1.0, 1.6), theta_add=(0.0, 0.5)) -> pd.DataFrame:
    """Controller tuned on the nominal model, run against a grid of different truths."""
    rows = []
    for e in true_elasticities:
        for tf in tau_factors:
            for ta in theta_add:
                p = replace(base_params, elasticity=float(e), tau_months=base_params.tau_months * tf,
                            dead_time_months=base_params.dead_time_months + ta)
                m = evaluate(base, p, scn, nm, design, seeds=2)
                rows.append({"true elasticity": e, "tau x": tf, "extra dead time": ta,
                             "ITAE": m["orders ITAE"], "Overshoot %": m["orders Overshoot %"],
                             "Final error": m["orders Final error"], "stable": m["stable"],
                             "Margin months < 90%": m["Months margin below 90% of target"]})
    return pd.DataFrame(rows)

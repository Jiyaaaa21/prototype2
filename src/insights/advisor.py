"""
Rule-based expert advisor and controller recommender.

Every finding states WHAT was computed (evidence), WHY it matters, and the BASIS:
  Computed        measured in this session from the twin
  Arithmetic      follows from the assumption register by arithmetic
  Literature      published result (config/evidence.py)
  Control theory  textbook result, checked numerically here
No finding is a forecast.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd

from config.assumptions import get_baseline_parameters
from config.evidence import EVIDENCE
from src.control.closed_loop import (
    Design, K_BOUNDS, D_BOUNDS, business_metrics, evaluate, robustness_grid,
)
from src.control.controllers import CONTROLLERS
from src.control.plant import PlantParams, gain_matrix, rga_2x2
from src.control.tuning import RULES

SEVERITY_ORDER = {"critical": 0, "warning": 1, "info": 2}


@dataclass(frozen=True)
class Finding:
    title: str
    severity: str
    basis: str
    evidence: str
    action: str
    # The same finding in everyday words, built from the same numbers (used by the web dashboard).
    plain_title: str = ""
    plain_evidence: str = ""
    plain_action: str = ""


def break_even_discount(cost_rate: float, commission: float) -> float:
    """Discount at which seller margin hits zero: (1-d)(1-kappa) = c."""
    return 1.0 - cost_rate / (1.0 - commission)


def advise(base: pd.DataFrame, params: PlantParams, screen: pd.DataFrame, run: pd.DataFrame,
           design: Design, panel_pooled: dict, robustness: pd.DataFrame | None = None) -> list[Finding]:
    b = get_baseline_parameters()
    kappa0, c = float(b["commission_rate"]), float(b["seller_cost_rate"])
    out: list[Finding] = []

    # 1. loops that must not be closed
    bad = screen[screen["Sign flips"] & screen["KPI"].isin(["Platform commission revenue"])]
    if len(bad):
        lv = ", ".join(sorted(bad["Lever"].unique()))
        fp = bad["Flip elasticity"].dropna()
        out.append(Finding(
            "Do not close a PI loop on commission revenue", "warning", "Computed",
            f"With levers {lv}, the revenue gain changes sign near elasticity {fp.mean():.2f}; "
            f"published means range from -1.76 to -2.62 and category values vary widely.",
            "Control orders (discount) and seller margin (commission), whose gain signs hold for any "
            "elasticity below zero, and report revenue as a monitored outcome.",
            "Do not steer commission income automatically",
            f"Whether commission income rises or falls when you change {lv} depends on how customers react, and the answer "
            f"flips at a reaction of about {fp.mean():.2f}. Published averages run from -1.76 to -2.62, so the direction is not certain.",
            "Let the adjusters steer orders (with the discount) and what sellers keep (with the commission), and only watch commission income."))

    # 2. seller margin squeeze
    be0 = break_even_discount(c, kappa0)
    d_max = float(run["discount"].max())
    k_min = float(run["commission"].min())
    sev = "critical" if d_max > break_even_discount(c, K_BOUNDS[0]) else "warning" if d_max > 0.5 * be0 else "info"
    out.append(Finding(
        "Seller margin is thin: discounts are paid out of it", sev, "Arithmetic",
        f"At the baseline 20% commission a seller's margin reaches zero at a {be0:.1%} discount "
        f"(cost proxy {c:.1%} of price, an economy-wide retail figure). The loop reached a "
        f"{d_max:.1%} discount and lowered commission to {k_min:.1%}.",
        "Treat the cost proxy as indicative; confirm real seller margins before using discount depth "
        "beyond a few percent.",
        "Sellers' margin is thin, so discounts eat into it",
        f"At today's 20% commission a seller's estimated margin reaches zero at a {be0:.1%} discount (costs are a general retail "
        f"figure, {c:.1%} of the price). In this run the discount reached {d_max:.1%} and the commission was lowered to {k_min:.1%}.",
        "Treat the cost figure as an estimate. Check real seller margins before using discounts deeper than a few percent."))

    # 3. saturation / infeasible target
    for name, plain, col, lo, hi in (("orders loop (discount)", "discount adjuster", "sat_orders_loop", *D_BOUNDS),
                                     ("margin loop (commission)", "commission adjuster", "sat_margin_loop", *K_BOUNDS)):
        frac = float(run[col].mean())
        if frac >= 0.3:
            out.append(Finding(
                f"The {name} is pinned at its limit {frac:.0%} of the time", "critical" if frac >= 0.5 else "warning",
                "Computed",
                f"Lever bounds are {lo:.0%} to {hi:.0%}. While pinned, the target cannot be met and the "
                f"controller is not in control.",
                "Lower the target, widen the policy bounds, or add another lever (freight, price).",
                f"The {plain} was stuck at its limit {frac:.0%} of the time",
                f"Your limit is {lo:.0%} to {hi:.0%}. While it is stuck at the limit, the target cannot be met and the adjuster has no room left to act.",
                "Lower the target, widen your limits, or add another lever such as the delivery charge or the price."))

    # 4. cost of growth
    bm = business_metrics(run)
    cpe = bm["Commission change per extra order (R$)"]
    if np.isfinite(cpe) and cpe < 0:
        out.append(Finding(
            "Volume is being bought with platform revenue", "warning", "Computed",
            f"Versus the uncontrolled path, orders change {bm['Orders vs uncontrolled %']:+.1f}% while commission "
            f"revenue changes {bm['Commission revenue vs uncontrolled %']:+.1f}% ({cpe:+.0f} R$ per extra order).",
            "Set the growth target against the platform's value of an extra order (retention, lifetime value), "
            "which Olist cannot supply: only 3.1% of customers order twice.",
            "Extra orders are being bought with commission income",
            f"Compared with doing nothing, orders change {bm['Orders vs uncontrolled %']:+.1f}% while commission income changes "
            f"{bm['Commission revenue vs uncontrolled %']:+.1f}% ({cpe:+.0f} R$ per extra order).",
            "Weigh the target against what an extra order is worth to you (repeat purchases, lifetime value). Your data cannot "
            "supply that: only 3.1% of customers order twice."))

    # 5. windup
    if design.kind1 in ("P", "PI") and (run["sat_orders_loop"].any() or run["sat_margin_loop"].any()):
        out.append(Finding(
            "Use anti-windup", "warning", "Control theory",
            f"{design.kind1} saturated in the run and keeps integrating while pinned; after saturation it "
            f"over-corrects for several months.",
            "Prefer PI-AW, PI-Velocity or PI-FF.",
            "Choose an adjuster that recovers from its limits",
            f"The {design.kind1} adjuster hit a limit in this run and keeps building up correction while it is stuck, so it "
            f"over-corrects for several months afterwards.",
            "Prefer \"Steady corrector that recovers quickly\", \"Small-steps corrector\" or \"Looks ahead\"."))
    if design.kind1 == "P":
        out.append(Finding("P-only leaves a permanent offset", "warning", "Control theory",
                           "A proportional controller needs a standing error to hold a non-zero lever.",
                           "Add integral action (PI).",
                           "A simple-reaction adjuster always leaves a gap",
                           "It needs a standing gap between the target and the result to keep any discount going.",
                           "Use a steady corrector."))

    # 6. interaction
    G = gain_matrix(base, params)
    lam = rga_2x2(*G.ravel())
    if abs(lam - 1) > 0.2:
        out.append(Finding("Loops interact", "warning", "Computed",
                           f"Relative gain lambda11 = {lam:.2f} (1 = independent). Commission changes pass through to "
                           f"price, so each loop disturbs the other.",
                           "Use PI-FF with the decoupler, or detune the slower loop.",
                           "The two adjusters affect each other",
                           f"The interaction score is {lam:.2f} (1 means independent). A commission change feeds into price, so each "
                           f"adjuster disturbs the other.",
                           "Use \"Looks ahead\", which cancels most of this, or slow down the slower adjuster."))
    else:
        out.append(Finding("Interaction is one-way", "info", "Computed",
                           f"Relative gain lambda11 = {lam:.2f}: the discount moves seller margin, but commission "
                           f"does not move orders, so the margin loop can be fed the discount directly.",
                           "PI-FF's decoupler removes most of the margin dip caused by discounts.",
                           "The two adjusters interact in one direction only",
                           f"The interaction score is {lam:.2f}: the discount moves what sellers keep, but the commission does not move orders.",
                           "\"Looks ahead\" removes most of the dip in seller margin caused by discounts."))

    # 7. robustness
    if robustness is not None and len(robustness):
        bad = robustness[(~robustness["stable"]) | (robustness["Overshoot %"] > 50)]
        share = len(bad) / len(robustness)
        out.append(Finding(
            "Robustness to model error", "warning" if share > 0.15 else "info", "Computed",
            f"Tuned on elasticity {params.elasticity:.2f}, the design was run against {len(robustness)} different "
            f"plants; {share:.0%} became unstable or overshot by more than 50%.",
            "Detune (SIMC detuned) if the share is high; otherwise the tuning is acceptable." if share > 0.15
            else "No action needed.",
            "How well the design copes if the model is wrong",
            f"Set up for a customer reaction of {params.elasticity:.2f}, the design was tried against {len(robustness)} different "
            f"markets; {share:.0%} became unstable or overshot by more than 50%.",
            "Choose the slower, safer tuning style if this share is high." if share > 0.15 else "No action needed."))

    # 8. expert disagreement
    if panel_pooled["disagreement"] > 0.5:
        out.append(Finding(
            "Experts disagree on elasticity", "info", "Literature",
            f"Published means span {panel_pooled['min']:.2f} to {panel_pooled['max']:.2f}; pooled central value "
            f"{panel_pooled['mean']:.2f}, 80% interval {panel_pooled['p10']:.2f} to {panel_pooled['p90']:.2f}.",
            "Tune on the pooled value and test across the full range.",
            "Experts disagree about how customers react",
            f"The views span {panel_pooled['min']:.2f} to {panel_pooled['max']:.2f}; the pooled central value is "
            f"{panel_pooled['mean']:.2f}, with an 80% range of {panel_pooled['p10']:.2f} to {panel_pooled['p90']:.2f}.",
            "Set the adjuster up on the pooled value and test it across the full range."))

    # 9. dynamics are assumed
    out.append(Finding(
        "Demand lag and dead time are assumptions", "info", "Literature",
        f"Lag {params.tau_months} months and dead time {params.dead_time_months} months are user-set: Olist is "
        f"monthly with no price experiments, so response speed cannot be estimated from it. "
        f"Literature also finds promotional response differs from regular-price response (Fok et al. 2006), "
        f"which a single elasticity cannot capture.",
        "Treat controller timing as a design study. Calibrate with a live price test before acting on it.",
        "How fast customers respond is an assumption",
        f"A lag of {params.tau_months} months and a delay of {params.dead_time_months} months are your settings: monthly data with no "
        f"price tests cannot show how fast customers respond. Research also finds that promotions work differently from ordinary "
        f"price changes (Fok et al. 2006), which one number cannot capture.",
        "Treat adjuster timing as a design study and confirm it with a live price test before acting on it."))

    return sorted(out, key=lambda f: SEVERITY_ORDER[f.severity])


def recommend_design(base: pd.DataFrame, params: PlantParams, scn, nm, panel,
                     kinds=None, rules=None, top_robust: int = 8) -> pd.DataFrame:
    """Rank every controller x tuning-rule pair: nominal performance, then robustness."""
    kinds = kinds or list(CONTROLLERS)
    rules = rules or list(RULES)
    rows = {}
    for k in kinds:
        for r in rules:
            m = evaluate(base, params, scn, nm, Design(kind1=k, kind2=k, rule=r), seeds=3)
            rows[(k, r)] = m
    t = pd.DataFrame(rows).T
    t.index.names = ["Controller", "Tuning"]
    for c in ["orders ITAE", "orders Overshoot %", "orders TV (noisy)", "Months margin below 90% of target",
              "margin IAE"]:
        t[c] = t[c].astype(float)
    t["stable"] = t["stable"].astype(bool)
    t["Nominal score"] = (t["orders ITAE"].rank() + t["orders Overshoot %"].rank() + t["orders TV (noisy)"].rank()
                          + t["Months margin below 90% of target"].rank() + t["margin IAE"].rank())
    t.loc[~t["stable"], "Nominal score"] = np.inf
    t = t.sort_values("Nominal score")
    elas = panel.robustness_set()
    worst, fail = {}, {}
    for (k, r) in list(t.index[:top_robust]):
        g = robustness_grid(base, elas, scn, nm, Design(kind1=k, kind2=k, rule=r), params,
                            tau_factors=(0.6, 1.6), theta_add=(0.0, 0.5))
        worst[(k, r)] = float(g["ITAE"].max())
        fail[(k, r)] = float(((~g["stable"]) | (g["Overshoot %"] > 50)).mean())
    t["Worst-case ITAE"] = pd.Series(worst)
    t["Robustness failure share"] = pd.Series(fail)
    top = t.dropna(subset=["Worst-case ITAE"]).copy()
    top["Final score"] = (top["Nominal score"].rank() + 2 * top["Worst-case ITAE"].rank()
                          + 2 * top["Robustness failure share"].rank(method="min"))
    top = top.sort_values("Final score")
    return top

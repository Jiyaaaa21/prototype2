"""
Dynamic Twin (live simulation). Every number comes from src.control (the closed-loop engine reconciled
to the static scenario engine). This module chooses what to show, names it in plain language and writes the
sentences; it calculates nothing of its own beyond formatting.
"""
from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Callable

import numpy as np
import pandas as pd

from src.api.overview import API_VERSION, clean
from src.api.schemas import (AdviceRequest, AdviceResult, CompareRequest, CompareResult, DynamicRequest, RobustResult, DynamicResult, DynSetup, ExpertsRequest, ExpertsResult,
                             ImpactRequest, ImpactResult)
from src.api.service import NotReady
from src.control.closed_loop import (D_BOUNDS, K_BOUNDS, Design, business_metrics, make_scenario, nominal_from,
                                     run_closed_loop)
from src.control.controllers import CONTROLLERS, DESCRIPTIONS
from src.control.plant import OPERATING_END, OPERATING_START, PlantParams
from src.control.tuning import RULE_REFERENCES, RULES
from src.control.closed_loop import compare_controllers, compare_rules, robustness_grid
from src.control.tuning import tune_table
from src.insights.advisor import advise, recommend_design
from src.insights.expert_panel import Expert, ExpertPanel
from src.insights.kpi_ranking import (OUTCOMES, composite_driver_rank, controllability_screen, historical_driver_ranking,
                                      lever_tornado, rank_drivers)

log = logging.getLogger("biztwin.api")
DYNAMIC_VERSION = "dynamic-1.0"


class BadInput(Exception):
    """The request is well-formed but does not fit the data (for example a month outside the window)."""

# kind -> (plain name, when it is a good choice)
CONTROLLER_PLAIN = {
    "P": ("Simple reaction only", "Reacts to the gap but never fully closes it. Shown as the baseline for comparison."),
    "PI": ("Steady corrector", "Keeps correcting until the gap closes, but can overshoot after hitting a limit."),
    "PI-AW": ("Steady corrector that recovers quickly", "Closes the gap and bounces back fast after a limit is hit. A sensible default."),
    "PI-Velocity": ("Small-steps corrector", "Changes the lever in small steps. Smooth, never jumps."),
    "PI-2DOF": ("Gentle on new targets", "Overshoots less when the target changes, and still handles sudden shocks."),
    "PI-FF": ("Looks ahead", "Uses what it knows about coming targets and announced events to act before the gap appears."),
    "PI-GS": ("Self-adjusting", "Re-scales how hard it pushes as delivery charges and discount depth change."),
    "PI-Deadband": ("Ignores small wobbles", "Leaves prices alone for small gaps: fewer, bigger moves and less chasing of noise."),
}
RULE_PLAIN = {
    "Ziegler-Nichols": "Aggressive: acts fast, may swing.",
    "Cohen-Coon": "Strong against shocks, but fragile when the delay is long.",
    "SIMC": "Tight but robust. A sensible default.",
    "SIMC (detuned)": "Slower and safer.",
    "IMC": "Smooth and steady.",
}
# request field -> (label, help, unit, min, max, step, group)
SLIDERS = [
    ("orders_target_pct", "Sales target compared with plan", "How many more (or fewer) orders you want each month than the plan, which is what actually happened. 10 means ten percent more orders.", "%", -20, 30, 1, "target"),
    ("target_month", "Target starts in month number", "Month 0 is the first month, January 2017.", "", 0, 15, 1, "target"),
    ("shock_pct", "Sudden change in demand", "A one-off jump or drop in what customers want, from outside your control. Negative means demand falls.", "%", -30, 30, 1, "target"),
    ("shock_month", "Demand change arrives in month number", "Month 0 is the first month, January 2017.", "", 1, 19, 1, "target"),
    ("true_elasticity", "How strongly customers really react to price", "Pre-filled with the average of two published studies. Your sales data cannot measure this, so treat it as an assumption.", "", -4.0, -0.3, 0.05, "market"),
    ("lag_months", "How slowly customers respond (months)", "After a price move, customers take time to change what they buy. This is an assumption: monthly data cannot measure it.", "", 0.5, 4.0, 0.1, "market"),
    ("dead_time_months", "Delay before anything happens (months)", "Time between a price move and the first visible effect. This is an assumption.", "", 0.0, 2.0, 0.25, "market"),
    ("noise_pct", "Random ups and downs in demand", "Everyday randomness in monthly orders. Higher means a noisier month-to-month picture.", "%", 0.0, 6.0, 0.5, "market"),
    ("assumed_elasticity", "How strongly the controller thinks customers react", "Set it different from the real value to see what happens when the controller is wrong about customers.", "", -4.0, -0.3, 0.05, "controller"),
]
DEFAULTS = {"orders_target_pct": 10.0, "target_month": 3, "shock_pct": -10.0, "shock_month": 10,
            "lag_months": 1.5, "dead_time_months": 0.5, "noise_pct": 2.0}

SOURCES = [
    ("Prices, delivery charges, orders", "From your sales data", f"Olist tables, {OPERATING_START} to {OPERATING_END}"),
    ("Commission 20%, seller costs 72.67%", "From published sources, not your data", "Published press and IBGE statistics (see the What-If page)"),
    ("Price elasticity", "Assumption", "Average of two published studies (Tellis 1988, Bijmolt et al. 2005). Your data cannot measure it."),
    ("Customer response speed and delay", "Assumption", "Monthly data with no price tests cannot show timing."),
    ("Limits on the controllers", "Your own limits", "Discount 0% to 20%, commission 10% to 25%."),
    ("Delivery times and reviews", "From your sales data", "Only watched: the data does not support a link to sales."),
]
LIMITS = [
    "Customer response speed and delay are assumptions. Treat controller timing as a design study and confirm it with a live price test.",
    "Price elasticity is not measured on your customers. One value stands for both price changes and promotions, though research finds promotions behave differently.",
    "Seller costs are a general retail figure. At a 20% commission, seller margin reaches zero at roughly a 9% discount.",
    "A commission change does not change demand in this model.",
    "Results are a design study on a past period, not a forecast.",
    "Only January 2017 to August 2018 is used. Earlier and later months have too few orders.",
]
GLOSSARY = [
    {"term": "Controller", "meaning": "A rule that checks the result each month and adjusts a lever (discount or commission) to bring it back to the target."},
    {"term": "Orders index", "meaning": "Orders compared with plan. 1.00 means exactly as planned, 1.10 means ten percent more."},
    {"term": "Uncontrolled", "meaning": "What would have happened if you had changed nothing and left prices as they were."},
    {"term": "Lever pinned at its limit", "meaning": "The controller wanted to go further, but your limit stopped it. Often a sign the target is hard to reach."},
    {"term": "Seller margin", "meaning": "What sellers keep after the commission and their estimated costs, as a share of sales."},
    {"term": "Demand change (shock)", "meaning": "A sudden shift in what customers want that you did not cause, such as a competitor or a holiday."},
    {"term": "Tracking error", "meaning": "How far orders are from the target at the end, in index points."},
]


DRIVER_PLAIN = {
    "Product price (-10% to +10%)": "Product price, from 10% lower to 10% higher",
    "Discount (0% to 10%)": "Discount, from none to 10%",
    "Freight charge (-20% to +20%)": "Delivery charge, from 20% lower to 20% higher",
    "Commission (19% to 21%, published range)": "Marketplace commission, between 19% and 21% (published rates)",
    "Commission (10% to 25%, policy bounds)": "Marketplace commission, between 10% and 25% (your limits)",
    "Demand shock (-10% to +10%)": "Sudden change in demand, from 10% lower to 10% higher",
    "Price elasticity (-2.62 to -0.80, judged at a 5% discount)": "How strongly customers react to price (-2.62 to -0.80), judged with a 5% discount",
    "Seller cost rate (IBGE 2016-18 range)": "Sellers' costs, within the range seen in 2016 to 2018",
}
BASIS_PLAIN = {
    "What-if range": ("A range we chose to test", "tested"),
    "Literature": ("Published research", "research"),
    "External (IBGE)": ("Published statistics", "statistics"),
    "External (published 19-21%)": ("Published marketplace rates", "rates"),
    "Policy bounds (user-set)": ("Your own limits", "limits"),
}
OUTCOME_PLAIN = {"commission_revenue": "Marketplace commission income", "seller_margin": "What sellers keep (estimate)",
                 "orders": "Orders", "customer_outlay": "What customers pay"}
LEVER_PLAIN = {"discount": "Discount", "price": "Price", "freight": "Delivery charge", "commission": "Marketplace commission"}
HISTORY_PLAIN = {"delivery_days": "Delivery time", "late_share": "Share of late deliveries", "review_score": "Review score",
                 "new_customer_share": "Share of new customers", "avg_order_value": "Average order value",
                 "freight_ratio": "Delivery charge as a share of price"}
SEVERITY_PLAIN = {"critical": ("act", "Act on this"), "warning": ("look", "Worth a look"), "info": ("info", "For your information")}
SHORT_CONTROLLERS = ["P", "PI", "PI-AW", "PI-FF"]
SHORT_RULES = ["SIMC", "SIMC (detuned)", "Ziegler-Nichols"]
COMPARE_COLUMNS = [
    ("gap", "Gap to the goal at the end", "How far orders are from the goal in the last 3 months, in index points. Smaller is better."),
    ("overshoot", "Overshoot", "How far orders went past the goal after the target changed. None is best."),
    ("settle", "Months to settle", "Months after the target changed until orders stayed close to the goal."),
    ("recover", "Months to recover", "Months after the demand change until orders were back close to the goal."),
    ("moves", "Discount movement", "Total points the discount moved over the period, with everyday randomness. Lower means calmer, with fewer price changes."),
    ("limit", "Time at the limit", "Share of months the discount was stuck at your limit."),
    ("sellers", "Months sellers' margin dipped", "Months sellers kept less than 90% of what they keep today."),
    ("orders", "Orders vs doing nothing", "Total orders over the period compared with changing nothing."),
    ("income", "Commission income vs doing nothing", "Marketplace commission income over the period compared with changing nothing."),
]
COMPARE_CAVEATS = [
    "Everything here is a design study on a past period, not a forecast.",
    "How customers react and how fast are assumptions: your data cannot measure them.",
    "A calm adjuster is not always a better one: compare how close to the goal it gets as well.",
    "\"Steady corrector\" and \"Steady corrector that recovers quickly\" give the same result until the discount hits your limit; after that they can differ.",
]
ROBUST_CAVEATS = [
    "This is design guidance under assumed conditions, not a forecast.",
    "Nominal and stress-test results depend on the customer reaction and timing you set and on the expert views.",
    "Several designs often score close together: treat the first place as a good choice, not the only one.",
]


def _months(v: float) -> str:
    return "Never settled" if not np.isfinite(v) else f"{v:.0f} month{'s' if round(v) != 1 else ''}"


def _cells(m: dict) -> dict:
    over = float(m["orders Overshoot %"])
    return {"gap": f"{float(m['orders Final error']) * 100:.1f} points", "overshoot": "None" if over < 0.05 else f"{over:.0f}%",
            "settle": _months(float(m["orders Settling (months)"])), "recover": _months(float(m["orders Shock recovery (months)"])),
            "moves": f"{float(m['orders TV (noisy)']) * 100:.0f} points", "limit": f"{float(m['orders Saturated months %']):.0f}% of months",
            "sellers": f"{int(m['Months margin below 90% of target'])} of {{n}}",
            "orders": f"{float(m['Orders vs uncontrolled %']):+.1f}%", "income": f"{float(m['Commission revenue vs uncontrolled %']):+.1f}%"}


def _tags(table: pd.DataFrame) -> dict:
    """Badges among the rows that actually settled on the goal (as the engine defines it); if none did, among all stable rows."""
    ok = table[table["stable"].astype(bool)]
    elig = ok[ok["orders Settling (months)"].astype(float).notna()]
    pool = elig if len(elig) else ok
    out: dict = {k: [] for k in table.index}
    for col, tag in (("orders ITAE", "Closest to the goal"), ("orders TV (noisy)", "Calmest"), ("Months margin below 90% of target", "Kindest to sellers")):
        v = pool[col].astype(float)
        for k in v.index[np.isclose(v, v.min(), rtol=1e-9, atol=1e-12)]:
            out[k].append(tag)
    return out


IMPACT_CAVEATS = [
    "The ranking depends on the ranges tested. Each driver shows where its range comes from.",
    "These are what-if swings on a past period, not forecasts.",
    "Seller costs are a general retail figure, so anything about what sellers keep is an estimate.",
]


def _meta() -> dict:
    return {"api_version": API_VERSION, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "formula_versions": {"dynamic": DYNAMIC_VERSION}}


def _signed(v: float, digits: int = 1) -> str:
    return f"{v:+.{digits}f}%"


def default_elasticity() -> float:
    return float(np.clip(round(ExpertPanel().pooled()["mean"], 2), -4.0, -0.3))


def _direction(v: float, word_up: str, word_down: str) -> str:
    return f"{abs(v):.1f}% {word_up if v > 0 else word_down}" if abs(v) >= 0.05 else "no different"


class DynamicService:
    """Builds the monthly baseline once in the background, then runs the simulation live."""

    def __init__(self, loader: Callable[[], pd.DataFrame]) -> None:
        self._loader = loader
        self._lock = threading.Lock()
        self._state, self._detail, self._base, self._hist, self._thread = "preparing", None, None, None, None
        self._done = threading.Event()

    def start(self) -> None:
        with self._lock:
            if self._thread is not None:
                return
            self._thread = threading.Thread(target=self._run, name="dynamic-loader", daemon=True)
            self._thread.start()

    def wait(self, timeout: float | None = None) -> bool:
        return self._done.wait(timeout)

    def _run(self) -> None:
        try:
            loaded = self._loader()
            base, operational = loaded if isinstance(loaded, tuple) else (loaded, None)
            hist = historical_driver_ranking(operational) if operational is not None else None
            with self._lock:
                self._base, self._hist, self._state = base, hist, "ready"
        except Exception as exc:
            log.exception("dynamic twin preparation failed")
            with self._lock:
                self._state, self._detail = "failed", f"{type(exc).__name__}: {exc}"
        finally:
            self._done.set()

    def _ready(self) -> pd.DataFrame:
        with self._lock:
            if self._state != "ready":
                raise NotReady(self._state, self._detail)
            return self._base

    def status(self) -> dict:
        with self._lock:
            return {"state": self._state, "detail": self._detail}

    def setup(self) -> dict:
        base = self._ready()
        e = default_elasticity()
        d = dict(DEFAULTS, true_elasticity=e, assumed_elasticity=e)
        sliders = [{"key": k, "label": lab, "help": h, "unit": u, "min": float(lo), "max": float(hi), "step": float(st),
                    "default": float(d[k]), "group": g} for k, lab, h, u, lo, hi, st, g in SLIDERS]
        payload = {
            "meta": _meta(),
            "window": {"start": str(base.index[0]), "end": str(base.index[-1]), "months": int(len(base)),
                       "month_labels": [pd.Period(m).strftime("%B %Y") for m in base.index],
                       "note": "Orders are compared with plan, so the strong growth of the business over these months does not distort the picture."},
            "sliders": sliders,
            "controllers": [{"id": k, "label": CONTROLLER_PLAIN[k][0], "plain": CONTROLLER_PLAIN[k][1], "technical": f"{k}: {DESCRIPTIONS[k]}"} for k in CONTROLLERS],
            "rules": [{"id": k, "label": k, "plain": RULE_PLAIN[k], "technical": RULE_REFERENCES[k]} for k in RULES],
            "default_controller": "PI-AW", "default_rule": "SIMC",
            "discount_limit_pct": D_BOUNDS[1] * 100, "commission_low_pct": K_BOUNDS[0] * 100, "commission_high_pct": K_BOUNDS[1] * 100,
            "sources": [{"item": a, "status": b, "note": c} for a, b, c in SOURCES],
            "limits": LIMITS, "glossary": GLOSSARY,
        }
        payload = clean(payload)
        DynSetup.model_validate(payload)
        return payload

    def _simulate(self, req: DynamicRequest):
        base = self._ready()
        T = len(base)
        if req.controller not in CONTROLLERS:
            raise KeyError("Unknown controller. Choose one from the list.")
        if req.rule not in RULES:
            raise KeyError("Unknown tuning rule. Choose one from the list.")
        if req.target_month >= T or req.shock_month > T:
            raise BadInput(f"Choose months inside the {T}-month window (month 0 to {T - 1}).")
        warnings = []
        if req.shock_month < req.target_month:
            warnings.append("The demand change arrives before the target starts, so the response to the target is not shown cleanly.")
        true_p = PlantParams(elasticity=req.true_elasticity, tau_months=req.lag_months, dead_time_months=req.dead_time_months,
                             noise_sd=req.noise_pct / 100)
        assumed = PlantParams(elasticity=req.assumed_elasticity, tau_months=req.lag_months, dead_time_months=req.dead_time_months)
        nm = nominal_from(base, assumed)
        scn = make_scenario(T, uplift=req.orders_target_pct / 100, step_at=req.target_month, shock_pct=req.shock_pct / 100,
                            shock_at=req.shock_month, forecast_known=req.shock_announced)
        design = Design(kind1=req.controller, kind2=req.controller, rule=req.rule)
        df = run_closed_loop(base, true_p, scn, nm, design)
        return base, true_p, assumed, nm, scn, design, df, warnings

    def run(self, req: DynamicRequest) -> dict:
        base, true_p, assumed, nm, scn, design, df, warnings = self._simulate(req)
        bm = business_metrics(df)
        last = df.iloc[-6:]
        err = float((last["target"] - last["orders_index"]).abs().mean())
        pin = float(df["sat_orders_loop"].mean())
        months = []
        for i, (m, r) in enumerate(df.iterrows()):
            months.append({"month": str(m), "index": i, "target": float(r["target"]), "uncontrolled_index": float(r["base_orders"] / r["plan_orders"]),
                           "orders_index": float(r["orders_index"]), "discount_pct": float(r["discount"] * 100), "commission_pct": float(r["commission"] * 100),
                           "margin_pct": float(r["margin_rate"] * 100), "margin_target_pct": float(r["margin_target"] * 100),
                           "commission_revenue": float(r["commission_revenue"]), "uncontrolled_commission_revenue": float(r["base_commission_revenue"]),
                           "orders": float(r["orders"]), "sales_value": float(r["nmv"]), "seller_margin": float(r["seller_margin"]),
                           "discount_pinned": bool(r["sat_orders_loop"]), "commission_pinned": bool(r["sat_margin_loop"])})
        o, c, s = bm["Orders vs uncontrolled %"], bm["Commission revenue vs uncontrolled %"], bm["Seller margin vs uncontrolled %"]
        cards = [
            {"key": "orders", "label": "Orders compared with doing nothing", "value_text": _signed(o), "sub": "whole period",
             "help": "Total orders over the period with the controllers, against total orders if nothing had been changed."},
            {"key": "commission", "label": "Marketplace commission income", "value_text": _signed(c), "sub": "whole period, watched not controlled",
             "help": "Reported but never steered: whether it goes up or down depends on the customer reaction, which is unknown."},
            {"key": "seller_margin", "label": "What sellers keep", "value_text": _signed(s), "sub": "whole period",
             "help": "Sellers' estimated margin with the controllers, against doing nothing."},
            {"key": "tracking", "label": "Gap to the sales target at the end", "value_text": f"{err * 100:.1f} points", "sub": "average of the last 6 months",
             "help": "Orders index points between the target and what happened. Smaller is better."},
            {"key": "pinned", "label": "Months the discount hit its limit", "value_text": f"{pin * 100:.0f}% of months", "sub": f"limit {D_BOUNDS[1]:.0%}",
             "help": "If this is high, the target cannot be reached with a discount under your limit."},
        ]
        headline = [
            f"With the controllers on, orders over the period were {_direction(o, 'above', 'below')} what they would have been with no changes, "
            f"and marketplace commission income was {_direction(c, 'above', 'below')}.",
            f"Sellers kept {_direction(s, 'more', 'less')} than with no changes, and by the end orders were {err * 100:.1f} index points from the target on average.",
            (f"The discount hit your {D_BOUNDS[1]:.0%} limit in {pin * 100:.0f}% of months, so the target was probably too ambitious."
             if pin >= 0.25 else f"The discount stayed within your {D_BOUNDS[1]:.0%} limit in {100 - pin * 100:.0f}% of months."),
        ]
        payload = clean({
            "meta": _meta(), "name": req.name.strip(), "headline": headline, "warnings": warnings, "cards": cards, "months": months,
            "controller_text": f"{CONTROLLER_PLAIN[req.controller][0]}. {CONTROLLER_PLAIN[req.controller][1]}",
            "rule_text": f"{req.rule}: {RULE_PLAIN[req.rule]}",
            "caveats": ["This is a design study on a past period, not a forecast.",
                        "How customers react and how fast are assumptions; your data cannot measure them.",
                        "Commission income is watched but not steered, because its direction depends on the unknown customer reaction."],
        })
        DynamicResult.model_validate(payload)
        return payload

    # ---- what matters most
    def impact(self, req: ImpactRequest) -> dict:
        base = self._ready()
        tor = lever_tornado(base, PlantParams(elasticity=req.assumed_elasticity))
        if req.rank_by == "combined":
            r = composite_driver_rank(tor)
            col, rank_label = "Composite impact (0-100)", "Combined effect on commission income, what sellers keep and orders (0 to 100)"
        else:
            r = rank_drivers(tor, req.rank_by)
            col, rank_label = f"Swing % - {OUTCOMES[req.rank_by]}", f"How far {OUTCOME_PLAIN[req.rank_by].lower()} moves across the range tested (%)"
        rows = []
        for _, x in r.iterrows():
            basis, kind = BASIS_PLAIN[x["Range basis"]]
            score = float(x[col])
            rows.append({"rank": int(x["Rank"]), "driver": DRIVER_PLAIN.get(x["Driver"], x["Driver"]), "basis": basis, "basis_kind": kind,
                         "score": score, "score_text": f"{score:.0f} out of 100" if req.rank_by == "combined" else f"{score:.1f}% swing",
                         "swings": {k: float(x[f"Swing % - {OUTCOMES[k]}"]) for k in OUTCOMES}})
        biggest = max((x["score"] for x in rows), default=0.0)
        for x in rows:
            x["bar_pct"] = 100.0 * x["score"] / biggest if biggest > 0 else 0.0
        top = rows[:3]
        if req.rank_by == "combined":
            head = [f"Looking at commission income, what sellers keep and orders together, the biggest driver is \"{top[0]['driver']}\", "
                    f"followed by \"{top[1]['driver']}\" and \"{top[2]['driver']}\"."]
        else:
            head = [f"For {OUTCOME_PLAIN[req.rank_by].lower()}, the biggest driver is \"{top[0]['driver']}\": across the range tested it moves the result by "
                    f"{top[0]['score']:.0f}%. Next is \"{top[1]['driver']}\" ({top[1]['score']:.0f}%)."]
        head.append("The ranking depends on the ranges tested, so each driver shows where its range comes from.")

        sc = controllability_screen(base, PlantParams(elasticity=req.assumed_elasticity))
        safe = []
        for _, c in sc.iterrows():
            lever, res = LEVER_PLAIN[c["Lever"]], OUTCOME_PLAIN[[k for k, v in OUTCOMES.items() if v == c["KPI"]][0]]
            if c["No effect"]:
                verdict, text = "none", "No effect in this model"
            elif c["Sign flips"]:
                verdict, text = "unsafe", f"Unsafe to automate: the effect reverses at a customer reaction of {c['Flip elasticity']:.2f}"
            else:
                verdict, text = "safe", f"Safe to automate: each extra point moves it by {c['Gain min (%/pp)']:+.2f}% to {c['Gain max (%/pp)']:+.2f}%"
            safe.append({"result": res, "lever": lever, "verdict": verdict, "text": text})

        hist, hist_rows = self._hist, []
        if hist is not None:
            for _, h in hist.iterrows():
                lab = HISTORY_PLAIN.get(h["KPI (lag 1 month)"], h["KPI (lag 1 month)"])
                dist = bool(h["Distinguishable from 0"])
                hist_rows.append({"rank": int(h["Rank"]), "label": lab, "rho": float(h["Spearman rho"]), "low": float(h["90% low"]), "high": float(h["90% high"]),
                                  "n_months": int(h["n months"]), "distinguishable": dist,
                                  "text": (f"A link to next month's order growth can be seen ({h['Spearman rho']:+.2f})." if dist
                                           else f"No clear link to next month's order growth ({h['Spearman rho']:+.2f}, 90% range {h['90% low']:+.2f} to {h['90% high']:+.2f}).")})
            n = int(hist["n months"].min())
            names = [r["label"] for r in hist_rows if r["distinguishable"]]
            summary = (f"A link can be seen for: {', '.join(names)}. Treat it as a hint only: there are just {n} monthly points." if names else
                       f"Over these {n} months, none of these shows a clear link to next month's orders, so the twin does not treat them as levers. "
                       "Delivery times may look linked to orders because busy months slow deliveries, not the other way round. They are watched, not steered.")
        else:
            summary = "History is not available."
        payload = clean({
            "meta": _meta(), "headline": head, "rank_label": rank_label, "outcomes": [{"key": k, "label": OUTCOME_PLAIN[k]} for k in OUTCOMES], "rows": rows,
            "safe_title": "Which results can an automatic adjuster safely steer?",
            "safe_explanation": "An adjuster needs a lever whose effect always points the same way, whatever the customer reaction. Where the effect can reverse, "
                                "the adjuster could make things worse instead of better. That is why the twin steers orders with the discount and what sellers keep "
                                "with the commission, and only watches commission income.",
            "levers": list(LEVER_PLAIN.values()), "results": [OUTCOME_PLAIN[k] for k in OUTCOMES], "safe": safe,
            "history_title": "What your own history says about delivery, reviews and customers", "history_summary": summary, "history": hist_rows,
            "caveats": IMPACT_CAVEATS})
        ImpactResult.model_validate(payload)
        return payload

    # ---- experts and advice
    @staticmethod
    def _panel(experts, spread: float) -> ExpertPanel:
        panel = ExpertPanel(spread=spread)
        for e in experts:
            panel = panel.with_expert(Expert(e.name.strip(), e.elasticity, e.confidence, "User judgement"))
        return panel

    def experts(self, req: ExpertsRequest) -> dict:
        panel = self._panel(req.experts, req.spread)
        p = panel.pooled()
        tbl = panel.table()
        rows = [{"name": r["Expert"], "elasticity": float(r["Elasticity"]), "confidence": float(r["Confidence"]), "weight_text": f"{r['Pool weight'] * 100:.0f}%",
                 "basis": "Published research" if r["Basis"] == "Literature" else "Your own judgement"} for _, r in tbl.iterrows()]
        cards = [
            {"key": "central", "label": "Central estimate", "value_text": f"{p['mean']:.2f}", "sub": "how strongly customers react to price", "help": "All the views combined, each weighted by its confidence."},
            {"key": "range", "label": "80% range", "value_text": f"{p['p10']:.2f} to {p['p90']:.2f}", "sub": "of the combined views", "help": "The range that covers 80% of the combined opinion, given the spread you set."},
            {"key": "count", "label": "Views included", "value_text": str(p["n_experts"]), "sub": "published studies and your own", "help": "Two published averages, plus any you add."},
            {"key": "gap", "label": "Disagreement", "value_text": f"{p['disagreement']:.2f}", "sub": "gap between the highest and lowest view", "help": "A large gap means the answer is uncertain: test designs across the whole range."},
        ]
        payload = clean({"meta": _meta(),
                         "sentence": f"Putting all {p['n_experts']} views together, the central estimate is {p['mean']:.2f}, with an 80% range of {p['p10']:.2f} to {p['p90']:.2f}. "
                                     "Your own sales data cannot measure this, which is why expert views are used.",
                         "cards": cards, "rows": rows, "suggested_value": float(np.clip(round(p["mean"], 2), -4.0, -0.3)),
                         "caveats": ["Published averages come from other markets, not from your customers.",
                                     "The spread of each view is your own setting: nothing in the data fixes it.",
                                     "Views you add are labelled as your own judgement and are kept in your browser only."]})
        ExpertsResult.model_validate(payload)
        return payload

    def advice(self, req: AdviceRequest) -> dict:
        base, true_p, assumed, nm, scn, design, df, _ = self._simulate(req)
        panel = self._panel(req.experts, req.spread)
        screen = controllability_screen(base, assumed)
        rob = robustness_grid(base, panel.robustness_set(), scn, nm, design, assumed, tau_factors=(0.6, 1.6), theta_add=(0.0, 0.5))
        findings = [{"severity": SEVERITY_PLAIN[f.severity][0], "severity_label": SEVERITY_PLAIN[f.severity][1], "title": f.plain_title,
                     "evidence": f.plain_evidence, "action": f.plain_action, "basis": f.basis}
                    for f in advise(base, true_p, screen, df, design, panel.pooled(), rob)]
        loop = nm.orders_loop
        tune = tune_table(loop)
        tuning = [{"rule": r["Rule"], "plain": RULE_PLAIN[r["Rule"]], "kp": float(r["Kp"]), "ki": float(r["Ki"]), "reference": r["Reference"]} for _, r in tune.iterrows()]
        payload = clean({"meta": _meta(),
                         "timing_sentence": f"Testing the model with a small discount shows customers respond with a lag of about {loop.tau:.1f} months, after a delay of about "
                                            f"{loop.theta_eff:.1f} months (this includes {loop.ts:.0f} month because decisions are made monthly). The tuning styles below turn that into settings.",
                         "tuning": tuning, "findings": findings,
                         "caveats": ["Findings are rules applied to the numbers above. They are suggestions, not forecasts, and the decision is yours.",
                                     "Customer response speed and the reaction to price are assumptions."]})
        AdviceResult.model_validate(payload)
        return payload

    # ---- compare adjusters
    def compare(self, req: CompareRequest) -> dict:
        base, true_p, assumed, nm, scn, design, df0, _ = self._simulate(req)
        T = len(base)
        kinds = list(CONTROLLERS) if req.show_all else SHORT_CONTROLLERS
        rules = list(RULES) if req.show_all else SHORT_RULES
        if req.controller not in kinds:
            kinds = kinds + [req.controller]
        if req.rule not in rules:
            rules = rules + [req.rule]
        a = compare_controllers(base, true_p, scn, nm, kinds=kinds, rule=req.rule)
        b = compare_rules(base, true_p, scn, nm, kind=req.controller, rules=rules)
        tags_a, tags_b = _tags(a), _tags(b)

        def rows(t, tags, label, plain):
            out = []
            for k, m in t.iterrows():
                cells = _cells(m.to_dict())
                cells["sellers"] = cells["sellers"].replace("{n}", str(T))
                out.append({"id": k, "label": label(k), "plain": plain(k), "stable": bool(m["stable"]), "tags": tags[k], "cells": cells})
            return out
        adj = rows(a, tags_a, lambda k: CONTROLLER_PLAIN[k][0], lambda k: CONTROLLER_PLAIN[k][1])
        sty = rows(b, tags_b, lambda k: k, lambda k: RULE_PLAIN[k])

        months, series = [str(m) for m in df0.index], []
        first = df0
        for k in kinds:
            run = run_closed_loop(base, true_p, scn, nm, Design(kind1=k, kind2=k, rule=req.rule))
            first = run
            series.append({"id": k, "label": CONTROLLER_PLAIN[k][0], "values": [float(v) for v in run["orders_index"]]})
        chart = {"months": months, "target": [float(v) for v in first["target"]], "uncontrolled": [float(x / y) for x, y in zip(first["base_orders"], first["plan_orders"])], "series": series}

        elig = [r for r in adj if r["stable"] and r["cells"]["settle"] != "Never settled"] or [r for r in adj if r["stable"]]
        best = next((r for r in elig if "Closest to the goal" in r["tags"]), None)
        calm = next((r for r in elig if "Calmest" in r["tags"]), None)
        head = []
        if best and calm and best["id"] == calm["id"]:
            head.append(f"On this scenario, \"{best['label']}\" came out best: it got closest to your goal (settling in {best['cells']['settle'].lower()}) and made the calmest changes.")
        elif best and calm:
            head.append(f"On this scenario, \"{best['label']}\" got closest to your goal (settling in {best['cells']['settle'].lower()}), and \"{calm['label']}\" made the calmest changes.")
        never = [r["label"] for r in adj if r["cells"]["settle"] == "Never settled"]
        if never:
            head.append("Never settled on the goal: " + ", ".join(f"\"{n}\"" for n in never) + ". They keep leaving a gap.")
        if elig:
            o = a.loc[[r["id"] for r in elig], "Orders vs uncontrolled %"].astype(float)
            c = a.loc[[r["id"] for r in elig], "Commission revenue vs uncontrolled %"].astype(float)
            head.append(f"Among the adjusters that reach the goal, orders ended {o.min():+.1f}% to {o.max():+.1f}% compared with doing nothing, "
                        f"and marketplace commission income {c.min():+.1f}% to {c.max():+.1f}%.")
        total_a, total_s = len(CONTROLLERS), len(RULES)
        payload = clean({
            "meta": _meta(), "headline": head,
            "columns": [{"key": k, "label": lab, "help": h} for k, lab, h in COMPARE_COLUMNS],
            "adjusters_title": f"Adjusters compared, all tuned the same way ({req.rule})", "adjusters": adj,
            "styles_title": f"Tuning styles compared, for \"{CONTROLLER_PLAIN[req.controller][0]}\"", "styles": sty,
            "chart": chart, "more_adjusters": 0 if req.show_all else max(total_a - len(kinds), 0), "more_styles": 0 if req.show_all else max(total_s - len(rules), 0),
            "caveats": COMPARE_CAVEATS})
        CompareResult.model_validate(payload)
        return payload

    # ---- most robust design
    def robust(self, req: AdviceRequest) -> dict:
        base, true_p, assumed, nm, scn, design, df, _ = self._simulate(req)
        panel = self._panel(req.experts, req.spread)
        top = recommend_design(base, true_p, scn, nm, panel)
        n_pairs, n_stress = len(CONTROLLERS) * len(RULES), len(panel.robustness_set()) * 2 * 2
        rows = []
        for i, ((k, r), x) in enumerate(top.iterrows(), start=1):
            rows.append({"rank": i, "adjuster_id": k, "adjuster": CONTROLLER_PLAIN[k][0], "style_id": r, "style": r,
                         "tracking": f"{float(x['orders ITAE']):.1f}", "worst_case": f"{float(x['Worst-case ITAE']):.1f}",
                         "failures": f"{float(x['Robustness failure share']) * 100:.0f}%", "sellers": f"{int(x['Months margin below 90% of target'])} of {len(base)}"})
        best = rows[0]
        payload = clean({
            "meta": _meta(),
            "headline": [f"Under stress, \"{best['adjuster']}\" with the \"{best['style']}\" tuning style came out best.",
                         f"Its worst case was a tracking score of {best['worst_case']} (lower is better), and {best['failures']} of the stress tests failed."],
            "how": f"All {n_pairs} combinations of adjuster and tuning style were scored on how closely they follow the goal, how much they overshoot, how calmly they move the discount "
                   f"and how long sellers' margin dips. The best {len(rows)} were then stress-tested in {n_stress} different markets: the customer reaction at the lowest, central and "
                   f"highest expert views, with customers responding faster or slower, and with extra delay. A test fails if the design becomes unstable or overshoots by more than 50%.",
            "rows": rows, "caveats": ROBUST_CAVEATS})
        RobustResult.model_validate(payload)
        return payload

"""
What-If Simulation. Every number comes from the existing scenario engines (run_product_scenario,
impact_by_seller, impact_by_month, portfolio_comparison, ScenarioOrchestrator). This module chooses
which numbers to show, names them in plain language and writes the sentences that explain them; it
calculates nothing of its own beyond formatting and the unit conversion of the sliders.
"""
from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

from config.assumptions import ASSUMPTIONS, get_baseline_parameters
from config.evidence import BIJMOLT_2005, EVIDENCE, LITERATURE_ELASTICITIES, TELLIS_1988
from src.api.overview import API_VERSION, clean
from src.api.schemas import (WhatIfPortfolio, WhatIfProduct, WhatIfReport, WhatIfRequest, WhatIfResult, WhatIfSetup)
from src.api.service import NotReady
from src.scenarios.demand_response import break_even_elasticity
from src.scenarios.product_analysis import (impact_by_month, impact_by_seller, portfolio_comparison, product_profile,
                                            run_product_scenario)
from src.scenarios.product_focus import focus_on_product, product_candidates
from src.scenarios.scenario_orchestrator import ScenarioOrchestrator

log = logging.getLogger("biztwin.api")
WHATIF_VERSION = "whatif-1.1"
DEFAULT_PRODUCT = "53b36df67ebb7c41585e8d54d6772e08"

BASIS = {"DATA_OBSERVED": "Based on your sales data", "EXTERNAL_SOURCED": "From published sources, not your data",
         "USER_SET_UNVERIFIED": "Your own guess, not verified"}

# request field -> (label, help, unit, min, max, step, group)
SLIDERS = [
    ("price_change_pct", "Change the price", "Raise or lower the selling price of the products. Delivery charges are not included.", "%", -30, 30, 0.5, "decision"),
    ("discount_pct", "Give a discount", "A discount on the selling price, on top of any price change.", "%", 0, 30, 0.5, "decision"),
    ("freight_change_pct", "Change the delivery charge", "Raise or lower what customers pay for delivery. -100% means free delivery.", "%", -100, 50, 1, "decision"),
    ("commission_pct", "Marketplace commission", "The share of each sale the marketplace keeps. Published rates are 19% to 21%, depending on the seller's plan. It is charged on the product price, not on delivery.", "%", 10, 30, 0.5, "decision"),
    ("seller_cost_pct", "Sellers' costs, as a share of sales", "Used only to estimate seller profit. This is a general retail figure from published statistics, not something measured on your sellers.", "%", 60, 85, 0.1, "assumption"),
    ("elasticity", "How strongly customers react to price", "How much customers cut back when the total they pay goes up (and buy more when it goes down). 0 means they do not react at all. -1.76 and -2.62 are averages from published studies of many brands. They are not measured on your customers.", "", -4, 0, 0.01, "assumption"),
]
PRESETS = [
    ("custom", "Custom: set the levers yourself", {}),
    ("price_up_10", "Raise prices by 10%", {"price": 10.0}),
    ("price_up_10_tellis", "Raise prices by 10%, customers react like the average brand (-1.76)", {"price": 10.0, "elasticity": TELLIS_1988}),
    ("price_up_10_bijmolt", "Raise prices by 10%, customers react strongly (-2.62)", {"price": 10.0, "elasticity": BIJMOLT_2005}),
    ("promo_15", "Run a 15% discount", {"discount": 15.0}),
    ("promo_15_bijmolt", "Run a 15% discount, customers react strongly (-2.62)", {"discount": 15.0, "elasticity": BIJMOLT_2005}),
    ("freight_half", "Cut delivery charges by half", {"freight": -50.0}),
    ("freight_half_tellis", "Cut delivery charges by half, customers react like the average brand (-1.76)", {"freight": -50.0, "elasticity": TELLIS_1988}),
    ("lite_plan", "A seller moves to the Lite plan (21% commission)", {"commission": 21.0}),
    ("combined", "Combined: prices +5%, discount 5%, delivery charge -10%", {"price": 5.0, "discount": 5.0, "freight": -10.0}),
]
PRESET_FIELD = {"price": "price_change_pct", "discount": "discount_pct", "freight": "freight_change_pct", "elasticity": "elasticity",
                "commission": "commission_pct", "cost": "seller_cost_pct"}
GLOSSARY = [
    {"term": "What-if", "meaning": "An estimate of what would have happened over the past period if you had made a different decision. It is not a forecast of the future."},
    {"term": "Baseline", "meaning": "What actually happened, without your changes."},
    {"term": "Order value", "meaning": "What customers pay in total for the items and their delivery."},
    {"term": "Commission", "meaning": "The share of each sale that the marketplace keeps."},
    {"term": "Seller payout", "meaning": "What sellers receive after the commission is taken."},
    {"term": "Seller profit (estimate)", "meaning": "Seller payout minus an estimate of sellers' costs. The costs are a general retail figure, not measured on your sellers."},
    {"term": "Price reaction (elasticity)", "meaning": "How strongly customers buy less when the price rises. -2 means a 10% price rise makes them buy about 20% less. It cannot be measured from this data, so you choose it."},
    {"term": "Internal checks", "meaning": "The model adds up the same totals in different ways. If they all agree, the arithmetic is consistent. This does not prove the assumptions are right."},
    {"term": "Break-even", "meaning": "The customer reaction at which a result ends up exactly where it is today."},
]
COMPARE = [  # key, plain label, engine step name, is_count
    ("order_value", "What customers spend (items and delivery)", "Order value (all orders with items)", False),
    ("customer_payments", "Payments received from customers", "Customer payments, orders with a payment record", False),
    ("commission", "Commission the marketplace keeps", "Platform commission", False),
    ("seller_payout", "What sellers receive", "Seller payout", False),
    ("seller_margin", "Seller profit (estimate)", "Seller margin (proxy)", False),
    ("orders", "Orders", "Orders", True),
    ("customers", "Customers", "Customers", True),
]
SENSITIVITY = {"What customers spend": ("net_merchandise_value", "freight_value"),
               "Commission the marketplace keeps": ("commission",),
               "What sellers receive": ("seller_payout",)}
BREAK_EVEN_METRICS = ["Commission the marketplace keeps", "What sellers receive"]
NODE_NAMES = {"product_management": "Products", "seller_management": "Sellers", "order_sales_management": "Orders and sales",
              "payment_revenue_management": "Payments and commission", "customer_management": "Customers",
              "delivery_customer_experience": "Delivery and reviews"}
FLOW_PAIRS = [("product_management", "order_sales_management"), ("order_sales_management", "payment_revenue_management"),
              ("seller_management", "payment_revenue_management"), ("order_sales_management", "customer_management"),
              ("order_sales_management", "delivery_customer_experience")]


# ------------------------------------------------------------------ formatting
def money(v: float) -> str:
    if abs(v) >= 1e6:
        return f"R$ {v / 1e6:,.2f} million"
    return f"R$ {v:,.0f}"


def _pct(change: float, base: float) -> float | None:
    return None if not base else change / base * 100


def _signed_money(change: float, pct: float | None) -> str:
    if abs(change) < 0.005:
        return "No change"
    core = ("+" if change > 0 else "-") + money(abs(change))
    return f"{core} ({pct:+.1f}%)" if pct is not None else core


def _steps(chain: dict) -> dict:
    return {s["stage"]: s for stage in chain["stages"] for s in stage["steps"]}


def _defaults() -> dict:
    b = get_baseline_parameters()
    return {"price_change_pct": 0.0, "discount_pct": 0.0, "freight_change_pct": 0.0, "elasticity": 0.0,
            "commission_pct": round(b["commission_rate"] * 100, 2), "seller_cost_pct": round(b["seller_cost_rate"] * 100, 2)}


def scenario_parameters(req: WhatIfRequest) -> dict:
    base = get_baseline_parameters()
    cost = req.seller_cost_pct / 100
    # the slider shows the baseline rounded to 2 decimals; an untouched slider must use the exact baseline,
    # otherwise rounding creates a phantom change
    if abs(req.seller_cost_pct - round(base["seller_cost_rate"] * 100, 2)) < 1e-9:
        cost = base["seller_cost_rate"]
    return {**base, "product_price_adjustment": req.price_change_pct / 100, "discount_rate": req.discount_pct / 100,
            "freight_adjustment": req.freight_change_pct / 100, "commission_rate": req.commission_pct / 100, "seller_cost_rate": cost}


def describe_changes(req: WhatIfRequest) -> list[str]:
    d = _defaults()
    out = []
    if req.price_change_pct:
        out.append(f"{'raise' if req.price_change_pct > 0 else 'lower'} prices by {abs(req.price_change_pct):g}%")
    if req.discount_pct:
        out.append(f"give a {req.discount_pct:g}% discount")
    if req.freight_change_pct:
        if req.freight_change_pct <= -100:
            out.append("make delivery free")
        else:
            out.append(f"{'raise' if req.freight_change_pct > 0 else 'cut'} the delivery charge by {abs(req.freight_change_pct):g}%")
    if abs(req.commission_pct - d["commission_pct"]) > 1e-9:
        out.append(f"set the marketplace commission to {req.commission_pct:g}% (today: {d['commission_pct']:g}%)")
    if abs(req.seller_cost_pct - d["seller_cost_pct"]) > 1e-9:
        out.append(f"assume sellers' costs are {req.seller_cost_pct:g}% of sales (today's estimate: {d['seller_cost_pct']:g}%)")
    return out


def _cards(steps: dict) -> list[dict]:
    spec = [("order_value", "What customers spend", "Order value (all orders with items)",
             lambda a, b, c: f"Customers would spend {money(abs(c))} {'more' if c > 0 else 'less'}, going from {money(a)} to {money(b)}.",
             lambda a: f"Customers would spend the same as today ({money(a)})."),
            ("commission", "Commission the marketplace keeps", "Platform commission",
             lambda a, b, c: f"The marketplace would keep {money(abs(c))} {'more' if c > 0 else 'less'} in commission.",
             lambda a: f"The marketplace would keep the same commission as today ({money(a)})."),
            ("seller_payout", "What sellers receive", "Seller payout",
             lambda a, b, c: f"Sellers would receive {money(abs(c))} {'more' if c > 0 else 'less'} in total.",
             lambda a: f"Sellers would receive the same as today ({money(a)})."),
            ("seller_margin", "Seller profit (estimate)", "Seller margin (proxy)",
             lambda a, b, c: f"Sellers' estimated profit would be {money(abs(c))} {'higher' if c > 0 else 'lower'}.",
             lambda a: f"Sellers' estimated profit would stay the same as today ({money(a)}).")]
    cards = []
    for key, label, step, more, same in spec:
        s = steps[step]
        a, b, c = s["baseline"], s["scenario"], s["change"]
        flat = abs(c) < 0.005
        p = _pct(c, a)
        base_text = f"Today: {money(a)}"
        if key == "seller_margin":      # a percentage of a small margin misleads, so show the margin rate instead
            nb, ns = steps["Net merchandise value"]["baseline"], steps["Net merchandise value"]["scenario"]
            if nb and ns:
                base_text += f" ({a / nb * 100:.1f}% of product sales, becoming {b / ns * 100:.1f}%)"
            p = None
        cards.append({"key": key, "label": label, "technical_name": step, "baseline": a, "scenario": b, "change": c, "change_pct": p,
                      "value_text": money(b), "baseline_text": base_text, "change_text": _signed_money(c, p),
                      "direction": "flat" if flat else ("up" if c > 0 else "down"),
                      "sentence": same(a) if flat else more(a, b, c)})
    return cards


def _headline(req: WhatIfRequest, changes: list[str], cards: list[dict], steps: dict, multiplier: float, period: str) -> list[str]:
    if not changes and req.elasticity == 0:
        return ["You have not changed anything yet, so the scenario matches what actually happened. Move a lever above and run it again."]
    out = []
    if changes:
        out.append(f"You tested what would have happened from {period} if you were to {', '.join(changes[:-1]) + (' and ' if len(changes) > 1 else '') + changes[-1]}.")
    else:
        out.append(f"You changed no decision, only the assumption about how customers react to price, so nothing moves in the period from {period}.")
    parts = [c["sentence"].rstrip(".") for c in cards[:3]]
    out.append("Result: " + "; ".join(p[0].lower() + p[1:] if i else p for i, p in enumerate(parts)) + ".")
    orders = steps["Orders"]
    if multiplier == 1.0:
        out.append("This keeps order volumes exactly as they were, so customers are assumed not to change how much they buy.")
    else:
        out.append(f"This assumes customers react to the new total price: orders would go from {orders['baseline']:,.0f} to {orders['scenario']:,.0f} "
                   f"({_pct(orders['change'], orders['baseline']):+.1f}%). That reaction is an assumption, not measured from your data.")
    return out


def _flow(steps: dict) -> tuple[list[dict], list[dict]]:
    def moved(s): return abs(s["change"]) > 1e-9

    def note(label, s):
        p = _pct(s["change"], s["baseline"])
        return f"{label} {p:+.1f}%" if moved(s) and p is not None else f"{label}: no change"

    prod, order = steps["Net merchandise value"], steps["Order value (all orders with items)"]
    pay, comm, payout = steps["Customer payments, orders with a payment record"], steps["Platform commission"], steps["Seller payout"]
    spend = steps["Customer spend (order value)"]
    notes = {"product_management": note("Product sales", prod), "seller_management": note("Seller payout", payout),
             "order_sales_management": note("Order value", order), "payment_revenue_management": note("Payments", pay) + "; " + note("Commission", comm),
             "customer_management": note("Customer spend", spend), "delivery_customer_experience": "Not affected in this model"}
    active = {k for k, on in (("product_management", moved(prod)), ("seller_management", moved(payout)), ("order_sales_management", moved(order)),
                              ("payment_revenue_management", moved(pay) or moved(comm)), ("customer_management", moved(spend))) if on}
    nodes = [{"key": k, "name": NODE_NAMES[k], "note": notes[k], "active": k in active} for k in NODE_NAMES]
    edges = [{"source": a, "target": b, "active": a in active and b in active} for a, b in FLOW_PAIRS]
    return nodes, edges


def _break_even(out: dict, factor: float, elasticity: float) -> dict | None:
    if abs(factor - 1.0) < 1e-12:
        return None
    bs, ss = out["engine"]["baseline"]["summary"], out["engine"]["scenario"]["summary"]
    rows = []
    for label in BREAK_EVEN_METRICS:
        keys = SENSITIVITY[label]
        b, s = sum(bs[k] for k in keys), sum(ss[k] for k in keys)
        if b <= 0 or s <= 0:
            continue
        e = break_even_elasticity(s / b, factor)
        none = e is None or e > 0
        if none:
            text = f"{label} would end up {'above' if s / b > 1 else 'below'} today's level whatever the customer reaction."
        elif factor > 1:
            text = f"{label} stays at or above today's level if customers react less strongly than {e:.2f}; a stronger reaction pushes it below."
        else:
            text = f"{label} rises above today's level only if customers react more strongly than {e:.2f}."
        rows.append({"metric": label, "break_even": None if none else e, "break_even_text": "none" if none else f"{e:.2f}", "sentence": text,
                     "no_reaction_pct": (s / b - 1) * 100,
                     "changes": [{"reference": f"{name} average ({ev:.2f})", "elasticity": ev, "change_text": f"{((s * factor ** ev) / b - 1) * 100:+.1f}%",
                                  "change_pct": ((s * factor ** ev) / b - 1) * 100}
                                 for name, ev in LITERATURE_ELASTICITIES.items()]})
    grid = [float(x) for x in np.round(np.arange(0.0, -4.01, -0.1), 2)]
    series = []
    for label, keys in SENSITIVITY.items():
        b, s = sum(bs[k] for k in keys), sum(ss[k] for k in keys)
        if b > 0:
            series.append({"name": label, "values": [((s * factor ** e) / b - 1) * 100 for e in grid]})
    if not rows and not series:
        return None
    return {"title": "What if customers react differently?",
            "explanation": ("The size of the customer reaction is the biggest unknown in this what-if. The table shows the result at two published average "
                            "reactions, and the break-even is the reaction at which the result lands exactly where it is today."),
            "rows": rows, "sensitivity": {"grid": grid, "series": series, "assumed": elasticity if elasticity != 0 else None} if series else None}


def _trace(chain: dict) -> list[dict]:
    out = []
    for stage in chain["stages"]:
        steps = []
        for s in stage["steps"]:
            none = s["baseline"] is None
            steps.append({"item": s["stage"], "baseline": None if none else s["baseline"], "scenario": None if none else s["scenario"],
                          "change": None if none else s["change"], "formula": s["formula"], "fields": s["fields"]})
        out.append({"stage": stage["stage"], "steps": steps})
    return out


def _period(orders: pd.DataFrame) -> str:
    t = pd.to_datetime(orders["order_purchase_timestamp"])
    return f"{t.min():%b %Y} to {t.max():%b %Y}"


def _price_bounds(sim: dict, product_scope: bool) -> tuple[float, float, str]:
    """For one product the limits follow the prices it has actually sold at; for the whole business they are +/-30%."""
    if not product_scope:
        return -30.0, 30.0, ""
    p = sim["items"]["price"]
    avg, lo_p, hi_p = float(p.mean()), float(p.min()), float(p.max())
    lo = float(np.floor((lo_p / avg - 1) * 100 / 5) * 5)
    hi = float(np.ceil((hi_p / avg - 1) * 100 / 5) * 5)
    lo, hi = max(min(lo, -10.0), -50.0), min(max(hi, 10.0), 50.0)
    return lo, hi, (f"This product has sold at prices from R$ {lo_p:,.2f} to R$ {hi_p:,.2f} (average R$ {avg:,.2f}), "
                    "so the range is kept close to what has been observed.")


def _cat(cat) -> str:
    """Category name as stored; a product without a category is shown as 'uncategorised'."""
    return cat if isinstance(cat, str) and cat else "uncategorised"


def _title(cat) -> str:
    return _cat(cat).replace("_", " ").title()


def _meta() -> dict:
    return {"api_version": API_VERSION, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "formula_versions": {"whatif": WHATIF_VERSION}}


class WhatIfService:
    """Loads the data once in the background, then answers what-if requests from it."""

    def __init__(self, loader: Callable[[], dict], report_dir: Path) -> None:
        self._loader, self._report_dir = loader, Path(report_dir)
        self._lock, self._report_lock = threading.Lock(), threading.Lock()
        self._state, self._detail, self._data, self._cands = "preparing", None, None, None
        self._thread: threading.Thread | None = None
        self._done = threading.Event()
        self._report_files: dict[str, Path] = {}
        self._focus_cache: dict[str, tuple[dict, dict]] = {}

    def start(self) -> None:
        with self._lock:
            if self._thread is not None:
                return
            self._thread = threading.Thread(target=self._run, name="whatif-loader", daemon=True)
            self._thread.start()

    def wait(self, timeout: float | None = None) -> bool:
        return self._done.wait(timeout)

    def _run(self) -> None:
        try:
            data = self._loader()
            cands = product_candidates(data["items"], data["orders"], data["products"], data["translation"])
            with self._lock:
                self._data, self._cands, self._state = data, cands, "ready"
        except Exception as exc:                                  # reported to the user, never a traceback
            log.exception("what-if preparation failed")
            with self._lock:
                self._state, self._detail = "failed", f"{type(exc).__name__}: {exc}"
        finally:
            self._done.set()

    def _ready(self) -> tuple[dict, pd.DataFrame]:
        with self._lock:
            if self._state != "ready":
                raise NotReady(self._state, self._detail)
            return self._data, self._cands

    def status(self) -> dict:
        with self._lock:
            return {"state": self._state, "detail": self._detail}

    def business_data(self) -> dict:
        """The whole-business dataset the what-if runs on (raises NotReady until it is loaded)."""
        return self._ready()[0]

    def _focus(self, req_focus: str, product_id: str | None) -> tuple[dict, dict | None]:
        data, cands = self._ready()
        if req_focus == "business":
            return data, None
        if not product_id or product_id not in cands.index:
            raise KeyError("Unknown product. Choose one from the list.")
        if product_id not in self._focus_cache:
            self._focus_cache[product_id] = focus_on_product(data, product_id)
        return self._focus_cache[product_id]

    # ---- payloads
    def setup(self) -> dict:
        _, cands = self._ready()
        d = _defaults()
        sliders = [{"key": k, "label": lab, "help": h, "unit": u, "min": float(lo), "max": float(hi), "step": float(st), "default": d[k], "group": g}
                   for k, lab, h, u, lo, hi, st, g in SLIDERS]
        presets = []
        for pid, label, vals in PRESETS:
            full = dict(d)
            full.update({PRESET_FIELD[k]: float(v) for k, v in vals.items()})
            presets.append({"id": pid, "label": label, "values": full})
        products = [{"id": pid, "label": f"{_title(r.category)}, product {pid[:8]}: {r.pure_orders} orders, {r.sellers} seller{'s' if r.sellers != 1 else ''}",
                     "category": _cat(r.category), "orders": int(r.pure_orders), "sellers": int(r.sellers)} for pid, r in cands.iterrows()]
        assumptions = [{"label": a.label, "value_text": f"{a.baseline * 100:.1f}%", "basis": BASIS[a.status], "source": a.source} for a in ASSUMPTIONS.values()]
        evidence = [{"used_for": e["Used for"], "source": e["Source"], "finding": e["Finding"], "limit": e["Limit"]} for e in EVIDENCE]
        refs = [{"name": "Tellis 1988", "value": TELLIS_1988, "plain": "Average of 367 estimates for about 220 brands or markets"},
                {"name": "Bijmolt et al. 2005", "value": BIJMOLT_2005, "plain": "Average of 1,851 estimates from 81 studies"}]
        payload = {"meta": _meta(), "sliders": sliders, "presets": presets, "products": products,
                   "default_product_id": DEFAULT_PRODUCT if DEFAULT_PRODUCT in cands.index else (str(cands.index[0]) if len(cands) else None),
                   "assumptions": assumptions, "evidence": evidence, "references": refs, "glossary": GLOSSARY}
        payload = clean(payload)
        WhatIfSetup.model_validate(payload)
        return payload

    def product(self, product_id: str) -> dict:
        sim, info = self._focus("product", product_id)
        p = product_profile(sim)
        lo, hi, hint = _price_bounds(sim, True)
        h = p["history"]
        payload = {
            "scope": {"focus": "product", "label": f"Product {product_id[:8]}", "orders_in_scope": int(info["orders_in_scope"]),
                      "orders_total": int(info["orders_total"]),
                      "scope_text": f"{info['orders_in_scope']:,} of this product's {info['orders_total']:,} orders are used ({info['scope_share']:.0%}); "
                                    "the rest also contain other products and are left out so the result is about this product alone."},
            "profile": {"orders": int(p["orders"]), "sellers": int(p["sellers"]), "first_month": str(p["first_month"]), "last_month": str(p["last_month"]),
                        "avg_price": float(p["avg_price"]), "price_min": float(p["price_min"]), "price_max": float(p["price_max"]),
                        "order_value_text": money(p["order_value"]), "avg_price_text": f"R$ {p['avg_price']:,.2f}",
                        "price_range_text": f"R$ {p['price_min']:,.2f} to R$ {p['price_max']:,.2f}",
                        "freight_share_text": f"{p['freight_share'] * 100:.1f}% of order value",
                        "history": [{"month": str(r["month"]), "orders": int(r["orders"]), "avg_price": r["avg_price"]} for r in h.to_dict("records")]},
            "price_min_pct": lo, "price_max_pct": hi, "price_hint": hint}
        payload = clean(payload)
        WhatIfProduct.model_validate(payload)
        return payload

    def run(self, req: WhatIfRequest) -> dict:
        sim, info = self._focus(req.focus, req.product_id)
        params = scenario_parameters(req)
        result, factor, multiplier, chain = run_product_scenario(sim, params, req.elasticity)
        out = {"engine": result, "chain": chain}
        steps = _steps(chain)
        period = _period(sim["orders"])
        changes = describe_changes(req)
        cards = _cards(steps)
        seller = impact_by_seller(result, multiplier).head(8)
        month = impact_by_month(result, multiplier)
        failed = [n for n, ok in chain["checks"] if not ok]
        total = len(chain["checks"])
        nodes, edges = _flow(steps)
        n_orders = len(sim["orders"])
        scope = ({"focus": "product", "label": f"Product {req.product_id[:8]}", "orders_in_scope": int(info["orders_in_scope"]),
                  "orders_total": int(info["orders_total"]), "scope_text": f"{info['orders_in_scope']:,} orders for this one product"}
                 if info else {"focus": "business", "label": "Whole business", "orders_in_scope": n_orders, "orders_total": n_orders,
                               "scope_text": f"All {n_orders:,} orders"})
        if multiplier == 1.0:
            basis = {"kind": "historical", "label": "Today's order volumes",
                     "explanation": "Customers are assumed to buy exactly what they bought in the past, only at the new prices and charges. "
                                    "Use the price-reaction lever to see what happens if they buy less or more.",
                     "elasticity": req.elasticity, "volume_multiplier": multiplier}
        else:
            basis = {"kind": "assumption", "label": "Assumption-based simulation",
                     "explanation": f"You assumed customers react to the new total price with a strength of {req.elasticity:.2f}, so order volumes change by "
                                    f"{(multiplier - 1) * 100:+.1f}%. That reaction is an assumption, not measured from your data.",
                     "elasticity": req.elasticity, "volume_multiplier": multiplier}
        caveats = ["This is a what-if estimate for a past period, not a forecast.",
                   "Delivery times and customer reviews are not changed by this model.",
                   "Seller profit is an estimate: sellers' real costs are not in the data."]
        if multiplier != 1.0:
            caveats.append("One assumed reaction is used for price, discount and delivery charge together, so the response to a short-term promotion is "
                           "probably understated.")
        payload = {
            "meta": _meta(), "name": req.name.strip(), "scope": scope, "period": period, "changes": changes,
            "headline": _headline(req, changes, cards, steps, multiplier, period), "basis": basis,
            "reconciliation": {"passed": total - len(failed), "total": total, "failed": failed,
                               "text": (f"All {total} internal checks agree." if not failed else f"{len(failed)} of {total} internal checks failed. Do not rely on these numbers.")},
            "cards": cards,
            "compare": [{"key": k, "label": lab, "is_count": cnt, "baseline": steps[step]["baseline"], "scenario": steps[step]["scenario"],
                         "change_pct": None if k == "seller_margin" else _pct(steps[step]["change"], steps[step]["baseline"])}
                        for k, lab, step, cnt in COMPARE],
            "flow_nodes": nodes, "flow_edges": edges,
            "sellers": [{"label": r["label"], "base_payout": r["base_payout"], "scen_payout": r["scen_payout"]} for r in seller.to_dict("records")],
            "months": [{"month": str(r["month"]), "baseline": r["baseline"], "scenario": r["scenario"]} for r in month.to_dict("records")],
            "break_even": _break_even(out, factor, req.elasticity), "trace": _trace(chain), "caveats": caveats}
        payload = clean(payload)
        WhatIfResult.model_validate(payload)
        return payload

    def portfolio(self, req: WhatIfRequest) -> dict:
        data, cands = self._ready()
        res = portfolio_comparison(data, cands, scenario_parameters(req), req.elasticity)
        rows = [{"product_id": r["product_id"], "label": f"{_title(r['category'])}, product {r['product_id'][:8]}", "category": _cat(r["category"]),
                 "orders": int(r["orders"]), "sellers": int(r["sellers"]), "base_order_value": r["base_order_value"], "scen_order_value": r["scen_order_value"],
                 "change": r["order_value_change"], "change_pct": r["order_value_pct"], "commission_change": r["commission_change"],
                 "commission_break_even_text": "none" if pd.isna(r["commission_break_even"]) or r["commission_break_even"] > 0 else f"{r['commission_break_even']:.2f}"}
                for r in res.to_dict("records")]
        payload = clean({"meta": _meta(), "title": "The same change across your products",
                         "explanation": "Each row applies the same change to one product on its own, so you can see where it matters most. "
                                        "Products sold in few single-product orders are left out.", "rows": rows})
        WhatIfPortfolio.model_validate(payload)
        return payload

    def report(self, req: WhatIfRequest) -> dict:
        sim, _ = self._focus(req.focus, req.product_id)
        with self._report_lock:
            self._report_dir.mkdir(parents=True, exist_ok=True)
            res = ScenarioOrchestrator(products=sim["products"], order_items=sim["items"], orders=sim["orders"], customers=sim["customers"],
                                       category_translation=sim["translation"], baseline_parameters=get_baseline_parameters(),
                                       scenario_parameters=scenario_parameters(req), output_dir=self._report_dir).run()
            if res.get("status") == "FAILED":
                raise RuntimeError(f"Report generation failed: {res}")
            files = []
            for kind, label in (("excel", "Excel workbook"), ("pdf", "PDF report")):
                path = Path(res["report_paths"][kind])
                self._report_files[path.name] = path
                files.append({"kind": kind, "label": label, "name": path.name, "url": f"/api/whatif/report/{path.name}"})
        payload = {"meta": _meta(), "files": files,
                   "note": "The report shows your changes at today's order volumes. It does not include the customer-reaction assumption."}
        WhatIfReport.model_validate(payload)
        return payload

    def report_path(self, name: str) -> Path:
        with self._report_lock:
            path = self._report_files.get(name)
        if path is None or not path.exists():
            raise KeyError("That report is not available. Generate it again.")
        return path

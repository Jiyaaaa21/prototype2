"""
Optimization page: which pricing idea is worth testing first. Every number comes from the What-If engines (the scenario run, its
customer-outlay factor, the demand-response volume rule and the break-even). This module runs each idea once, judges it at the
two published average customer reactions, and writes the sentences. It does not choose a winner.
"""
from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone

import pandas as pd

from config.evidence import LITERATURE_ELASTICITIES
from src.api.dynamic import BadInput
from src.api.overview import API_VERSION, clean
from src.api.schemas import PricingIdea, PricingRequest, PricingSetup, WhatIfRequest
from src.api.service import NotReady
from src.api.whatif import PRESET_FIELD, PRESETS, SLIDERS, _break_even, _period, describe_changes, scenario_parameters
from src.scenarios.demand_response import volume_multiplier
from src.scenarios.product_analysis import run_product_scenario

log = logging.getLogger("biztwin.pricing")

PRICING_VERSION = "pricing-1.0"
EVIDENCE = "Assumption-based simulation"
IDEA_IDS = ["price_up_10", "promo_15", "freight_half", "combined"]
METRIC = "Commission the marketplace keeps"
BOUNDS_KEYS = ("price_change_pct", "discount_pct", "freight_change_pct")


def _signed(ratio_change: float) -> str:
    return f"{ratio_change * 100:+.1f}%"


def evaluate_idea(data: dict, idea_id: str, label: str, price: float, discount: float, freight: float) -> dict:
    """Run one idea at today's volumes, then judge it at each published average reaction."""
    req = WhatIfRequest(price_change_pct=price, discount_pct=discount, freight_change_pct=freight)
    result, factor, _m, chain = run_product_scenario(data, scenario_parameters(req), 0.0)
    bs, ss = result["baseline"]["summary"], result["scenario"]["summary"]
    ratio_c, ratio_s = ss["commission"] / bs["commission"], ss["seller_payout"] / bs["seller_payout"]
    be = _break_even({"engine": result, "chain": chain}, factor, 0.0)
    row = next((r for r in (be["rows"] if be else []) if r["metric"] == METRIC), None)
    refs, commission, orders, sellers = [], [], [], []
    for name, e in LITERATURE_ELASTICITIES.items():
        m = volume_multiplier(factor, e)
        commission.append(ratio_c * m - 1)
        orders.append(m - 1)
        sellers.append(ratio_s * m - 1)
        refs.append({"reference": f"{name} average ({e:.2f})", "commission": _signed(commission[-1]), "orders": _signed(orders[-1]),
                     "sellers": _signed(sellers[-1])})
    ref_text = " and ".join(f"{e:.2f}" for e in LITERATURE_ELASTICITIES.values())
    if all(c >= 0 for c in commission):
        verdict, text = "pays_off", f"The marketplace keeps at least as much commission as today at both published average reactions ({ref_text})."
    elif all(c < 0 for c in commission):
        verdict, text = "loses", f"The marketplace keeps less commission than today at both published average reactions ({ref_text})."
    else:
        verdict, text = "depends", "The result depends on how strongly customers react, and your data cannot say which reaction is true."
    notes = []
    if all(v < 0 for v in sellers):
        notes.append("Sellers would receive less than today at both published average reactions.")
    if all(v < 0 for v in orders):
        notes.append("There would be fewer orders than today at both published average reactions.")
    return {"id": idea_id, "label": label, "changes": ", ".join(describe_changes(req)), "verdict": verdict, "verdict_text": text,
            "break_even_text": row["break_even_text"] if row else "none",
            "break_even_sentence": row["sentence"] if row else "Customer reaction does not change this result, because customers pay the same in total.",
            "references": refs, "notes": notes}


def _bounds() -> dict:
    by = {s[0]: s for s in SLIDERS}
    return {k: {"label": by[k][1], "min": float(by[k][4]), "max": float(by[k][5]), "step": float(by[k][6])} for k in BOUNDS_KEYS}


def preset_values(pid: str) -> tuple[str, float, float, float]:
    for i, label, vals in PRESETS:
        if i == pid:
            g = {PRESET_FIELD[k]: float(v) for k, v in vals.items()}
            return label, g.get("price_change_pct", 0.0), g.get("discount_pct", 0.0), g.get("freight_change_pct", 0.0)
    raise KeyError(pid)


def compute_ideas(data: dict) -> list[dict]:
    return [evaluate_idea(data, pid, *preset_values(pid)) for pid in IDEA_IDS]


def build_setup(data: dict, ideas: list[dict]) -> dict:
    t = pd.to_datetime(data["orders"]["order_purchase_timestamp"])
    counts = {k: sum(1 for i in ideas if i["verdict"] == k) for k in ("pays_off", "loses", "depends")}
    refs = " and ".join(f"{e:.2f}" for e in LITERATURE_ELASTICITIES.values())
    payload = {
        "meta": {"api_version": API_VERSION, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "window": {"start": f"{t.min():%Y-%m-%d}", "end": f"{t.max():%Y-%m-%d}"},
                 "formula_versions": {"pricing": PRICING_VERSION}, "dataset_fingerprint": "live"},
        "evidence": EVIDENCE,
        "headline": [f"{len(ideas)} pricing ideas were tested on all {len(data['orders']):,} orders from {_period(data['orders'])}. "
                     "The result that decides each idea is the commission the marketplace keeps.",
                     f"Your data cannot tell how strongly customers react to price. So each idea is judged at the two published average reactions ({refs}), "
                     "and the break-even shows how strong the reaction would have to be for the idea to pay off.",
                     f"{counts['pays_off']} pay off at both reactions, {counts['loses']} lose at both, and {counts['depends']} depend on the reaction."],
        "ideas": ideas, "bounds": _bounds(),
        "caveats": ["One customer reaction is applied to price, discount and delivery charge together, so the response to a short promotion is probably understated.",
                    "The published averages come from studies of many brands, not from your customers.",
                    "This is an estimate for a past period, not a forecast. Delivery times and reviews are not changed by these ideas.",
                    "The page does not pick a winner: it shows which ideas are worth a closer look in the What-If page."]}
    return clean(payload)


def check(data: dict, req: PricingRequest) -> dict:
    if not (req.price_change_pct or req.discount_pct or req.freight_change_pct):
        raise BadInput("Change at least one of price, discount or delivery charge.")
    try:
        return PricingIdea.model_validate(evaluate_idea(data, "custom", "Your own change", req.price_change_pct, req.discount_pct,
                                                        req.freight_change_pct)).model_dump()
    except ValueError as exc:
        raise BadInput(str(exc))


class IdeasService:
    """Evaluates the vetted ideas once, in the background, once the What-If data is loaded."""

    def __init__(self, whatif_service) -> None:
        self._wi = whatif_service
        self._lock = threading.Lock()
        self._state, self._detail, self._data, self._payload, self._thread = "preparing", None, None, None, None
        self._done = threading.Event()

    def start(self) -> None:
        with self._lock:
            if self._thread is not None:
                return
            self._thread = threading.Thread(target=self._run, name="pricing-loader", daemon=True)
            self._thread.start()

    def wait(self, timeout: float | None = None) -> bool:
        return self._done.wait(timeout)

    def _run(self) -> None:
        try:
            self._wi.wait()
            data = self._wi.business_data()
            payload = build_setup(data, compute_ideas(data))
            PricingSetup.model_validate(payload)
            with self._lock:
                self._data, self._payload, self._state = data, payload, "ready"
        except Exception as exc:
            log.exception("pricing ideas preparation failed")
            with self._lock:
                self._state, self._detail = "failed", f"{type(exc).__name__}: {exc}"
        finally:
            self._done.set()

    def _ready(self):
        with self._lock:
            if self._state != "ready":
                raise NotReady(self._state, self._detail)
            return self._data, self._payload

    def setup(self) -> dict:
        return self._ready()[1]

    def run(self, req: PricingRequest) -> dict:
        return check(self._ready()[0], req)

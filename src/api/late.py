"""
Late-delivery risk for the Predictive Insights page. The model, its tests and the rankings come from src/predict/late.py;
this module only turns them into plain sentences, rows and a per-order answer. Sentences are built from the engine's numbers.
"""
from __future__ import annotations

import logging
import math
import threading
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from src.api.dynamic import BadInput
from src.api.overview import API_VERSION, clean
from src.api.schemas import Late, LateCheckResult
from src.api.service import NotReady
from src.assessment.lateness import MIN_SELLER_ORDERS
from src.data_governance import schema as sc
from src.predict import late as L

log = logging.getLogger("biztwin.late")

EVIDENCE_MODEL = "Model-based estimate"
EVIDENCE_OBSERVED = "Empirically validated"
MIN_ROUTE_ORDERS = 100
MIN_CATEGORY_ORDERS = 100
LITTLE = 0.05          # a group of facts that moves the log-odds by less than this is said to have little effect
PERIOD_NAMES = {"train": "Used to build the model", "calibrate": "Used to set the risk groups", "test": "Used to test it (never seen before)"}


def month_name(period: str) -> str:
    return pd.Period(period, "M").strftime("%b %Y")


def span(a: str, b: str) -> str:
    return month_name(a) if a == b else f"{month_name(a)} to {month_name(b)}"


def _pct(v: float) -> str: return f"{v * 100:.1f}%"
def _title(s: str) -> str: return s.replace("_", " ")


# ----------------------------------------------------------------------------------------------------------- rankings
def compute_rankings(table: pd.DataFrame, items: pd.DataFrame, sellers: pd.DataFrame) -> dict:
    """Observed late rates (what actually happened) for routes, sellers and categories, in the engine's order."""
    routes = L.rank_groups(table, table["seller_state"] + " → " + table["customer_state"], MIN_ROUTE_ORDERS)
    pairs = (items[["order_id", "seller_id"]].drop_duplicates().merge(table[["order_id", "month", "late"]], on="order_id"))
    s = L.rank_groups(pairs, pairs["seller_id"], MIN_SELLER_ORDERS)
    state = sellers.set_index("seller_id")["seller_state"].to_dict()
    for r in s:
        r["state"] = state.get(r["key"])
    cats = L.rank_groups(table, table["category"], MIN_CATEGORY_ORDERS)
    return {"routes": routes, "sellers": s, "categories": cats, "last_month": str(table["month"].max()),
            "recent_months": 3}


def _rank_rows(rows: list[dict], label) -> list[dict]:
    out = []
    for r in rows:
        recent = (f"{_pct(r['recent_rate'])} of {r['recent_orders']:,} orders" if r["recent_rate"] is not None and r["recent_orders"] >= 10
                  else "too few orders")
        out.append({"label": label(r), "detail": r.get("state") if "state" in r else None, "orders": r["orders"], "late": r["late"],
                    "rate": float(r["rate"]), "rate_text": _pct(r["rate"]), "range_text": f"between {_pct(r['low'])} and {_pct(r['high'])}", "recent_text": recent,
                    "low": float(r["low"]), "high": float(r["high"])})
    return out


def _rankings(rk: dict) -> list[dict]:
    first = month_name(str(pd.Period(rk["last_month"], "M") - rk["recent_months"] + 1))
    common = (f"These are rates that actually happened, not predictions. Ordered by the lower end of the range, so a group with few orders "
              f"cannot rank high by chance. The last column covers the latest three months, {first} to {month_name(rk['last_month'])}.")
    return [
        {"id": "routes", "title": "Routes with the most late deliveries",
         "caption": f"Seller state to customer state, at least {MIN_ROUTE_ORDERS} delivered orders. {common}",
         "rows": _rank_rows(rk["routes"], lambda r: r["key"])},
        {"id": "sellers", "title": "Sellers with the most late deliveries",
         "caption": f"At least {MIN_SELLER_ORDERS} delivered orders. An order with several sellers counts for each. {common}",
         "rows": _rank_rows(rk["sellers"], lambda r: f"{r['key'][:8]}…")},
        {"id": "categories", "title": "Product categories with the most late deliveries",
         "caption": f"By the first item in the order, at least {MIN_CATEGORY_ORDERS} delivered orders. {common}",
         "rows": _rank_rows(rk["categories"], lambda r: _title(r["key"]))},
    ]


# ------------------------------------------------------------------------------------------------------------ payload
def _periods(res: L.LateResult) -> list[dict]:
    return [{"name": PERIOD_NAMES[k], "span": span(v[0], v[1]), "orders": v[2], "late_rate": _pct(v[3]) if v[3] is not None else "n/a"}
            for k, v in res.periods.items()]


def _definition() -> str:
    return (f"Late means delivered more than {L.LATE_DAYS:g} days after the date promised to the customer. "
            "Only delivered orders are counted, so orders that were canceled or are still on the way are left out.")


def _points(lo: float, hi: float) -> str:
    return f"between {lo * 100:.0f} and {hi * 100:.0f} points better"


def build_late_payload(res: L.LateResult, rankings: dict, window: tuple[str, str]) -> dict:
    meta = {"api_version": API_VERSION, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "window": {"start": window[0], "end": window[1]},
            "formula_versions": {"late": L.LATE_VERSION}, "dataset_fingerprint": "live"}
    base = {"meta": meta, "status": res.status, "evidence_model": EVIDENCE_MODEL, "evidence_observed": EVIDENCE_OBSERVED,
            "definition": _definition(), "periods": _periods(res) if res.periods else [], "rankings": _rankings(rankings),
            "scores": None, "bands": [], "probability_note": None, "calculator": None, "how": "", "caveats": []}
    if res.status != "validated":
        base["headline"] = [f"No late-delivery risk is shown. {res.reason}",
                            "The rankings below are what actually happened and need no model."]
        return clean(base)

    p = res.periods
    tr, ca, te = p["train"], p["calibrate"], p["test"]
    hi, lo = res.bands[-1], res.bands[0]
    late_te = round(te[3] * te[2])
    ratio = hi.rate / lo.rate if lo.rate > 0 else None
    base["headline"] = [
        (f"Highest-risk orders were about {ratio:.0f}× as likely to arrive late: {_pct(hi.rate)} against {_pct(lo.rate)} for the lowest-risk group."
         if ratio is not None and ratio >= 1.5 else
         f"Highest-risk orders arrived late {_pct(hi.rate)} of the time, against {_pct(lo.rate)} for the lowest-risk group."),
        f"Pick one late and one on-time order at random: the model rated the late one riskier {res.auc_model * 100:.0f}% of the time. "
        f"A simple route table did so {res.auc_baseline * 100:.0f}% of the time (50% is no better than guessing)."]
    base["how"] = (f"The model was built on {tr[2]:,} orders placed from {span(tr[0], tr[1])}. The next two months ({span(ca[0], ca[1])}) set where the "
                   f"risk groups start and stop, so they reflect recent conditions. Everything shown was then measured on orders from {span(te[0], te[1])}: "
                   f"{te[2]:,} orders, {late_te:,} of them late, none seen before. It uses only what is known when an order is placed: the seller's "
                   "state, the customer's state, the product category and the days promised for delivery.")
    base["scores"] = {"model": f"{res.auc_model * 100:.0f}%", "baseline": f"{res.auc_baseline * 100:.0f}%",
                      "gain": _points(*res.auc_gain)}
    base["bands"] = [{"label": b.label, "orders": b.orders, "late": b.late, "rate": b.rate, "rate_text": _pct(b.rate),
                      "range_text": f"between {_pct(b.low)} and {_pct(b.high)}"} for b in res.bands]
    if res.probabilities_reliable:
        base["probability_note"] = (f"Its chances held up. After adjusting to the {span(ca[0], ca[1])} months, the average chance it gave on the test "
                                    f"months was {_pct(res.mean_predicted)} against {_pct(res.test_rate)} that actually happened, and it beat quoting "
                                    "the recent late rate for every order. So the calculator also shows an estimated chance.")
    else:
        base["probability_note"] = (f"It does not give an exact chance of lateness. The share of late orders moved from {_pct(tr[3])} "
                                    f"({span(tr[0], tr[1])}) to {_pct(ca[3])} ({span(ca[0], ca[1])}) to {_pct(te[3])} ({span(te[0], te[1])}), so a "
                                    "quoted percentage would have been wrong. Instead each order is placed in a risk group, and you see what "
                                    "happened to orders in that group in the test months.")
    base["caveats"] = [
        "Only four facts known at purchase are used. It cannot see weather, carrier problems, stock or a seller's workload, and it shows which "
        "orders are riskier, not why they are late.",
        f"Late deliveries are rare in the test months ({late_te:,} of {te[2]:,} orders), so each group's rate has a margin: see the ranges.",
        f"The share of late orders changed a lot between periods ({_pct(tr[3])} to {_pct(te[3])}). If conditions change again, the risk groups "
        "may be less reliable.",
        f"The data ends in {month_name(window[1])}, so how well this holds afterwards cannot be checked.",
    ]
    model = res.model
    base["calculator"] = {
        "seller_states": [{"value": s, "label": s} for s in model.sellers],
        "customer_states": [{"value": s, "label": s} for s in model.customers],
        "categories": [{"value": c, "label": _title(c)} for c in model.all_categories],
        "min_days": math.ceil(model.min_days), "max_days": math.floor(model.max_days), "default_days": round(model.mean_days),
        "typical_text": f"{_pct(te[3])} of all orders from {span(te[0], te[1])} were late",
        "shows_probability": res.probabilities_reliable}
    return clean(base)


# ---------------------------------------------------------------------------------------------------------- one order
def check_order(res: L.LateResult, req) -> dict:
    """Place one order in a risk group, say what moved it, and show what happened to similar orders in the test months."""
    if res.status != "validated" or res.model is None:
        raise BadInput("There is no validated late-delivery model to check an order with.")
    m = res.model
    if req.seller_state not in m.sellers:
        raise BadInput(f"Unknown seller state '{req.seller_state}'.")
    if req.customer_state not in m.customers:
        raise BadInput(f"Unknown customer state '{req.customer_state}'.")
    if req.category not in m.all_categories:
        raise BadInput(f"Unknown product category '{req.category}'.")
    lo, hi = math.ceil(m.min_days), math.floor(m.max_days)
    if not (math.isfinite(req.promised_days) and lo <= req.promised_days <= hi):
        raise BadInput(f"Promised delivery time must be between {lo} and {hi} days, the range the model was built on.")

    row = pd.DataFrame({"promised_days": [req.promised_days], "seller_state": [req.seller_state],
                        "customer_state": [req.customer_state], "category": [req.category]})
    score = float(m.score(row)[0])
    idx = int(L.band_of(np.array([score]), res.cuts)[0])
    band = res.bands[idx]
    te = res.periods["test"]
    contrib = m.contributions(row)
    label = {"Route": f"Route ({req.seller_state} to {req.customer_state})",
             "Product category": f"Product category ({_title(req.category)})",
             "Promised delivery time": f"Promised delivery time ({req.promised_days:g} days)"}
    reasons = []
    for g, c in sorted(contrib.items(), key=lambda kv: -abs(kv[1])):
        mult = math.exp(c)
        if abs(c) < LITTLE:
            effect, text = "little", "has little effect compared with an average order"
        elif c > 0:
            effect = "raises"
            text = (f"raises the odds of a late delivery to about {mult:.1f} times those of an average order" if mult >= 2
                    else f"raises the odds of a late delivery by about {(mult - 1) * 100:.0f}% compared with an average order")
        else:
            effect, text = "lowers", f"lowers the odds of a late delivery by about {(1 - mult) * 100:.0f}% compared with an average order"
        reasons.append({"group": label[g], "effect": effect, "text": f"{label[g]} {text}."})
    notes = []
    if req.category not in m.categories:
        notes.append("This category has too few orders of its own, so the model treats it like all the other smaller categories.")
    probability = None
    if res.probabilities_reliable:
        probability = f"Estimated chance of arriving late: about {_pct(1 / (1 + math.exp(-(score + res.shift))))}."
    return clean({
        "band": band.label, "band_index": idx,
        "headline": f"This order is in the {band.label.lower()}-risk group.",
        "observed": (f"Among {band.orders:,} orders in that group from {span(te[0], te[1])}, {_pct(band.rate)} were late (likely between "
                     f"{_pct(band.low)} and {_pct(band.high)}). Across all orders in that period, {_pct(te[3])} were late."),
        "probability": probability, "reasons": reasons, "notes": notes,
        "evidence_model": EVIDENCE_MODEL, "evidence_observed": EVIDENCE_OBSERVED})


# ------------------------------------------------------------------------------------------------------------ service
class LateService:
    """Fits and tests the model once in the background, then answers page and per-order requests from it."""

    def __init__(self, loader) -> None:
        self._loader = loader                  # () -> (table, items, sellers)
        self._lock = threading.Lock()
        self._state, self._detail, self._res, self._payload, self._thread = "preparing", None, None, None, None
        self._done = threading.Event()

    def start(self) -> None:
        with self._lock:
            if self._thread is not None:
                return
            self._thread = threading.Thread(target=self._run, name="late-loader", daemon=True)
            self._thread.start()

    def wait(self, timeout: float | None = None) -> bool:
        return self._done.wait(timeout)

    def _run(self) -> None:
        try:
            table, items, sellers = self._loader()
            res = L.evaluate(table)
            payload = build_late_payload(res, compute_rankings(table, items, sellers), (sc.RELIABLE_WINDOW_START, sc.RELIABLE_WINDOW_END))
            Late.model_validate(payload)
            with self._lock:
                self._res, self._payload, self._state = res, payload, "ready"
        except Exception as exc:
            log.exception("late-delivery preparation failed")
            with self._lock:
                self._state, self._detail = "failed", f"{type(exc).__name__}: {exc}"
        finally:
            self._done.set()

    def _ready(self):
        with self._lock:
            if self._state != "ready":
                raise NotReady(self._state, self._detail)
            return self._res, self._payload

    def status(self) -> dict:
        with self._lock:
            return {"state": self._state, "detail": self._detail}

    def late(self) -> dict:
        return self._ready()[1]

    def check(self, req) -> dict:
        payload = LateCheckResult.model_validate(check_order(self._ready()[0], req))
        return payload.model_dump()


def default_loader():
    from src.data_pipeline import load_shared
    d = load_shared()
    table = L.build_table(d["orders"], d["items"], d["products"], d["sellers"], d["customers"], d["translation"],
                          (sc.RELIABLE_WINDOW_START, sc.RELIABLE_WINDOW_END))
    return table, d["items"], d["sellers"]

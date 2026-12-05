"""
Optimization page: where to act on late deliveries. The ranking and the scenario come from src/optimize/late_actions.py;
this module only turns them into plain sentences and rows. The owner's assumption (what a fix achieves) is always shown.
"""
from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone

import pandas as pd

from src.api.dynamic import BadInput
from src.api.late import EVIDENCE_OBSERVED, month_name
from src.api.overview import API_VERSION, clean
from src.api.plain import guide
from src.api.schemas import ActionsResult, ActionsSetup
from src.api.service import NotReady
from src.data_governance import schema as sc
from src.optimize import late_actions as O

log = logging.getLogger("biztwin.actions")

EVIDENCE_ASSUMPTION = "Assumption-based simulation"
EFFECTS = [0.1, 0.25, 0.5, 0.75, 1.0]
NAME = {"routes": "routes", "sellers": "sellers"}


def _pct(v: float) -> str: return f"{v * 100:.1f}%"


def _period(frame: pd.DataFrame) -> tuple[str, str]:
    last = frame["month"].max()
    return str(last - O.RECENT_MONTHS + 1), str(last)


def span_text(a: str, b: str) -> str:
    return f"{month_name(a)} to {month_name(b)}"


def compute(table: pd.DataFrame, items: pd.DataFrame, sellers: pd.DataFrame) -> dict:
    """Both rankings for the latest months, plus the facts the sentences quote."""
    rec = O.recent(table)
    typical = float(rec["late"].mean())
    routes = O.rank_excess(rec, table, rec["seller_state"] + " → " + rec["customer_state"],
                           table["seller_state"] + " → " + table["customer_state"], typical)
    pairs = items[["order_id", "seller_id"]].drop_duplicates().merge(table[["order_id", "month", "late"]], on="order_id")
    rp = O.recent(pairs)
    sell = O.rank_excess(rp, pairs, rp["seller_id"], pairs["seller_id"], typical)
    state = sellers.set_index("seller_id")["seller_state"].to_dict()
    for r in sell["rows"]:
        r["state"] = state.get(r["key"])
    return {"routes": routes, "sellers": sell, "typical": typical, "orders": int(len(rec)), "late": int(rec["late"].sum()),
            "period": _period(table)}


def _label(kind: str, r: dict) -> str:
    return r["key"] if kind == "routes" else f"{r['key'][:8]}…"


def _rows(kind: str, res: dict) -> list[dict]:
    return [{"label": _label(kind, r), "detail": r.get("state") if kind == "sellers" else None, "orders": r["orders"], "late": r["late"],
             "rate": float(r["rate"]), "rate_text": _pct(r["rate"]), "range_text": f"between {_pct(r['low'])} and {_pct(r['high'])}",
             "excess": float(r["excess"]), "excess_text": f"{r['excess']:.0f} more late orders than typical",
             "whole_text": f"{_pct(r['whole_rate'])} over the whole period" if r["whole_rate"] is not None else "not available"} for r in res["rows"]]


def build_setup(c: dict) -> dict:
    a, b = c["period"]
    span = span_text(a, b)
    late, orders, typical = c["late"], c["orders"], c["typical"]
    nr, ns = c["routes"]["clear_count"], c["sellers"]["clear_count"]
    pr, ps = c["routes"]["total_excess"] / late if late else 0.0, c["sellers"]["total_excess"] / late if late else 0.0
    head = [f"From {span}, {late:,} of {orders:,} delivered orders were late ({_pct(typical)}). Each route and seller is compared with that typical rate."]
    if nr == 0 and ns == 0:
        head.append("No route or seller is clearly above the typical late rate, so there is nothing to fix first.")
    else:
        text = (f"{nr} routes and {ns} sellers are clearly above it. Even if every one of them were brought down to the typical rate, that would "
                f"avoid at most {pr * 100:.0f}% (routes) or {ps * 100:.0f}% (sellers) of the late orders.")
        if max(pr, ps) < 0.5:
            text += " So most late orders do not come from a few clearly worse routes or sellers."
        head.append(text)

    def group(kind: str, title: str, who: str) -> dict:
        res = c[kind]
        shown = len(res["rows"])
        summary = (f"{res['clear_count']} {who} are clearly above the typical rate. Their extra late orders total about {res['total_excess']:.0f} "
                   f"of the {late:,} late orders." + (f" The top {shown} are shown." if res["clear_count"] > shown else ""))
        return {"id": kind, "title": title, "summary": summary, "clear_count": res["clear_count"], "rows": _rows(kind, res),
                "caption": (f"At least {O.MIN_ORDERS} delivered orders from {span}. Listed only if even the low end of the likely range is above the "
                            f"typical rate ({_pct(typical)}). Largest number of extra late orders first. These are rates that actually happened.")}
    payload = {
        "meta": {"api_version": API_VERSION, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "window": {"start": sc.RELIABLE_WINDOW_START, "end": sc.RELIABLE_WINDOW_END},
                 "formula_versions": {"actions": O.ACTIONS_VERSION}, "dataset_fingerprint": "live"},
        "evidence_observed": EVIDENCE_OBSERVED, "evidence_assumption": EVIDENCE_ASSUMPTION, "headline": head,
        "groups": [group("routes", "Routes above the typical late rate", "routes"), group("sellers", "Sellers above the typical late rate", "sellers")],
        "effect_options": [{"value": str(e), "label": ("A fix removes all of the extra late orders (best case)" if e == 1.0
                                                      else f"A fix removes {e * 100:.0f}% of the extra late orders")} for e in EFFECTS],
        "caveats": [
            f"The counts come from three months in which late deliveries were fairly rare ({late:,} of {orders:,} orders), so each group's numbers are small. Read the ranges.",
            "How much a fix helps is your assumption. The data cannot say, so every result here is a scenario, not a forecast.",
            "A group above the typical rate is not necessarily at fault. The data shows where lateness happened, not why.",
            "An order with several sellers counts for each of them, so seller figures can overlap. Only delivered orders are counted.",
        ],
        "guide": guide("optimization"),
    }
    return clean(payload)


def run_scenario(c: dict, kind: str, effect: float) -> dict:
    if kind not in ("routes", "sellers"):
        raise BadInput(f"Unknown kind '{kind}'.")
    try:
        s = O.scenario(c[kind], effect)
    except ValueError as exc:
        raise BadInput(str(exc))
    a, b = c["period"]
    span, late, who = span_text(a, b), c["late"], NAME[kind]
    pct = f"{effect * 100:.0f}%"
    res = c[kind]
    steps = [{"rank": x["rank"], "label": _label(kind, res["rows"][x["rank"] - 1]),
              "avoided": float(x["avoided"]), "avoided_text": f"about {x['avoided']:.1f} fewer late orders",
              "cumulative": float(x["cumulative"]), "cumulative_text": f"about {x['cumulative']:.1f}"} for x in s["steps"]]
    if not steps:
        head = f"No {kind[:-1]} is clearly above the typical late rate, so there is nothing to fix first."
    else:
        k, cum = len(steps), s["steps"][-1]["cumulative"]
        noun = lambda n: who if n > 1 else who[:-1]
        lead = f"If a fix removed {pct} of a group's extra late orders, fixing "
        tail = f"in a period like {span} ({cum / late * 100:.1f}% of the {late:,} late orders)"
        if k == 1 and res["clear_count"] == 1:
            head = f"{lead}the one {noun(1)} that is clearly above typical would avoid about {cum:.0f} late orders {tail}."
        elif k == res["clear_count"]:
            head = f"{lead}all {k} {noun(k)} that are clearly above typical would avoid about {cum:.0f} late orders {tail}."
        else:
            head = (f"{lead}the top {k} {noun(k)} would avoid about {cum:.0f} late orders {tail}. "
                    f"Fixing all {res['clear_count']} {noun(res['clear_count'])} that are clearly above typical would avoid about {s['all']:.0f}.")
    return clean({"kind": kind, "headline": head, "steps": steps, "evidence": EVIDENCE_ASSUMPTION,
                  "note": "This is a scenario built on your assumption about what a fix achieves. It is not a forecast, and the data cannot confirm the effect."})


class ActionsService:
    """Computes both rankings once in the background; the scenario for any stated effect is instant."""

    def __init__(self, loader) -> None:
        self._loader = loader                  # () -> (table, items, sellers)
        self._lock = threading.Lock()
        self._state, self._detail, self._c, self._payload, self._thread = "preparing", None, None, None, None
        self._done = threading.Event()

    def start(self) -> None:
        with self._lock:
            if self._thread is not None:
                return
            self._thread = threading.Thread(target=self._run, name="actions-loader", daemon=True)
            self._thread.start()

    def wait(self, timeout: float | None = None) -> bool:
        return self._done.wait(timeout)

    def _run(self) -> None:
        try:
            c = compute(*self._loader())
            payload = build_setup(c)
            ActionsSetup.model_validate(payload)
            with self._lock:
                self._c, self._payload, self._state = c, payload, "ready"
        except Exception as exc:
            log.exception("late-delivery actions preparation failed")
            with self._lock:
                self._state, self._detail = "failed", f"{type(exc).__name__}: {exc}"
        finally:
            self._done.set()

    def _ready(self):
        with self._lock:
            if self._state != "ready":
                raise NotReady(self._state, self._detail)
            return self._c, self._payload

    def setup(self) -> dict:
        return self._ready()[1]

    def run(self, req) -> dict:
        return ActionsResult.model_validate(run_scenario(self._ready()[0], req.kind, req.effect)).model_dump()

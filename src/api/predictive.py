"""
Builds the Predictive Insights payload. The forecast, its range and the backtest scores come from src/predict;
this module only turns them into plain sentences and chart rows. No calculation happens here beyond formatting.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd

from src.api.overview import API_VERSION, clean
from src.api.plain import guide
from src.api.schemas import Predictive
from src.kpi import KPIEngine
from src.kpi.engine import FORMULA_VERSION
from src.predict.outlook import MIN_HISTORY, NAIVE, OUTLOOK_VERSION, RECENT, outlook

EVIDENCE = "Model-based estimate"
LABEL = {"last": "Same as last month", "avg3": "Average of the last three months", "trend": "Last month plus the usual monthly change"}
PLAIN = {
    "last": "Assumes next month will look like the latest month.",
    "avg3": "Smooths out one-off ups and downs by averaging the latest three months.",
    "trend": "Carries on the typical month-to-month change seen so far.",
}


def month_name(period: str) -> str:
    return pd.Period(period, "M").strftime("%B %Y")


def _n(v: float) -> str: return f"{v:,.0f}"
def _pct(v: float) -> str: return f"{v * 100:.1f}%"


def _lean(bias: float) -> str:
    if round(abs(bias)) == 0:
        return "has no consistent lean"
    return f"tends to guess {_n(abs(bias))} too {'low' if bias < 0 else 'high'}"


def _worst(o, method: str) -> tuple[str, str]:
    """The biggest single miss of a method: its text, and for the chosen method the month it happened."""
    t = max(o.tests, key=lambda x: abs(x.forecasts[method] - x.actual) / x.actual)
    miss = abs(t.forecasts[method] - t.actual) / t.actual
    return f"{miss * 100:.0f}% off in {month_name(t.month)}", f"{month_name(t.month)}, when the forecast was {miss * 100:.0f}% off the real number and orders came in {'higher' if t.actual > t.forecasts[method] else 'lower'} than forecast"


def _headline(o) -> list[str]:
    if o.status in ("insufficient_history", "insufficient_evidence"):
        return [f"No forecast is given. {o.reason}"]
    month = month_name(o.outlook_month)
    s, naive = o.scores[o.method], o.scores[NAIVE]
    if o.status == "beats_naive":
        return [f"About {_n(o.forecast)} orders are expected in {month}, most likely between {_n(o.low)} and {_n(o.high)}.",
                f"This uses the \"{LABEL[o.method].lower()}\" method. Tested on {len(o.tests)} past months, it was off by {_pct(s['mape'])} on average, "
                f"against {_pct(naive['mape'])} for simply guessing \"same as last month\"."]
    return [f"No method tested did better than simply repeating last month, so the best guide is about {_n(o.forecast)} orders in {month}, "
            f"with a rough range of {_n(o.low)} to {_n(o.high)}. Treat it loosely.",
            f"Over {len(o.tests)} past months this guess was off by {_pct(s['mape'])} on average."]


def _rows(months: list[str], values, o) -> list[dict]:
    rows = [{"month": m, "kind": "history", "actual": float(v), "forecast": None, "low": None, "high": None} for m, v in zip(months, values)]
    if o.forecast is None:
        return rows
    by_month = {r["month"]: r for r in rows}
    for t in o.tests:
        f = t.forecasts[o.method]
        by_month[t.month].update(kind="test", forecast=f, low=f * (o.low / o.forecast), high=f * (o.high / o.forecast))
    rows.append({"month": o.outlook_month, "kind": "outlook", "actual": None, "forecast": o.forecast, "low": o.low, "high": o.high})
    return rows


def _methods(o) -> list[dict]:
    out = []
    for m in o.scores:
        s = o.scores[m]
        out.append({"id": m, "label": LABEL[m], "plain": PLAIN[m], "avg_miss": _pct(s["mape"]), "avg_miss_value": float(s["mape"]), "avg_miss_orders": f"{_n(s['mae'])} orders",
                    "lean": _lean(s["bias"]), "worst": _worst(o, m)[0],
                    "recent_miss": _pct(o.recent_scores[m]["mape"]) if o.recent_scores else None,
                    "recent_miss_value": float(o.recent_scores[m]["mape"]) if o.recent_scores else None, "chosen": m == o.method})
    return out


def build_orders_outlook(months: list[str], values, window_end: str) -> dict:
    o = outlook(months, values)
    n = len(o.tests)
    if o.forecast is None:
        how, recent, caveats = "", None, []
    else:
        first, last = month_name(o.tests[0].month), month_name(o.tests[-1].month)
        how = (f"To test each method, we pretended to stand at the end of each month before {first} through {last}, used only the months up to then to guess "
               f"the next one, and compared with what really happened. That gives {n} tests. The likely range is what the real number did in those tests"
               f"{', leaving out the single best and worst' if o.trimmed else ''}; {sum(o.in_range)} of the {n} months fell inside it.")
        recent = None
        if o.recent_scores:
            r, rn = o.recent_scores[o.method]["mape"], o.recent_scores[NAIVE]["mape"]
            recent = (f"In the most recent {RECENT} months the chosen method was off by {_pct(r)} on average"
                      f"{'' if o.method == NAIVE else f', against {_pct(rn)} for guessing same as last month'}. "
                      "The earlier tests include a period of fast growth, which is harder to predict.")
        caveats = [
            "It counts orders placed, the same as the Overview, including orders that were later canceled.",
            "It looks only at past order counts. It does not know about holidays, promotions, price changes or anything you plan to do.",
            f"There are only {len(months)} months of history, so it cannot learn seasons. The biggest miss in the tests was {_worst(o, o.method)[1]}.",
            "Three simple methods were compared on the same tests, so the winner's real error is probably a little higher than shown.",
            f"The data ends in {month_name(window_end)}, so the forecast for {month_name(o.outlook_month)} cannot be checked against what actually happened.",
        ]
    return {"status": o.status, "evidence": EVIDENCE, "headline": _headline(o), "how": how, "rows": _rows(months, values, o),
            "methods": _methods(o) if o.forecast is not None else [], "recent_note": recent, "caveats": caveats}


def build_predictive_payload(data: dict, fingerprint: str) -> dict:
    """data: the dict returned by src.data_pipeline.load_datasets()."""
    monthly = KPIEngine(data["orders"], data["items"], data["reviews"]).monthly()
    monthly = monthly[monthly["in_window"]]
    months, values = list(monthly["month"]), monthly["orders"].astype(float).values
    payload = {
        "meta": {"api_version": API_VERSION, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "window": {"start": months[0], "end": months[-1]},
                 "formula_versions": {"kpi": FORMULA_VERSION, "outlook": OUTLOOK_VERSION},
                 "dataset_fingerprint": fingerprint},
        "orders": build_orders_outlook(months, values, months[-1]),
        "guide": guide("predictive"),
    }
    payload = clean(payload)
    Predictive.model_validate(payload)
    return payload

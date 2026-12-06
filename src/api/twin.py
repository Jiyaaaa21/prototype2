"""
Live twin API: the twin clock and the prediction-vs-actual tracker.

Everything is built once in the background (like the other data pages) and cached on disk:
  * one tracker payload per clock stop (/api/twin?as_of=...);
  * one Overview per clock month (/api/overview?as_of=...), built from what was known at that month.
The 'latest' stop's Overview is the ordinary Overview, served by the Overview service.
No calculation happens here: the feed and the record live in src.twin, KPIs in src.kpi.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable

import pandas as pd

from src.api.overview import build_overview_payload, clean
from src.api.schemas import Twin
from src.api.service import OverviewService
from src.kpi.engine import KPIEngine
from src.twin import feed
from src.twin.calibration import LEARNED, calibrate, series as calibration_series
from src.twin.ledger import LEDGER_VERSION, RECENT, Prediction, at, build_ledger, miss, summarise

TWIN_VERSION = f"twin-1.3/{LEDGER_VERSION}"
_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _label(month: str) -> str:
    p = pd.Period(month, "M")
    return f"{_MONTHS[p.month - 1]} {p.year}"


def _pair(a: str, b: str) -> str:
    pa, pb = pd.Period(a, "M"), pd.Period(b, "M")
    return f"{_MONTHS[pa.month - 1]} and {_label(b)}" if pa.year == pb.year else f"{_label(a)} and {_label(b)}"


def _miss_text(unit: str, kind: str, v: float | None) -> str | None:
    if v is None:
        return None
    if kind == "relative":
        return f"{v * 100:.1f}%"
    return f"{v * 100:.1f} pts" if unit == "ratio" else f"{v:.2f}"


def build_views(data: dict) -> dict[str, pd.DataFrame]:
    """As-of month -> monthly KPIs as known at the end of that month, for every month the twin has lived through."""
    views = {}
    for m in pd.period_range(feed.OPERATING_START, feed.data_end(data), freq="M"):
        a = str(m)
        k = feed.known_at(data, a)
        views[a] = KPIEngine(k["orders"], k["items"], k["reviews"],
                             window=(feed.OPERATING_START, feed.window_end(a))).monthly()
    return views


def _rows(t, view: pd.DataFrame, preds: list[Prediction], as_of: str) -> list[dict]:
    """One row per month for the chart: the actual as known now, plus forecast, range and verdict where one was made."""
    last = str(pd.Period(as_of, "M") - t.settle)
    v = view.set_index("month")
    by_month = {p.month: p for p in preds}
    end = min(max([pd.Period(last, "M")] + [pd.Period(p.month, "M") for p in preds]), pd.Period(feed.RELIABLE_END, "M"))
    months = [str(p) for p in pd.period_range(feed.OPERATING_START, end, freq="M")]
    rows = []
    for m in months:
        p = by_month.get(m)
        settled = pd.Period(m, "M") <= pd.Period(last, "M")
        actual = None
        if p is not None and p.scored:
            actual = p.actual
        elif settled and m in v.index and not pd.isna(v.at[m, t.key]):
            actual = float(v.at[m, t.key])
        rows.append({"month": m, "actual": actual,
                     "forecast": p.forecast if p else None, "low": p.low if p else None, "high": p.high if p else None,
                     "outside": p.side if p is not None and p.side in ("above", "below") else None})
    return rows


RECENT_SHIFT = 3            # a shift in the last three months is shown on the tile


def fixed_settings() -> list[dict]:
    """What the twin cannot learn from Olist, with the value it uses."""
    from src.api.dynamic import default_elasticity
    from src.control.plant import PlantParams
    p = PlantParams()
    return [{"key": "elasticity", "name": "Price reaction", "value_text": f"{default_elasticity():.2f}"},
            {"key": "response_time", "name": "Customer response time", "value_text": f"{p.tau_months + p.dead_time_months:.1f} months"}]


def calibration_payload(cal_series: dict, as_of: str) -> dict:
    a = pd.Period(as_of, "M")
    first = pd.Period(feed.CLOCK_START, "M")
    learned = []
    for key, name, unit in LEARNED:
        end = min(a, pd.Period(feed.RELIABLE_END, "M"))          # clock months past the data end repeat its last month
        now = next((r for r in reversed(cal_series[key]) if pd.Period(r[0], "M") <= a), None)
        flagged = [min(pd.Period(r[0], "M"), end).strftime("%Y-%m") for r in cal_series[key]
                   if first <= pd.Period(r[0], "M") <= a and r[2] and (a - pd.Period(r[0], "M")).n < RECENT_SHIFT]
        rows = [r for r in cal_series[key] if first <= pd.Period(r[0], "M") <= end]
        learned.append({"key": key, "name": name, "unit": unit, "value": now[1] if now else None,
                        "shifted_month": flagged[-1] if flagged else None,
                        "series": [{"month": m, "value": v} for m, v, _ in rows if v is not None]})
    return {"learned": learned, "fixed": fixed_settings()}


def twin_payload(stop: str, data: dict, views: dict, ledger: list[Prediction], stops: list[str], fingerprint: str,
                 cal_series: dict | None = None) -> dict:
    as_of = feed.resolve(stop, data)
    seen = at(ledger, as_of)
    tracks = summarise(seen)
    kpis, alerts = [], []
    for tr in tracks:
        t = tr.kpi
        last = tr.scored[-RECENT:]
        nxt = tr.pending
        kpis.append({
            "key": t.key, "name": t.name, "unit": t.unit,
            "typical_miss": tr.typical_miss, "typical_miss_text": _miss_text(t.unit, t.miss_kind, tr.typical_miss),
            "in_range": tr.in_range, "recent": tr.recent, "alert": tr.alert is not None,
            "next": {"month": nxt.month, "forecast": nxt.forecast, "low": nxt.low, "high": nxt.high} if nxt else None,
            "last": ({"month": last[-1].month, "forecast": last[-1].forecast, "actual": last[-1].actual,
                      "miss_text": _miss_text(t.unit, t.miss_kind, miss(t, last[-1])), "outside": last[-1].side != "inside"}
                     if last else None),
            "rows": _rows(t, views[as_of], [p for p in seen if p.kpi == t.key], as_of),
        })
        if tr.alert:
            a, b = tr.alert
            sides = f"both {a.side}" if a.side == b.side else f"{a.side}, then {b.side}"
            alerts.append({"kpi": t.key, "name": t.name, "text": f"{t.name} outside the expected range in {_pair(a.month, b.month)} ({sides})"})
    in_range = sum(k["in_range"] for k in kpis)
    total = sum(k["recent"] for k in kpis)
    inflow_month = feed.window_end(as_of)        # past the last full-volume month, report that month
    return clean({
        "meta": {"version": TWIN_VERSION, "dataset_fingerprint": fingerprint},
        "clock": {"stops": [{"key": s, "label": "Latest" if s == feed.LATEST else _label(s)} for s in stops],
                  "as_of": stop, "month": as_of, "label": _label(as_of)},
        "inflow": {"month": inflow_month, **feed.month_inflow(feed.known_at(data, as_of), inflow_month)},
        "summary": {"in_range": in_range, "total": total, "months": RECENT,
                    "text": f"{in_range} of {total} forecasts in range" if total else None},
        "alerts": alerts,
        "kpis": kpis,
        "calibration": calibration_payload(cal_series, as_of) if cal_series is not None else None,
    })


def build_twin_core(data: dict, fingerprint: str) -> dict:
    """Every clock stop's tracker payload (what the twin clock needs). Built before the past Overviews so the clock
    is usable sooner."""
    return {k: v for k, v in build_twin_bundle(data, fingerprint, overviews=False).items()}


def build_clock_overviews(data: dict, fingerprint: str) -> dict:
    """The Overview at every past clock month (the slow part), served once ready."""
    stops = feed.clock_stops(data)
    return {"meta": {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}, "twin": {},
            "overviews": {s: build_overview_payload(feed.known_at(data, s), fingerprint, window_end=feed.window_end(s), as_of=s)
                          for s in stops if s != feed.LATEST}}


def build_twin_bundle(data: dict, fingerprint: str, overviews: bool = True) -> dict:
    """Every clock stop's tracker payload and every clock month's Overview, ready to serve."""
    views = build_views(data)
    ledger = build_ledger(views)
    stops = feed.clock_stops(data)
    cal_series = calibration_series({m: calibrate(data, m) for m in views})
    twin = {}
    for s in stops:
        p = twin_payload(s, data, views, ledger, stops, fingerprint, cal_series)
        Twin.model_validate(p)
        twin[s] = p
    overviews = {s: build_overview_payload(feed.known_at(data, s), fingerprint, window_end=feed.window_end(s), as_of=s)
                 for s in stops if s != feed.LATEST} if overviews else {}
    return {"meta": {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")},
            "twin": twin, "overviews": overviews}


class TwinService:
    """Wraps the cached bundle. Unknown months raise KeyError (404); before it is ready, NotReady (503)."""

    def __init__(self, bundle: OverviewService, history: OverviewService | None = None) -> None:
        self._bundle, self._history = bundle, history          # history: past Overviews, when built separately

    @classmethod
    def from_builder(cls, build: Callable[[str], dict], fingerprint: Callable[[], str], cache_path) -> "TwinService":
        return cls(OverviewService(build=build, fingerprint=fingerprint, cache_path=cache_path))

    def start(self) -> None:
        """Starts the clock payloads; the past Overviews start with start_history() (or here if none is split off)."""
        self._bundle.start()

    def start_history(self) -> None:
        if self._history is not None:
            self._history.start()

    def wait_ready(self, timeout: float | None = None) -> bool:
        """The twin clock is usable (the past Overviews may still be building)."""
        return self._bundle.wait(timeout)

    def wait(self, timeout: float | None = None) -> bool:
        ok = self._bundle.wait(timeout)
        return ok and (self._history is None or self._history.wait(timeout))

    def status(self) -> dict:
        return self._bundle.status()

    def twin(self, as_of: str | None) -> dict:
        b = self._bundle.overview()
        key = feed.LATEST if as_of in (None, "", feed.LATEST) else as_of
        if key not in b["twin"]:
            raise KeyError(f"The twin clock has no month {as_of}.")
        return b["twin"][key]

    def overview(self, as_of: str) -> dict:
        b = (self._history or self._bundle).overview()
        if as_of not in b["overviews"]:
            raise KeyError(f"The twin clock has no month {as_of}.")
        return b["overviews"][as_of]

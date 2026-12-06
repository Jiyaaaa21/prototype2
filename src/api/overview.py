"""
Builds the Overview payload from the engines. No calculation happens here:
KPIs come from src.kpi, rankings from src.analysis, the health label, insights
and actions from src.assessment. This module only assembles, formats text and
cleans values for JSON (NaN becomes null).
"""
from __future__ import annotations

import calendar
import math
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from src.analysis.drivers import build_order_frame
from src.data_governance import schema as sc
from src.analysis.ranking import analyse
from src.assessment.lateness import lateness_summary
from src.assessment.narrative import assess
from src.assessment.rules import RULES_VERSION, fmt_change, fmt_value, kpi_status
from src.kpi.engine import EVIDENCE, FORMULA_VERSION, KPIEngine
from src.api.plain import KPI_PLAIN, guide, measure_plain
from src.api.schemas import Overview

API_VERSION = "api-1.2"
YEARS_VERSION = "years-1.1"
DRIVERS_VERSION = "drivers-1.4"
N_BOOT = 1000
DIRECTION = {"improving": "good", "declining": "bad", "stable": "flat", "unavailable": "none"}


def clean(obj):
    """Recursively convert numpy / pandas values to plain JSON types; NaN and inf become None."""
    if isinstance(obj, dict):
        return {str(k): clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [clean(v) for v in obj]
    if isinstance(obj, (np.bool_, bool)):
        return bool(obj)
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        f = float(obj)
        return None if math.isnan(f) or math.isinf(f) else f
    if isinstance(obj, (pd.Period, pd.Timestamp)):
        return str(obj)
    if obj is pd.NA or obj is pd.NaT:
        return None
    return obj


def value_text(kpi) -> str:
    if kpi.key == "satisfaction" and kpi.value is not None:
        return f"{kpi.value:.2f} / 5"
    return fmt_value(kpi.unit, kpi.key, kpi.value)


def compare_value_text(kpi, v: float) -> str:
    """A period value written the way the headline value is, so 'was 88.3%' reads like '91.9%'."""
    return f"{v:.2f}" if kpi.key == "satisfaction" else fmt_value(kpi.unit, kpi.key, v)


def compare_payload(kpi, comparison) -> dict:
    s = kpi_status(kpi, comparison)
    return {"valid": comparison.valid, "reason": comparison.reason, "period": comparison.current_period,
            "previous_period": comparison.previous_period, "current": comparison.current, "previous": comparison.previous,
            "current_text": None if comparison.current is None else compare_value_text(kpi, comparison.current),
            "previous_text": None if comparison.previous is None else compare_value_text(kpi, comparison.previous),
            "change": comparison.change, "change_kind": comparison.change_kind,
            "change_text": fmt_change(kpi.unit, comparison.change) if s["status"] != "unavailable" else None,
            "status": s["status"], "direction": DIRECTION[s["status"]]}


def kpi_payload(kpi) -> dict:
    out = {"key": kpi.key, "name": kpi.name, "value": kpi.value, "value_text": value_text(kpi), "unit": kpi.unit,
           "higher_is_better": kpi.higher_is_better, "definition": kpi.definition, "limitation": kpi.limitation,
           "sample_size": kpi.sample_size, "evidence": kpi.evidence, "plain": KPI_PLAIN[kpi.key],
           "vs_previous": compare_payload(kpi, kpi.comparison),
           "vs_last_year": compare_payload(kpi, kpi.year_over_year)}
    if kpi.key == "gmv":
        net = kpi.secondary["net_gmv"]
        out["net_gmv"] = net
        out["net_gmv_text"] = f"{fmt_value('BRL', 'gmv', net)} after removing canceled and unavailable orders"
    return out


KPI_KEYS = ("gmv", "orders", "aov", "cancellation_rate", "on_time_rate", "satisfaction")


def span_text(months: list[int]) -> str:
    """[1,2,3,4] -> 'Jan to Apr'; [1,2,4] -> 'Jan, Feb, Apr'; [5] -> 'May'."""
    name = lambda m: calendar.month_abbr[m]
    if len(months) == 1:
        return name(months[0])
    if months == list(range(months[0], months[-1] + 1)):
        return f"{name(months[0])} to {name(months[-1])}"
    return ", ".join(name(m) for m in months)


def years_payload(engine, kpis) -> dict | None:
    """The latest year against the one before, on the months both have. Formatting only: the figures come from the engine."""
    v = engine.years_view()
    if v is None:
        return None
    early, late = v["early"], v["late"]

    def row(label, a, b, a_label, b_label):
        cells = {}
        for k in KPI_KEYS:
            c = engine._compare(k, kpis[k].comparison.change_kind, b, a, (b_label, ""), (a_label, ""), None)
            c.current_period, c.previous_period = b_label, a_label
            cells[k] = compare_payload(kpis[k], c)
        return {"label": label, "cells": cells}

    a_all, b_all = v["matched"]
    matched = row("matched", a_all, b_all, str(early), str(late))["cells"]
    totals = []
    for y, (span, m) in sorted(v["by_year"].items()):
        part = "" if len(span) == 12 else f" ({span_text(span)})"
        values = {k: {"value": m[k], "text": compare_value_text(kpis[k], m[k]) if m[k] is not None else "n/a"}
                  for k in KPI_KEYS}
        totals.append({"year": y, "label": f"{y}{part}", "values": values})
    basis = span_text(v["months"])
    tone = {"improving": "good", "declining": "bad", "stable": "flat"}
    groups = {"good": [], "bad": [], "flat": []}
    for k in KPI_KEYS:
        c = matched[k]
        if c["status"] != "unavailable":
            groups[tone[c["status"]]].append(f"{kpis[k].name} {c['change_text']}" if c["status"] != "stable" else kpis[k].name)
    verdict = [{"tone": t, "text": f"{lead}: {', '.join(groups[t])}."}
               for t, lead in (("good", "Better"), ("bad", "Weaker"), ("flat", "About the same")) if groups[t]]
    return {"early": early, "late": late, "basis": basis, "evidence": EVIDENCE, "totals": totals, "kpis": matched,
            "months": [row(calendar.month_abbr[m], a, b, f"{calendar.month_abbr[m]} {early}", f"{calendar.month_abbr[m]} {late}")
                       for m, a, b in v["by_month"]],
            "quarters": [row(f"Q{q}", a, b, f"Q{q} {early}", f"Q{q} {late}") for q, a, b in v["by_quarter"]],
            "verdict": verdict}


def build_overview_payload(data: dict, fingerprint: str, window_end: str | None = None, as_of: str | None = None) -> dict:
    """data: the dict returned by src.data_pipeline.load_datasets(), or src.twin.feed.known_at() of it.
    window_end and as_of are set only for a twin-clock position; without them this is the latest Overview."""
    engine = KPIEngine(data["orders"], data["items"], data["reviews"],
                       window=(sc.RELIABLE_WINDOW_START, window_end) if window_end else None)
    kpis = engine.compute()
    frame = build_order_frame(data["orders"], data["items"], data["reviews"], data["customers"])
    drivers = analyse(frame, data["items"], n_boot=N_BOOT,
                      provenance={"analysis_version": DRIVERS_VERSION, "bootstrap_resamples": N_BOOT, "seed": 11})
    c = kpis["gmv"].comparison
    lateness = lateness_summary(frame, data["items"], c.current_period, c.previous_period)
    assessment = assess(kpis, drivers, lateness)
    monthly = engine.monthly()
    payload = {
        "meta": {"api_version": API_VERSION, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "window": {"start": kpis["gmv"].window["start"], "end": kpis["gmv"].window["end"]},
                 "comparison_months": engine.comparison_months,
                 "formula_versions": {"kpi": FORMULA_VERSION, "health": RULES_VERSION, "drivers": DRIVERS_VERSION, "years": YEARS_VERSION},
                 "dataset_fingerprint": fingerprint, **({"as_of": as_of} if as_of else {})},
        "kpis": [kpi_payload(kpis[k]) for k in ("gmv", "orders", "aov", "cancellation_rate", "on_time_rate", "satisfaction")],
        "monthly": monthly.to_dict("records"),
        "years": years_payload(engine, kpis),
        "top_kpis": {"headline": drivers["headline"],
                     "lenses": {"overall": drivers["rankings"]["overall"], "satisfaction": drivers["rankings"]["satisfaction"]},
                     "deferred": drivers["rankings"]["deferred"]},
        "assessment": {k: assessment[k] for k in ("health", "insights", "actions")},
    }
    for lens in payload["top_kpis"]["lenses"].values():
        for r in lens:
            r["measure_plain"] = measure_plain(r["name"], r["measure"])
    payload["guide"] = guide("overview")
    payload = clean(payload)
    Overview.model_validate(payload)      # the contract is checked before anything is cached or served
    return payload

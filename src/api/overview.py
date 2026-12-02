"""
Builds the Overview payload from the engines. No calculation happens here:
KPIs come from src.kpi, rankings from src.analysis, the health label, insights
and actions from src.assessment. This module only assembles, formats text and
cleans values for JSON (NaN becomes null).
"""
from __future__ import annotations

import math
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from src.analysis.drivers import build_order_frame
from src.analysis.ranking import analyse
from src.assessment.lateness import lateness_summary
from src.assessment.narrative import assess
from src.assessment.rules import RULES_VERSION, fmt_change, fmt_value, kpi_status
from src.kpi.engine import FORMULA_VERSION, KPIEngine
from src.api.schemas import Overview

API_VERSION = "api-1.1"
DRIVERS_VERSION = "drivers-1.0"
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


def compare_payload(kpi, comparison) -> dict:
    s = kpi_status(kpi, comparison)
    return {"valid": comparison.valid, "reason": comparison.reason, "period": comparison.current_period,
            "previous_period": comparison.previous_period, "current": comparison.current, "previous": comparison.previous,
            "change": comparison.change, "change_kind": comparison.change_kind,
            "change_text": fmt_change(kpi.unit, comparison.change) if s["status"] != "unavailable" else None,
            "status": s["status"], "direction": DIRECTION[s["status"]]}


def kpi_payload(kpi) -> dict:
    out = {"key": kpi.key, "name": kpi.name, "value": kpi.value, "value_text": value_text(kpi), "unit": kpi.unit,
           "higher_is_better": kpi.higher_is_better, "definition": kpi.definition, "limitation": kpi.limitation,
           "sample_size": kpi.sample_size, "evidence": kpi.evidence,
           "vs_previous": compare_payload(kpi, kpi.comparison),
           "vs_last_year": compare_payload(kpi, kpi.year_over_year)}
    if kpi.key == "gmv":
        net = kpi.secondary["net_gmv"]
        out["net_gmv"] = net
        out["net_gmv_text"] = f"{fmt_value('BRL', 'gmv', net)} after removing canceled and unavailable orders"
    return out


def build_overview_payload(data: dict, fingerprint: str) -> dict:
    """data: the dict returned by src.data_pipeline.load_datasets()."""
    engine = KPIEngine(data["orders"], data["items"], data["reviews"])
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
                 "formula_versions": {"kpi": FORMULA_VERSION, "health": RULES_VERSION, "drivers": DRIVERS_VERSION},
                 "dataset_fingerprint": fingerprint},
        "kpis": [kpi_payload(kpis[k]) for k in ("gmv", "orders", "aov", "cancellation_rate", "on_time_rate", "satisfaction")],
        "monthly": monthly.to_dict("records"),
        "top_kpis": {"headline": drivers["headline"],
                     "lenses": {"overall": drivers["rankings"]["overall"], "satisfaction": drivers["rankings"]["satisfaction"]},
                     "deferred": drivers["rankings"]["deferred"]},
        "assessment": {k: assessment[k] for k in ("health", "insights", "actions")},
    }
    payload = clean(payload)
    Overview.model_validate(payload)      # the contract is checked before anything is cached or served
    return payload

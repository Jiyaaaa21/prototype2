"""
Business-health rules (approved in P6).

The thresholds are business rules chosen by the owner, not statistical results.
They are not calibrated from history: the usual 3-month swing in sales (about 22%)
is inflated by 2017's growth, so a history-based band would call almost anything stable.

KPI status (against the previous 3 months, and against the same months a year earlier):
    stable      the change is within the KPI's threshold (a change exactly at it counts as stable)
    improving / declining   beyond the threshold, in the good / bad direction
    unavailable the comparison could not be made (see its reason)

Overall label, checked in order:
    At Risk          sales (GMV) down AT_RISK_SALES_DROP or more against the previous period,
                     or below the same months last year
    Needs Attention  any of the six KPIs declining against the previous period, or on-time
                     delivery or satisfaction declining against last year
    Performing Well  otherwise
    Not assessed     neither sales comparison is available
"""
from __future__ import annotations

RULES_VERSION = "health-1.1"

# kind matches the KPI engine's comparison: relative (fraction) or absolute (same unit as the KPI)
THRESHOLDS = {
    "gmv": ("relative", 0.05),
    "orders": ("relative", 0.05),
    "aov": ("relative", 0.05),
    "cancellation_rate": ("absolute", 0.0025),    # 0.25 percentage points
    "on_time_rate": ("absolute", 0.01),           # 1 percentage point
    "satisfaction": ("absolute", 0.10),           # 0.10 review-score points
}
AT_RISK_SALES_DROP = -0.20
YOY_WATCH = ("on_time_rate", "satisfaction")       # KPIs whose decline against last year triggers Needs Attention
KPI_ORDER = ["gmv", "orders", "aov", "cancellation_rate", "on_time_rate", "satisfaction"]
EPS = 1e-12
RULE_NOTE = ("The label follows fixed business rules, not a statistical model. At Risk: sales down 20% or more against the "
             "previous 3 months, or below the same months last year. Needs Attention: any KPI declining against the previous "
             "3 months, or on-time delivery or satisfaction declining against last year. Otherwise Performing Well.")


def fmt_value(unit: str, key: str, v: float | None) -> str:
    if v is None:
        return "n/a"
    if unit == "BRL":
        return f"R$ {v / 1e6:,.2f}M" if abs(v) >= 1e6 else f"R$ {v:,.2f}"
    if unit == "count":
        return f"{v:,.0f}"
    if unit == "ratio":
        return f"{v * 100:.2f}%" if key == "cancellation_rate" else f"{v * 100:.1f}%"
    return f"{v:.2f}"


def pretty_span(span: str) -> str:
    """'2018-06 to 2018-08' -> 'Jun to Aug 2018' (or 'Nov 2017 to Jan 2018' across years)."""
    import pandas as pd
    a, b = (pd.Period(x, "M") for x in span.split(" to "))
    return f"{a.strftime('%b')} to {b.strftime('%b %Y')}" if a.year == b.year else f"{a.strftime('%b %Y')} to {b.strftime('%b %Y')}"


def fmt_change(unit: str, change: float) -> str:
    if unit == "ratio":
        return f"{change * 100:+.1f} points"
    if unit == "score":
        return f"{change:+.2f}"
    return f"{change * 100:+.1f}%"


def kpi_status(kpi, comparison) -> dict:
    """Status of one KPI against one comparison. `kpi` is a KPIResult, `comparison` a Comparison."""
    if not comparison.valid or comparison.change is None:
        return {"status": "unavailable", "change": None, "multiple": None, "reason": comparison.reason}
    kind, limit = THRESHOLDS[kpi.key]
    assert comparison.change_kind == kind, f"{kpi.key}: engine kind {comparison.change_kind} != rule kind {kind}"
    delta = comparison.change
    if abs(delta) <= limit + EPS:
        status = "stable"
    elif (delta > 0) == kpi.higher_is_better:
        status = "improving"
    else:
        status = "declining"
    return {"status": status, "change": delta, "multiple": abs(delta) / limit, "reason": None}


def _pick(statuses: dict, which: str, wanted: str, kpis: dict, keys=None) -> dict | None:
    cands = [(v[which]["multiple"], k) for k, v in statuses.items()
             if v[which]["status"] == wanted and (keys is None or k in keys)]
    if not cands:
        return None
    mult, key = max(cands, key=lambda t: (t[0], -KPI_ORDER.index(t[1])))
    s = statuses[key][which]
    k = kpis[key]
    return {"kpi": key, "name": k.name, "change": s["change"], "change_text": fmt_change(k.unit, s["change"]),
            "multiple_of_threshold": mult, "against": "the previous 3 months" if which == "qoq" else "the same months last year"}


def assess_health(kpis: dict) -> dict:
    statuses = {k: {"qoq": kpi_status(kpis[k], kpis[k].comparison),
                    "yoy": kpi_status(kpis[k], kpis[k].year_over_year)} for k in KPI_ORDER}
    gmv = kpis["gmv"]
    g_q, g_y = gmv.comparison, gmv.year_over_year
    q_ok, y_ok = g_q.valid and g_q.change is not None, g_y.valid and g_y.change is not None

    triggers: list[str] = []
    if not q_ok and not y_ok:
        label = "Not assessed"
        triggers.append("Neither sales comparison is available: " + (g_q.reason or g_y.reason or "not enough data") )
    else:
        at_risk = []
        if q_ok and g_q.change <= AT_RISK_SALES_DROP + EPS:
            at_risk.append(f"Sales are {fmt_change('BRL', g_q.change)} against the previous 3 months "
                           f"(limit {AT_RISK_SALES_DROP:+.0%}).")
        if y_ok and g_y.change < 0:
            at_risk.append(f"Sales are {fmt_change('BRL', g_y.change)} against the same months last year.")
        attention = []
        for k in KPI_ORDER:
            if statuses[k]["qoq"]["status"] == "declining":
                attention.append(f"{kpis[k].name}: declining against the previous 3 months "
                                 f"({fmt_change(kpis[k].unit, statuses[k]['qoq']['change'])}).")
        for k in YOY_WATCH:
            if statuses[k]["yoy"]["status"] == "declining":
                attention.append(f"{kpis[k].name}: declining against the same months last year "
                                 f"({fmt_change(kpis[k].unit, statuses[k]['yoy']['change'])}).")
        if at_risk:
            label, triggers = "At Risk", at_risk
        elif attention:
            label, triggers = "Needs Attention", attention
        else:
            label, triggers = "Performing Well", ["No KPI is declining beyond its threshold."]

    trend_status = statuses["gmv"]["qoq"]["status"]
    trend = {"improving": "Improving", "stable": "Stable", "declining": "Declining",
             "unavailable": "Not available"}[trend_status]

    positive = _pick(statuses, "qoq", "improving", kpis)
    concern = _pick(statuses, "qoq", "declining", kpis) or _pick(statuses, "yoy", "declining", kpis)
    context = None
    if y_ok:
        context = (f"Sales are {fmt_change('BRL', g_y.change)} against the same months last year "
                   f"({pretty_span(g_y.current_period)} against {pretty_span(g_y.previous_period)}).")
    return {
        "label": label, "trend": trend, "triggers": triggers, "main_positive": positive, "main_concern": concern,
        "context": context, "statuses": statuses, "rules_version": RULES_VERSION,
        "thresholds": {k: {"kind": v[0], "limit": v[1]} for k, v in THRESHOLDS.items()},
        "at_risk_sales_drop": AT_RISK_SALES_DROP, "rule_note": RULE_NOTE,
    }

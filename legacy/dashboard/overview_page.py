"""Business Overview page."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from legacy.dashboard.component_map import build_component_map, registry_edges
from legacy.dashboard.overview_metrics import compute_overview
from src.analysis.drivers import build_order_frame
from src.analysis.ranking import analyse
from src.assessment.lateness import lateness_summary
from src.assessment.narrative import assess
from src.assessment.rules import fmt_change
from legacy.dashboard.assessment_ui import render_actions, render_health, render_insights
from legacy.dashboard.top_kpis import render_top_kpis
from src.kpi import KPIEngine
from legacy.dashboard.theme import (
    COLORS, chart, compact_money, kpi_card, kpi_row, page_header, section, style_fig,
)

PCT = lambda v: f"{v * 100:.1f}%"


@st.cache_data(show_spinner="Computing business metrics...")
def _overview(_data: dict, cache_key: str) -> dict:
    return compute_overview(_data)


@st.cache_data(show_spinner="Calculating KPIs...")
def _kpis(_data: dict, cache_key: str) -> dict:
    engine = KPIEngine(_data["orders"], _data["items"], _data["reviews"])
    return {"kpis": engine.compute(), "monthly": engine.monthly(), "meta": engine.to_dict()}


@st.cache_data(show_spinner="Analysing what drives your business...")
def _analysis(_data: dict, cache_key: str) -> dict:
    """Driver analysis plus the health label, insights and actions built from it."""
    kpis = KPIEngine(_data["orders"], _data["items"], _data["reviews"]).compute()
    frame = build_order_frame(_data["orders"], _data["items"], _data["reviews"], _data["customers"])
    drivers = analyse(frame, _data["items"], n_boot=1000,
                      provenance={"analysis_version": "drivers-1.0", "bootstrap_resamples": 1000, "seed": 11})
    c = kpis["gmv"].comparison
    lateness = lateness_summary(frame, _data["items"], c.current_period, c.previous_period)
    return {"drivers": drivers, "assessment": assess(kpis, drivers, lateness)}


def _month(period: str) -> str:
    return pd.Period(period, "M").strftime("%b %Y")


def _delta(kpi) -> tuple[str, str, str]:
    """(chip text, chip colour class, small note) for a KPI card, from the engine's comparison."""
    c = kpi.comparison
    if not c.valid:
        return "", "flat", "Comparison unavailable"
    if kpi.unit == "ratio":
        text = f"{c.change * 100:+.1f} pp"
    elif kpi.unit == "score":
        text = f"{c.change:+.2f}"
    else:
        text = f"{c.change * 100:+.1f}%"
    if abs(c.change) < 1e-9:
        return text, "flat", "vs previous 3 months"
    good = (c.change > 0) == kpi.higher_is_better
    return text, "up" if good else "down", "vs previous 3 months"


def _card(kpi, value: str, icon: str, extra: str = "") -> str:
    chip, direction, note = _delta(kpi)
    y = kpi.year_over_year
    last_year = f" · {fmt_change(kpi.unit, y.change)} vs same months last year" if y.valid and y.change is not None else ""
    return kpi_card(kpi.name, value, sub=f"{note}{last_year}{extra}", delta=chip, delta_dir=direction, icon=icon)


def render_overview(data: dict, replay_report: dict | None = None) -> None:
    m = _overview(data, f"{len(data['items'])}-{len(data['orders'])}")
    kp = _kpis(data, f"{len(data['items'])}-{len(data['orders'])}")
    k, monthly = kp["kpis"], kp["monthly"]
    window = monthly[monthly["in_window"]]
    cmp_ = k["gmv"].comparison
    analysis = _analysis(data, f"{len(data['items'])}-{len(data['orders'])}")

    page_header(
        "Business Overview",
        f"{_month(k['gmv'].window['start'])} to {_month(k['gmv'].window['end'])}"
        + (f" · latest 3 months ({_month(cmp_.current_period.split(' to ')[0])} to "
           f"{_month(cmp_.current_period.split(' to ')[1])}) compared with the 3 before"
           if cmp_.valid else ""),
        "Overview")

    render_health(analysis["assessment"])

    kpi_row([
        _card(k["gmv"], compact_money(k["gmv"].value), "dollar"),
        _card(k["orders"], f"{k['orders'].value:,}", "bag"),
        _card(k["aov"], f"R$ {k['aov'].value:,.2f}", "tag"),
    ])
    kpi_row([
        _card(k["cancellation_rate"], f"{k['cancellation_rate'].value * 100:.2f}%", "ban"),
        _card(k["on_time_rate"], PCT(k["on_time_rate"].value), "truck"),
        _card(k["satisfaction"], f"{k['satisfaction'].value:.2f} / 5", "star"),
    ])
    st.caption("Sales (GMV) is the value of items ordered, before cancellations and excluding freight. "
               f"After removing canceled and unavailable orders it is {compact_money(k['gmv'].secondary['net_gmv'])}. "
               "It is not accounting revenue or profit. Figures cover the period with reliable data; "
               "earlier and later months have too few orders to compare.")

    render_top_kpis(analysis["drivers"])

    left, right = st.columns([2, 1])
    with left, st.container(border=True):
        section("Monthly sales (GMV) and orders", basis="observed")
        mo = window
        fig = go.Figure()
        fig.add_bar(x=mo["month"], y=mo["gmv"], name="Sales, GMV (R$)",
                    marker_color=COLORS["blue"],
                    hovertemplate="%{x}<br>R$ %{y:,.0f}<extra></extra>")
        fig.add_scatter(x=mo["month"], y=mo["orders"], name="Orders", yaxis="y2",
                        mode="lines+markers", line=dict(color=COLORS["cyan"], width=2.5),
                        hovertemplate="%{x}<br>%{y:,} orders<extra></extra>")
        fig.update_layout(yaxis2=dict(overlaying="y", side="right", showgrid=False,
                                      tickfont=dict(color=COLORS["muted"])))
        chart(style_fig(fig, 440))
    with right, st.container(border=True):
        section("Payment methods", basis="observed")
        pt = m["payment_types"]
        fig = go.Figure(go.Pie(labels=pt["payment_type"].str.replace("_", " ").str.title(),
                               values=pt["payment_value"], hole=0.62, sort=False,
                               marker=dict(colors=[COLORS["blue"], COLORS["cyan"], COLORS["green"], COLORS["amber"], COLORS["violet"]],
                                           line=dict(color=COLORS["panel"], width=3)),
                               textinfo="percent", textfont=dict(color="#0A0F1C", size=12)))
        chart(style_fig(fig, 440))

    c1, c2 = st.columns(2)
    with c1, st.container(border=True):
        section("Top product categories", basis="observed")
        cat = m["category"].iloc[::-1]
        fig = go.Figure(go.Bar(x=cat["merchandise"], y=cat["category"].str.replace("_", " "),
                               orientation="h", marker_color=COLORS["blue"],
                               hovertemplate="%{y}<br>R$ %{x:,.0f}<extra></extra>"))
        chart(style_fig(fig, 440, legend=False))
    with c2, st.container(border=True):
        section("Top sellers", basis="observed")
        ts = m["top_sellers"].iloc[::-1]
        fig = go.Figure(go.Bar(x=ts["merchandise"], y=ts["label"], orientation="h",
                               marker_color=COLORS["cyan"], customdata=ts["orders"],
                               hovertemplate="Seller %{y}<br>R$ %{x:,.0f}<br>"
                                             "%{customdata:,} orders<extra></extra>"))
        chart(style_fig(fig, 440, legend=False))

    d1, d2 = st.columns(2)
    with d1, st.container(border=True):
        section("On-time delivery by month", basis="observed")
        fig = go.Figure(go.Scatter(x=window["month"], y=window["on_time_rate"] * 100, mode="lines+markers",
                                   line=dict(color=COLORS["green"], width=2.5),
                                   hovertemplate="%{x}<br>%{y:.1f}% on time<extra></extra>"))
        fig.update_yaxes(ticksuffix="%", range=[0, 100])
        chart(style_fig(fig, 420, legend=False))
    with d2, st.container(border=True):
        section("Customer satisfaction by month", basis="observed")
        fig = go.Figure(go.Scatter(x=window["month"], y=window["satisfaction"], mode="lines+markers",
                                   line=dict(color=COLORS["amber"], width=2.5),
                                   hovertemplate="%{x}<br>%{y:.2f} out of 5<extra></extra>"))
        fig.update_yaxes(range=[3.5, 5], title_text="Average review score (axis starts at 3.5)")
        chart(style_fig(fig, 420, legend=False))

    with st.container(border=True):
        section("Review score by delivery time", basis="observed")
        rb = m["review_by_delivery"]
        fig = go.Figure(go.Bar(x=rb["bucket"].astype(str), y=rb["score"],
                               marker_color=COLORS["amber"], customdata=rb["orders"],
                               hovertemplate="%{x}<br>%{y:.2f} average<br>"
                                             "%{customdata:,} orders<extra></extra>"))
        fig.update_yaxes(range=[1, 5])
        chart(style_fig(fig, 340, legend=False))

    render_insights(analysis["assessment"])
    render_actions(analysis["assessment"])

    with st.container(border=True):
        section("Business components")
        chart(build_component_map(registry_edges(), height=540))

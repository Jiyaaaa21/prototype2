"""Dynamic Twin page: closed-loop control, KPI impact ranking, controller lab, experts."""
from __future__ import annotations

import time
from dataclasses import replace

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src.control.closed_loop import (
    D_BOUNDS, K_BOUNDS, Design, business_metrics, compare_controllers, compare_rules,
    evaluate, make_scenario, nominal_from, robustness_grid, run_closed_loop,
)
from src.control.controllers import CONTROLLERS, DESCRIPTIONS
from src.control.plant import PlantParams, monthly_baseline
from src.control.tuning import RULES, RULE_REFERENCES, tune_table
from legacy.dashboard.theme import (
    COLORS, chart, compact_money, kpi_card, kpi_row, page_header, section, style_fig,
)
from src.insights.advisor import advise, recommend_design
from src.insights.expert_panel import Expert, ExpertPanel
from src.insights.kpi_ranking import (
    OUTCOMES, composite_driver_rank, controllability_screen, historical_driver_ranking,
    lever_tornado, monthly_operational_kpis, rank_drivers,
)

BASIS_COLOR = {"What-if range": COLORS["blue"], "Literature": COLORS["violet"],
               "External (IBGE)": COLORS["cyan"], "External (published 19-21%)": COLORS["cyan"],
               "Policy bounds (user-set)": COLORS["amber"]}


# ------------------------------------------------------------------ cached computation
@st.cache_data(show_spinner="Building the monthly plant...")
def _baseline(_data: dict, key: str) -> pd.DataFrame:
    return monthly_baseline(_data)


@st.cache_data(show_spinner="Reading operational KPIs...")
def _operational(_data: dict, key: str) -> pd.DataFrame:
    return monthly_operational_kpis(_data)


def _objects(base: pd.DataFrame, i: dict):
    true_p = PlantParams(elasticity=i["e_true"], tau_months=i["tau"], dead_time_months=i["theta"],
                         noise_sd=i["noise"])
    assumed = PlantParams(elasticity=i["e_assumed"], tau_months=i["tau"], dead_time_months=i["theta"])
    nm = nominal_from(base, assumed)
    scn = make_scenario(len(base), uplift=i["uplift"], step_at=i["step_at"], shock_pct=i["shock"],
                        shock_at=i["shock_at"], forecast_known=i["forecast"])
    return true_p, assumed, nm, scn


@st.cache_data(show_spinner="Comparing controllers...")
def _lab(_base: pd.DataFrame, i: dict, kind: str, rule: str):
    true_p, assumed, nm, scn = _objects(_base, i)
    cols = ["orders ITAE", "orders Overshoot %", "orders Settling (months)", "orders Shock recovery (months)",
            "orders Final error", "orders TV (noisy)", "orders Saturated months %",
            "Months margin below 90% of target", "margin IAE", "Commission revenue vs uncontrolled %",
            "Orders vs uncontrolled %"]
    a = compare_controllers(_base, true_p, scn, nm, rule=rule)[cols].astype(float)
    b = compare_rules(_base, true_p, scn, nm, kind=kind)[cols].astype(float)
    return a, b


@st.cache_data(show_spinner="Ranking every controller and tuning rule, then stress-testing the best...")
def _recommend(_base: pd.DataFrame, i: dict, experts: tuple, spread: float):
    true_p, assumed, nm, scn = _objects(_base, i)
    panel = ExpertPanel([Expert(*e) for e in experts], spread)
    return recommend_design(_base, true_p, scn, nm, panel)


# ------------------------------------------------------------------ inputs
def _init() -> None:
    st.session_state.setdefault("dt_experts", [])
    st.session_state.setdefault("dt_spread", 0.5)


def _panel() -> ExpertPanel:
    base = ExpertPanel(spread=st.session_state["dt_spread"])
    p = base
    for name, e, c in st.session_state["dt_experts"]:
        p = p.with_expert(Expert(name, e, c, "User judgement"))
    return p


def _inputs(panel: ExpertPanel) -> dict:
    pooled = panel.pooled()
    default_e = float(np.clip(round(pooled["mean"], 2), -4.0, -0.3))
    with st.container(border=True):
        section("Scenario, plant and controller")
        a, b, c = st.columns(3)
        with a:
            st.caption("Business target and disturbance")
            uplift = st.slider("Orders target vs plan (%)", -20, 30, 10, 1, key="dt_uplift") / 100
            step_at = st.slider("Target changes in month #", 0, 15, 3, key="dt_step")
            shock = st.slider("Demand shock (%)", -30, 30, -10, 1, key="dt_shock") / 100
            shock_at = st.slider("Shock arrives in month #", 1, 19, 10, key="dt_shock_at")
            forecast = st.checkbox("Shock is announced in advance (feedforward knows)", key="dt_forecast")
        with b:
            st.caption("Plant: what the market actually does (assumptions)")
            e_true = st.slider("True price elasticity", -4.0, -0.3, default_e, 0.05, key="dt_etrue",
                               help="Pooled expert value by default. Olist cannot estimate it.")
            tau = st.slider("Demand adjustment lag (months)", 0.5, 4.0, 1.5, 0.1, key="dt_tau")
            theta = st.slider("Dead time (months)", 0.0, 2.0, 0.5, 0.25, key="dt_theta")
            noise = st.slider("Demand noise (%)", 0.0, 6.0, 2.0, 0.5, key="dt_noise") / 100
        with c:
            st.caption("Controller: what it believes and how it is built")
            e_assumed = st.slider("Elasticity the controller assumes", -4.0, -0.3, default_e, 0.05,
                                  key="dt_eassumed", help="Differs from the true value to test model error.")
            kind = st.selectbox("Controller", list(CONTROLLERS), index=2, key="dt_kind")
            st.caption(DESCRIPTIONS[kind])
            rule = st.selectbox("Tuning rule", list(RULES), index=2, key="dt_rule")
            st.caption(RULE_REFERENCES[rule])
    return {"uplift": uplift, "step_at": step_at, "shock": shock, "shock_at": shock_at,
            "forecast": bool(forecast), "e_true": float(e_true), "tau": float(tau), "theta": float(theta),
            "noise": float(noise), "e_assumed": float(e_assumed), "kind": kind, "rule": rule}


# ------------------------------------------------------------------ figures
def _line(fig, x, y, name, color, dash=None, width=2.2, **kw):
    fig.add_trace(go.Scatter(x=x, y=y, name=name, mode="lines",
                             line=dict(color=color, width=width, dash=dash), **kw))


def _orders_fig(df: pd.DataFrame, upto: int | None = None, marker: str | None = None):
    d = df if upto is None else df.iloc[: upto + 1]
    fig = go.Figure()
    _line(fig, d.index, d["target"], "Target", COLORS["slate"], "dash", 1.6)
    _line(fig, d.index, d["base_orders"] / d["plan_orders"], "Uncontrolled", COLORS["red"], "dot", 1.8)
    _line(fig, d.index, d["orders_index"], "Controlled", COLORS["blue"], width=2.8)
    if marker:
        fig.add_vline(x=marker, line=dict(color=COLORS["amber"], width=1, dash="dot"))
    fig.update_yaxes(title="Orders index (plan = 1)")
    return style_fig(fig, 300)


def _lever_fig(df: pd.DataFrame, upto: int | None = None, marker: str | None = None):
    d = df if upto is None else df.iloc[: upto + 1]
    fig = go.Figure()
    _line(fig, d.index, d["discount"] * 100, "Discount (%)", COLORS["cyan"], width=2.6)
    _line(fig, d.index, d["commission"] * 100, "Commission (%)", COLORS["amber"], width=2.6)
    for v, col in ((D_BOUNDS[1] * 100, COLORS["cyan"]), (K_BOUNDS[0] * 100, COLORS["amber"])):
        fig.add_hline(y=v, line=dict(color=col, width=1, dash="dot"), opacity=0.5)
    if marker:
        fig.add_vline(x=marker, line=dict(color=COLORS["amber"], width=1, dash="dot"))
    fig.update_yaxes(title="Lever (%), dotted = policy bound")
    return style_fig(fig, 300)


def _margin_fig(df: pd.DataFrame, marker: str | None = None):
    fig = go.Figure()
    _line(fig, df.index, df["margin_target"] * 100, "Margin target", COLORS["slate"], "dash", 1.6)
    _line(fig, df.index, df["margin_rate"] * 100, "Seller margin rate (%)", COLORS["green"], width=2.8)
    if marker:
        fig.add_vline(x=marker, line=dict(color=COLORS["amber"], width=1, dash="dot"))
    fig.update_yaxes(title="Seller margin (% of sales)")
    return style_fig(fig, 300)


def _revenue_fig(df: pd.DataFrame, marker: str | None = None):
    fig = go.Figure()
    _line(fig, df.index, df["base_commission_revenue"] / 1e3, "Uncontrolled", COLORS["red"], "dot", 1.8)
    _line(fig, df.index, df["commission_revenue"] / 1e3, "Controlled", COLORS["violet"], width=2.8)
    if marker:
        fig.add_vline(x=marker, line=dict(color=COLORS["amber"], width=1, dash="dot"))
    fig.update_yaxes(title="Platform commission revenue (R$ thousand)")
    return style_fig(fig, 300)


# ------------------------------------------------------------------ tabs
def _live_tab(base, i):
    true_p, assumed, nm, scn = _objects(base, i)
    design = Design(kind1=i["kind"], kind2=i["kind"], rule=i["rule"])
    df = run_closed_loop(base, true_p, scn, nm, design)
    bm = business_metrics(df)
    last = df.iloc[-6:]
    err = float((last["target"] - last["orders_index"]).abs().mean())
    sat1 = df["sat_orders_loop"].mean()
    kpi_row([
        kpi_card("Orders vs uncontrolled", f"{bm['Orders vs uncontrolled %']:+.1f}%", icon="bag"),
        kpi_card("Commission revenue vs uncontrolled", f"{bm['Commission revenue vs uncontrolled %']:+.1f}%", icon="dollar"),
        kpi_card("Seller margin vs uncontrolled", f"{bm['Seller margin vs uncontrolled %']:+.1f}%", icon="store"),
        kpi_card("Final tracking error", f"{err * 100:.1f} pts", sub="last 6 months", icon="trend"),
        kpi_card("Discount lever pinned", f"{sat1 * 100:.0f}% of months", sub=f"bound {D_BOUNDS[1]:.0%}", icon="percent"),
    ])
    months = list(df.index)
    pick = st.select_slider("Step the twin to a month", months, value=months[-1], key="dt_month")
    idx = months.index(pick)
    row = df.iloc[idx]
    kpi_row([
        kpi_card("Month", pick, sub=f"month #{idx}"),
        kpi_card("Orders index", f"{row['orders_index']:.3f}", sub=f"target {row['target']:.2f}"),
        kpi_card("Discount", f"{row['discount']:.1%}"),
        kpi_card("Commission", f"{row['commission']:.1%}"),
        kpi_card("Seller margin rate", f"{row['margin_rate']:.1%}", sub=f"target {row['margin_target']:.1%}"),
    ])
    marker = pick
    c1, c2 = st.columns(2)
    with c1:
        section("Orders: target, uncontrolled and controlled")
        ph1 = st.empty()
        ph1.plotly_chart(_orders_fig(df, marker=marker), use_container_width=True, config={"displayModeBar": False})
    with c2:
        section("Levers chosen by the controllers")
        ph2 = st.empty()
        ph2.plotly_chart(_lever_fig(df, marker=marker), use_container_width=True, config={"displayModeBar": False})
    c3, c4 = st.columns(2)
    with c3:
        section("Seller margin (protected by the commission loop)")
        chart(_margin_fig(df, marker))
    with c4:
        section("Platform commission revenue (monitored, not controlled)")
        chart(_revenue_fig(df, marker))
    if st.button("Replay month by month", key="dt_replay"):
        for k in range(len(df)):
            ph1.plotly_chart(_orders_fig(df, upto=k), use_container_width=True, config={"displayModeBar": False})
            ph2.plotly_chart(_lever_fig(df, upto=k), use_container_width=True, config={"displayModeBar": False})
            time.sleep(0.12)
    st.caption("Orders and seller margin are controlled. Commission revenue is reported but never "
               "closed in a loop: its gain sign depends on the unknown elasticity (see KPI impact).")
    with st.expander("Month-by-month data"):
        st.dataframe(df[["target", "orders_index", "discount", "commission", "margin_rate", "orders",
                         "nmv", "commission_revenue", "seller_margin"]].round(4), use_container_width=True)


def _impact_tab(base, data, i):
    true_p = PlantParams(elasticity=i["e_assumed"])
    tor = lever_tornado(base, true_p)
    section("Which drivers move the business most", basis="counterfactual")
    mode = st.radio("Rank by impact on", ["Composite (revenue 40%, seller margin 30%, orders 30%)",
                                          *OUTCOMES.values()], horizontal=True, key="dt_rank_by")
    if mode.startswith("Composite"):
        r = composite_driver_rank(tor)
        col, label = "Composite impact (0-100)", "Composite impact (0-100)"
    else:
        key = [k for k, v in OUTCOMES.items() if v == mode][0]
        r = rank_drivers(tor, key)
        col, label = f"Swing % - {mode}", f"Swing in {mode} (%)"
    r = r.iloc[::-1]
    fig = go.Figure(go.Bar(x=r[col], y=r["Driver"], orientation="h",
                           marker_color=[BASIS_COLOR.get(b, COLORS["blue"]) for b in r["Range basis"]],
                           hovertemplate="%{y}<br>%{x:.1f}<extra></extra>"))
    fig.update_xaxes(title=label)
    chart(style_fig(fig, 380, legend=False))
    st.caption("Bar colour = where the range comes from (blue what-if, violet literature, cyan external "
               "source, amber user-set policy bound). The ranking depends on those ranges.")
    show = [c for c in tor.columns if c.startswith("Swing") or c.startswith("Per +1pp")]
    st.dataframe(rank_drivers(tor, "commission_revenue")[["Rank", "Driver", "Range basis", *show]].round(2),
                 hide_index=True, use_container_width=True)

    section("Which KPI-lever pairs are safe to control with a PI loop", basis="counterfactual")
    sc = controllability_screen(base, true_p)
    def cell(r):
        if r["No effect"]:
            return "no link"
        if r["Sign flips"]:
            return f"UNSAFE: flips at e = {r['Flip elasticity']:.2f}"
        return f"safe ({r['Gain min (%/pp)']:+.2f} to {r['Gain max (%/pp)']:+.2f} %/pp)"
    mat = sc.assign(cell=sc.apply(cell, axis=1)).pivot(index="KPI", columns="Lever", values="cell")
    st.dataframe(mat, use_container_width=True)
    st.caption("A PI loop needs the sign of its gain to hold for every plausible elasticity. Where it flips, "
               "the loop would turn into positive feedback. That is why the twin closes loops on orders "
               "(discount) and seller margin (commission), not on revenue.")

    section("What Olist's own history says about operational KPIs", basis="observed")
    hd = historical_driver_ranking(_operational(data, f"{len(data['orders'])}"))
    st.dataframe(hd.round(3), hide_index=True, use_container_width=True)
    if hd["Distinguishable from 0"].any():
        names = ", ".join(hd.loc[hd["Distinguishable from 0"], "KPI (lag 1 month)"])
        st.info(f"Distinguishable from zero: {names}. Treat as indicative: {int(hd['n months'].min())} monthly points.")
    else:
        st.info("No operational KPI is statistically distinguishable from zero over this short history, "
                "so none is given a behavioural link in the twin. Positive delivery-time correlations most likely "
                "reflect reverse causation (growth congests delivery). Delivery and reviews stay monitored, not controlled.")


def _lab_tab(base, i):
    a, b = _lab(base, i, i["kind"], i["rule"])
    section("Eight controllers, same tuning rule", basis="assumption")
    st.dataframe(a.round(3), use_container_width=True)
    section(f"Tuning rules, controller = {i['kind']}", basis="assumption")
    st.dataframe(b.round(3), use_container_width=True)
    true_p, assumed, nm, scn = _objects(base, i)
    pick = st.multiselect("Overlay controllers", list(CONTROLLERS), default=["P", "PI", "PI-AW", "PI-FF"], key="dt_overlay")
    fig = go.Figure()
    first = None
    for k in pick:
        df = run_closed_loop(base, true_p, scn, nm, Design(kind1=k, kind2=k, rule=i["rule"]))
        first = df
        _line(fig, df.index, df["orders_index"], k, None)
    if first is not None:
        _line(fig, first.index, first["target"], "Target", COLORS["slate"], "dash", 1.5)
    fig.update_yaxes(title="Orders index")
    chart(style_fig(fig, 340))

    section("Most robust design", basis="assumption")
    st.caption("Ranks every controller and tuning rule on nominal performance, then stress-tests the best "
               "across the expert elasticity range and different plant timings.")
    if st.button("Find the most robust design", key="dt_reco"):
        panel = _panel()
        ex = tuple((x.name, x.elasticity, x.confidence) for x in panel.experts)
        st.session_state["dt_reco_table"] = _recommend(base, i, ex, panel.spread)
    t = st.session_state.get("dt_reco_table")
    if t is not None:
        best = t.index[0]
        st.success(f"Best under stress: {best[0]} with {best[1]} tuning.")
        st.dataframe(t[["orders ITAE", "orders Overshoot %", "orders TV (noisy)",
                        "Months margin below 90% of target", "Worst-case ITAE",
                        "Robustness failure share", "Final score"]].round(3), use_container_width=True)


def _experts_tab(base, data, i):
    panel = _panel()
    p = panel.pooled()
    section("Expert elasticity panel", basis="external")
    kpi_row([kpi_card("Pooled elasticity", f"{p['mean']:.2f}"),
             kpi_card("80% interval", f"{p['p10']:.2f} to {p['p90']:.2f}"),
             kpi_card("Experts", str(p["n_experts"])),
             kpi_card("Disagreement", f"{p['disagreement']:.2f}", sub="range of expert means")])
    st.dataframe(panel.table().round(3), hide_index=True, use_container_width=True)
    with st.form("dt_add_expert", clear_on_submit=True):
        c1, c2, c3 = st.columns([2, 1, 1])
        name = c1.text_input("Expert / source")
        e = c2.number_input("Elasticity", -6.0, -0.05, -1.2, 0.05)
        conf = c3.slider("Confidence", 0.1, 1.0, 0.7, 0.1)
        if st.form_submit_button("Add expert") and name.strip():
            st.session_state["dt_experts"].append((name.strip(), float(e), float(conf)))
            st.rerun()
    st.slider("Spread of each expert's belief", 0.1, 1.5, key="dt_spread",
              help="User-set. Published means carry no Olist-specific uncertainty.")
    if st.session_state["dt_experts"] and st.button("Remove added experts"):
        st.session_state["dt_experts"] = []
        st.rerun()

    section("Controller-tuning experts", basis="assumption")
    true_p, assumed, nm, scn = _objects(base, i)
    st.caption(f"Identified orders loop: gain {nm.orders_loop.K:.2f}, lag {nm.orders_loop.tau:.2f} months, dead time "
               f"{nm.orders_loop.theta:.2f} (+{nm.orders_loop.ts:.0f} for monthly sampling).")
    st.dataframe(tune_table(nm.orders_loop).round(3), hide_index=True, use_container_width=True)

    section("Advisor findings", basis="counterfactual")
    design = Design(kind1=i["kind"], kind2=i["kind"], rule=i["rule"])
    df = run_closed_loop(base, true_p, scn, nm, design)
    sc = controllability_screen(base, assumed)
    rob = robustness_grid(base, panel.robustness_set(), scn, nm, design, assumed,
                          tau_factors=(0.6, 1.6), theta_add=(0.0, 0.5))
    for f in advise(base, true_p, sc, df, design, p, rob):
        box = {"critical": st.error, "warning": st.warning, "info": st.info}[f.severity]
        box(f"**{f.title}**  \n{f.evidence}  \n*Action:* {f.action}  \n*Basis:* {f.basis}")


def _method_tab():
    section("What is observed, external and assumed")
    st.dataframe(pd.DataFrame([
        ["Prices, freight, orders, payments", "Observed", "Olist tables, operating window 2017-01 to 2018-08"],
        ["Commission 20%, seller cost 72.67%", "External", "Published press / IBGE PAC (see Scenario page)"],
        ["Price elasticity", "Assumed", "Expert panel: Tellis 1988, Bijmolt et al. 2005, plus user experts"],
        ["Demand lag and dead time", "Assumed", "Olist is monthly with no price tests, so timing cannot be estimated"],
        ["Policy bounds (discount 0-20%, commission 10-25%)", "Assumed", "User-set limits for the controllers"],
        ["Commission pass-through to price", "Assumed 0", "Set in PlantParams; non-zero couples the loops"],
        ["Delivery, reviews", "Observed", "Monitored only: no behavioural link is supported by the data"],
    ], columns=["Item", "Status", "Source / note"]), hide_index=True, use_container_width=True)
    st.markdown(
        "**Months 2016-09, 2016-12 and 2018-09 hold 1-6 orders and 2016-10 to 2016-12 is start-up, so the "
        "operating window is 2017-01 to 2018-08.** Orders are controlled as an index against plan, so Olist's "
        "growth trend does not enter the loop. Full method: `docs/dynamic_twin_method.md`.")


def render_dynamic_page(data: dict) -> None:
    _init()
    base = _baseline(data, f"{len(data['items'])}-{len(data['orders'])}")
    page_header("Dynamic Twin",
                "Closed-loop control of orders and seller margin, month by month, with expert-informed tuning",
                "Control room")
    panel = _panel()
    inputs = _inputs(panel)
    if inputs["shock_at"] <= inputs["step_at"]:
        st.warning("The shock arrives before the target changes; the step response is not shown cleanly.")
    if inputs["step_at"] >= len(base) or inputs["shock_at"] > len(base):
        st.error("Choose months inside the operating window.")
        return
    t1, t2, t3, t4, t5 = st.tabs(["Live simulation", "KPI impact ranking", "Controller lab",
                                  "Experts and advisor", "Method"])
    with t1:
        _live_tab(base, inputs)
    with t2:
        _impact_tab(base, data, inputs)
    with t3:
        _lab_tab(base, inputs)
    with t4:
        _experts_tab(base, data, inputs)
    with t5:
        _method_tab()

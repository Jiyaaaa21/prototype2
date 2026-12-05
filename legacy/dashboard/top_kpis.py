"""
"What impacts your business the most?" section of the Overview.

Presentation only: every number and sentence comes from src.analysis (the
backend produces the ranking, explanations, actions and headline).
"""
from __future__ import annotations

import streamlit as st

from legacy.dashboard.theme import _safe, section, tag

LENSES = {
    "What moves net sales": "overall",
    "What moves customer satisfaction": "satisfaction",
}
IMPACT_CLASS = {"High": "hi", "Medium": "md", "Low": "lo", "No measurable effect": "no"}
EVIDENCE_TAG = {"Empirically validated": "validated", "Model-based estimate": "estimate",
                "Insufficient evidence": "insufficient"}
LEGEND = ("Impact shows how much of the measured movement a KPI accounts for. \u201cNo measurable effect\u201d means the "
          "data cannot distinguish its effect from zero. These are associations in observed history, not proven causes. "
          "Rankings for predictive importance and sensitivity to decisions come later.")


def card_html(r: dict) -> str:
    """One ranked KPI as a card. All text is escaped."""
    impact = r["impact_level"]
    related = ", ".join(_safe(x) for x in r["related_kpis"]) or "none measured"
    comps = ", ".join(_safe(x) for x in r["affected_components"])
    return (
        '<div class="drv">'
        f'<div class="drv-head"><span class="drv-rank">{int(r["rank"])}</span>'
        f'<span class="drv-name">{_safe(r["name"])}</span>'
        f'<span class="impact {IMPACT_CLASS.get(impact, "lo")}">{_safe(impact)}</span>'
        f'<span class="drv-val">{_safe(r["current_value"])}</span></div>'
        f'<div class="drv-dir">{_safe(r["direction"])}</div>'
        f'<div class="drv-text">{_safe(r["explanation"])}</div>'
        f'<div class="drv-meta"><b>Related KPIs:</b> {related}<br><b>Business components:</b> {comps}</div>'
        '</div>'
    )


def _evidence_text(r: dict) -> str:
    m = r["measure"]
    lo, hi = m["ci"]
    return (f"{m['quantity']}: {m['estimate']:+.3f} (95% interval {lo:+.3f} to {hi:+.3f}), n={m['n']:,}.")


def render_top_kpis(drivers: dict) -> None:
    section("What impacts your business the most?")
    for line in drivers["headline"]:
        st.markdown(f'<p class="drv-headline">{_safe(line)}</p>', unsafe_allow_html=True)
    choice = st.radio("Ranking view", list(LENSES), horizontal=True, key="drv_lens", label_visibility="collapsed")
    for r in drivers["rankings"][LENSES[choice]]:
        st.markdown(card_html(r), unsafe_allow_html=True)
        with st.expander(f"Evidence and suggested action: {r['name']}"):
            st.markdown(tag(EVIDENCE_TAG.get(r["evidence"], "insufficient")), unsafe_allow_html=True)
            st.markdown(f"**Measured:** {_evidence_text(r)}")
            st.markdown(f"**Suggested action:** {r['recommended_action']}")
    st.caption(LEGEND)

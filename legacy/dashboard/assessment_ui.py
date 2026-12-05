"""
Health banner, business insights and recommended actions for the Overview.

Presentation only: every label, number and sentence comes from src.assessment.
"""
from __future__ import annotations

import streamlit as st

from legacy.dashboard.theme import _safe, section, tag

HEALTH_CLASS = {"Performing Well": "pw", "Needs Attention": "na", "At Risk": "ar"}
KIND_LABEL = {"deteriorating": "Deteriorating", "attention": "Needs attention", "improving": "Improving",
              "structural": "Structural"}
STATUS_CLASS = {"Recommended": "rec", "Recommended with conditions": "cond", "Requires further testing": "test",
                "Inconclusive due to insufficient evidence": "inc", "Not recommended": "not"}
EVIDENCE_TAG = {"Empirically validated": "validated", "Model-based estimate": "estimate",
                "Insufficient evidence": "insufficient"}


def health_html(h: dict) -> str:
    cls = HEALTH_CLASS.get(h["label"], "")
    lines = []
    if h["main_positive"]:
        p = h["main_positive"]
        lines.append(f"<b>Main positive:</b> {_safe(p['name'])} {_safe(p['change_text'])} against {_safe(p['against'])}.")
    if h["main_concern"]:
        c = h["main_concern"]
        lines.append(f"<b>Main concern:</b> {_safe(c['name'])} {_safe(c['change_text'])} against {_safe(c['against'])}.")
    if h["context"]:
        lines.append(f"<b>Context:</b> {_safe(h['context'])}")
    body = "".join(f'<div class="health-line">{x}</div>' for x in lines)
    return (f'<div class="health {cls}"><div class="health-head"><span class="health-label">{_safe(h["label"])}</span>'
            f'<span class="health-trend">Sales trend: {_safe(h["trend"])}</span></div>{body}</div>')


def insight_html(i: dict) -> str:
    return (f'<div class="ins {_safe(i["kind"])}"><div class="ins-head"><span class="kind {_safe(i["kind"])}">'
            f'{_safe(KIND_LABEL.get(i["kind"], i["kind"]))}</span><span class="ins-title">{_safe(i["title"])}</span></div>'
            f'<div class="row"><b>What happened</b>{_safe(i["happened"])}</div>'
            f'<div class="row"><b>Why it matters</b>{_safe(i["matters"])}</div>'
            f'<div class="row"><b>Business component</b>{_safe(i["component"])}</div>'
            f'<div class="row"><b>What to investigate</b>{_safe(i["investigate"])}</div></div>')


def action_html(a: dict) -> str:
    rows = [("Why", a["reason"]), ("Expected benefit", a["benefit"]), ("Potential trade-off or risk", a["trade_off"])]
    if a.get("conditions"):
        rows.insert(1, ("Condition", a["conditions"]))
    if a.get("next_step"):
        rows.append(("Next step", a["next_step"]))
    rows.append(("Supporting KPIs", ", ".join(a["supporting"])))
    body = "".join(f'<div class="row"><b>{_safe(k)}</b>{_safe(v)}</div>' for k, v in rows)
    return (f'<div class="act"><div class="act-head"><span class="act-num">{int(a["priority"])}</span>'
            f'<span class="act-title">{_safe(a["title"])}</span>'
            f'<span class="status {STATUS_CLASS.get(a["status"], "")}">{_safe(a["status"])}</span></div>{body}</div>')


def render_health(assessment: dict) -> None:
    h = assessment["health"]
    st.markdown(health_html(h), unsafe_allow_html=True)
    with st.expander("Why this label?"):
        for t in h["triggers"]:
            st.markdown(f"- {t}")
        st.caption(h["rule_note"])


def render_insights(assessment: dict) -> None:
    section("Business insights")
    for i in assessment["insights"]:
        st.markdown(insight_html(i), unsafe_allow_html=True)
    st.caption("Insights are written by fixed rules from the numbers on this page. Associations are not proven causes.")


def render_actions(assessment: dict) -> None:
    section("Recommended actions")
    for a in assessment["actions"]:
        st.markdown(action_html(a), unsafe_allow_html=True)
        st.markdown(tag(EVIDENCE_TAG.get(a["evidence"], "insufficient")), unsafe_allow_html=True)
    st.caption("Benefits are never estimated beyond what the data measured; where it cannot quantify one, the action says so. "
               "You decide what to do.")

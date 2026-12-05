"""Tests for the Overview health banner, insights, actions, year-over-year notes and satisfaction trend."""
import re

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from src.assessment.narrative import ACTION_ORDER
from legacy.dashboard.assessment_ui import action_html, health_html, insight_html


def health(**kw):
    base = {"label": "Needs Attention", "trend": "Declining",
            "main_positive": {"name": "On-time delivery", "change_text": "+6.3 pp", "against": "the previous 3 months"},
            "main_concern": {"name": "Total sales (GMV)", "change_text": "-12.1%", "against": "the previous 3 months"},
            "context": "Sales are +73.8% against the same months last year (Jun to Aug 2018 against Jun to Aug 2017)."}
    return {**base, **kw}


def insight(**kw):
    base = {"kind": "deteriorating", "title": "Sales & orders", "happened": "Happened.", "matters": "Matters.",
            "component": "Order & Sales Management", "investigate": "Investigate."}
    return {**base, **kw}


def action(**kw):
    base = {"priority": 2, "title": "Do <b>this</b>", "status": "Recommended with conditions", "reason": "Because.",
            "benefit": "Benefit.", "trade_off": "Trade-off.", "supporting": ["Orders", "Total sales (GMV)"],
            "conditions": "", "evidence": "Model-based estimate"}
    return {**base, **kw}


# ------------------------------------------------------------------ html
def test_health_banner_content_and_colour_class():
    h = health_html(health())
    for part in ("Needs Attention", "health na", "Sales trend: Declining", "Main positive:", "On-time delivery", "+6.3 pp",
                 "Main concern:", "-12.1%", "Context:", "+73.8%"):
        assert part in h, part
    assert "health pw" in health_html(health(label="Performing Well")) and "health ar" in health_html(health(label="At Risk"))
    assert 'class="health "' in health_html(health(label="Not assessed"))          # no colour claim when not assessed
    bare = health_html(health(main_positive=None, main_concern=None, context=None))
    assert "Main positive" not in bare and "Main concern" not in bare and "Context" not in bare


def test_insight_and_action_cards_escape_and_show_required_fields():
    i = insight_html(insight(title="<script>x</script>", happened="a < b & c"))
    assert "<script>" not in i and "&lt;script&gt;" in i and "a &lt; b &amp; c" in i
    for part in ("ins deteriorating", "Deteriorating", "What happened", "Why it matters", "Business component", "What to investigate",
                 "Order &amp; Sales Management"):
        assert part in i, part
    a = action_html(action())
    assert "<b>this</b>" not in a and "&lt;b&gt;this&lt;/b&gt;" in a                 # no HTML injection from text
    for part in ('class="act-num">2<', "status cond", "Recommended with conditions", "Why", "Expected benefit",
                 "Potential trade-off or risk", "Supporting KPIs", "Orders, Total sales (GMV)"):
        assert part in a, part
    assert "Condition" not in a and "Next step" not in a
    b = action_html(action(conditions="Check shared causes.", next_step="Track first-time customers."))
    assert "Condition" in b and "Check shared causes." in b and "Next step" in b and "Track first-time customers." in b


def test_every_action_status_has_a_style():
    for s in ACTION_ORDER:
        assert re.search(r'status (rec|cond|test|inc|not)"', action_html(action(status=s))), s


# ------------------------------------------------------------------ page
def _page():
    from legacy.dashboard.overview_page import render_overview
    from legacy.dashboard.theme import apply_theme
    from src.data_pipeline import load_datasets
    apply_theme()
    render_overview(load_datasets())


@pytest.fixture(scope="module")
def page():
    return AppTest.from_function(_page, default_timeout=240).run()


@pytest.fixture(scope="module")
def backend():
    from src.analysis.drivers import build_order_frame
    from src.analysis.ranking import analyse
    from src.assessment.lateness import lateness_summary
    from src.assessment.narrative import assess
    from src.data_pipeline import load_datasets
    from src.kpi import KPIEngine
    d = load_datasets()
    kpis = KPIEngine(d["orders"], d["items"], d["reviews"]).compute()
    frame = build_order_frame(d["orders"], d["items"], d["reviews"], d["customers"])
    drivers = analyse(frame, d["items"], n_boot=1000)
    c = kpis["gmv"].comparison
    return {"kpis": kpis, "assessment": assess(kpis, drivers, lateness_summary(frame, d["items"], c.current_period, c.previous_period))}


def md(at):
    return [m.value for m in at.markdown]


def index(values, needle, exclude_style=True):
    return next(i for i, v in enumerate(values) if needle in v and not (exclude_style and "<style>" in v))


@pytest.mark.needs_data
def test_page_section_order(page):
    assert not page.exception
    v = md(page)
    banner = index(v, 'class="health ')
    first_kpi = index(v, 'class="kpi"')
    top5 = index(v, "What impacts your business the most?")
    charts = index(v, "Monthly sales (GMV) and orders")
    sat_chart = index(v, "Customer satisfaction by month")
    insights = index(v, '<div class="sec-title">Business insights')
    actions = index(v, '<div class="sec-title">Recommended actions')
    components = index(v, '<div class="sec-title">Business components')
    assert banner < first_kpi < top5 < charts < sat_chart < insights < actions < components


@pytest.mark.needs_data
def test_health_banner_matches_the_backend(page, backend):
    h = backend["assessment"]["health"]
    banner = md(page)[index(md(page), 'class="health ')]
    text = re.sub(r"<[^>]+>", " ", banner)
    assert h["label"] in text and f"Sales trend: {h['trend']}" in text and h["main_concern"]["change_text"] in text
    assert h["label"] == "Needs Attention"
    assert any(e.label == "Why this label?" for e in page.expander)


@pytest.mark.needs_data
def test_cards_show_year_over_year_and_the_net_figure_moved_to_the_caption(page, backend):
    cards = [m for m in md(page) if 'class="kpi"' in m]
    assert len(cards) == 6 and all("vs same months last year" in c for c in cards)
    gmv = next(c for c in cards if "Total sales (GMV)" in c)
    assert "+73.8% vs same months last year" in gmv and "after cancellations" not in gmv
    net = backend["kpis"]["gmv"].secondary["net_gmv"]
    assert any(f"R$ {net / 1e6:.2f}M" in c.value for c in page.caption)


@pytest.mark.needs_data
def test_insights_and_actions_match_the_backend(page, backend):
    a = backend["assessment"]
    ins = [m for m in md(page) if m.startswith('<div class="ins ')]
    act = [m for m in md(page) if m.startswith('<div class="act">')]
    assert len(ins) == len(a["insights"]) and len(act) == len(a["actions"])
    for card, i in zip(ins, a["insights"]):
        text = re.sub(r"<[^>]+>", " ", card).replace("&amp;", "&").replace("&#36;", "$")
        assert i["title"] in text and i["kind"] in card
    statuses = [re.search(r'class="status [a-z]*">([^<]+)<', c).group(1) for c in act]
    assert statuses == [x["status"] for x in a["actions"]] == sorted(statuses, key=ACTION_ORDER.index)
    assert not page.exception

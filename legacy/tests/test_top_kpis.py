"""Tests for the Overview 'What impacts your business the most?' section."""
import copy
import re
from types import SimpleNamespace as NS

import pytest
from streamlit.testing.v1 import AppTest

from src.analysis.ranking import NO_EFFECT, headline
from legacy.dashboard.top_kpis import LENSES, card_html


def card(**kw):
    base = {"rank": 1, "name": "Order volume", "current_value": "99,092 orders", "impact_level": "High",
            "direction": "Moves with net sales", "explanation": "Text.", "related_kpis": ["Net sales (GMV)"],
            "affected_components": ["Order & Sales Management"], "recommended_action": "Act.",
            "evidence": "Empirically validated", "measure": {"quantity": "q", "estimate": 1.0, "ci": [0.9, 1.1], "n": 5}}
    return {**base, **kw}


# ------------------------------------------------------------------ cards
def test_card_contains_every_required_field():
    h = card_html(card())
    for part in ('class="drv-rank">1<', "Order volume", "impact hi", "High", "99,092 orders", "Moves with net sales",
                 "Related KPIs", "Net sales (GMV)", "Business components", "Order &amp; Sales Management"):
        assert part in h, part


def test_card_escapes_text_and_maps_impact_classes():
    h = card_html(card(name="<script>alert(1)</script>", explanation="a < b & c", impact_level=NO_EFFECT))
    assert "<script>" not in h and "&lt;script&gt;" in h and "a &lt; b &amp; c" in h
    assert "impact no" in h
    assert "none measured" in card_html(card(related_kpis=[]))
    for level, css in (("Medium", "md"), ("Low", "lo")):
        assert f"impact {css}" in card_html(card(impact_level=level))


# --------------------------------------------------------------- headline
def fake(distinguishable=False, diff=-0.01, top_level="High", split=True):
    results = {
        "decomposition": {"orders_split": {"new": {"share": 0.98}} if split else None},
        "satisfaction": {"buckets": [{"bucket": "On time", "mean_score": 4.3},
                                     {"bucket": "More than 7 days late", "mean_score": 1.7}]},
        "repeat": {"follow_up_days": 180, "low_vs_high_score": {"distinguishable": distinguishable, "diff": diff}},
    }
    ranking = {"overall": [NS(name="Order volume", key="orders", impact_level=top_level, measure={"estimate": 1.06})],
               "satisfaction": [NS(name="Delivery time")]}
    return results, ranking


def test_headline_uses_computed_numbers():
    lines = headline(*fake())
    assert len(lines) == 3
    assert "106%" in lines[0] and "98%" in lines[0] and "first-time customers" in lines[0]
    assert "Delivery time" in lines[1] and "1.7" in lines[1] and "4.3" in lines[1]
    assert lines[2].startswith("No link was found")


def test_headline_branches_follow_the_data():
    lines = headline(*fake(distinguishable=True, diff=-0.012))
    assert "1.2 percentage points less often" in lines[2] and "No link" not in lines[2]
    assert "more often" in headline(*fake(distinguishable=True, diff=0.02))[2]
    assert headline(*fake(top_level=NO_EFFECT))[0].startswith("No single KPI")
    assert "first-time" not in headline(*fake(split=False))[0]


# --------------------------------------------------------------- the page
def _page():
    from legacy.dashboard.overview_page import render_overview
    from legacy.dashboard.theme import apply_theme
    from src.data_pipeline import load_datasets
    apply_theme()
    render_overview(load_datasets())


@pytest.fixture(scope="module")
def page():
    return AppTest.from_function(_page, default_timeout=240).run()


def cards_of(at):
    return [m.value for m in at.markdown if 'class="drv"' in m.value]


@pytest.mark.needs_data
def test_page_renders_section_below_kpi_cards_and_above_charts(page):
    assert not page.exception
    md = [m.value for m in page.markdown]
    last_kpi = max(i for i, v in enumerate(md) if 'class="kpi"' in v)
    title = next(i for i, v in enumerate(md) if "What impacts your business the most?" in v and "sec-title" in v and "<style>" not in v)
    first_chart = next(i for i, v in enumerate(md) if "Monthly sales (GMV) and orders" in v and "<style>" not in v)
    assert last_kpi < title < first_chart


@pytest.mark.needs_data
def test_page_shows_five_cards_per_lens_and_toggle_switches(page):
    assert len(cards_of(page)) == 5 and "Order volume" in cards_of(page)[0]
    assert len(page.expander) >= 5
    radio = page.radio(key="drv_lens")
    assert list(radio.options) == list(LENSES) and radio.value == "What moves net sales"
    radio.set_value("What moves customer satisfaction").run()
    assert not page.exception and len(cards_of(page)) == 5 and "Delivery time" in cards_of(page)[0]
    page.radio(key="drv_lens").set_value("What moves net sales").run()
    assert "Order volume" in cards_of(page)[0]


@pytest.mark.needs_data
def test_page_numbers_come_from_the_backend(page):
    from src.analysis.drivers import build_order_frame
    from src.analysis.ranking import analyse
    from src.data_pipeline import load_datasets
    d = load_datasets()
    out = analyse(build_order_frame(d["orders"], d["items"], d["reviews"], d["customers"]), d["items"], n_boot=1000)
    page.radio(key="drv_lens").set_value("What moves net sales").run()
    shown = cards_of(page)
    for r, html in zip(out["rankings"]["overall"], shown):
        assert f'class="drv-rank">{r["rank"]}<' in html and r["name"] in html and r["impact_level"] in html
    text = " ".join(m.value for m in page.markdown if "drv-headline" in m.value and "<style>" not in m.value)
    for line in out["headline"]:
        assert line.replace("$", "&#36;") in text or line in text
    assert any(c.value.startswith("Impact shows how much") for c in page.caption)

"""
Plain-language layer: sentences that quote numbers are checked by hand, then every KPI, label and factor on the
real pages is checked to have an explanation (a page must never show a term the owner cannot look up).
"""
import json

import pytest

from src.api.plain import EXPLAIN, GLOSSARY, KPI_PLAIN, guide, measure_plain
from src.api.schemas import Components, Overview, Performance


def m(q, est, lo, hi, n):
    return {"quantity": q, "estimate": est, "ci": [lo, hi], "n": n}


# ------------------------------------------------------------ hand-computed sentences
def test_sales_share_with_a_clear_effect_quotes_the_share_and_range():
    s = measure_plain("Order volume", m("share of month-to-month variance in net GMV", 1.0625, 0.92, 1.1425, 19))
    assert s == "Over 19 months, nearly all of the ups and downs in net sales line up with order volume."
    s = measure_plain("Order volume", m("share of month-to-month variance in net GMV", 0.62, 0.40, 1.1, 19))
    assert s == ("Over 19 months, about 62% of the ups and downs in net sales line up with order volume. "
                 "The real figure is probably between 40% and 100%.")


def test_sales_share_that_could_be_zero_says_no_clear_link_with_signed_figures():
    s = measure_plain("Average order value", m("share of month-to-month variance in net GMV", -0.0507, -0.127, 0.0796, 19))
    assert s == ("Over 19 months, no clear link was found between average order value and the ups and downs in net sales. "
                 "The measured figure (-5%) could easily be zero (likely range -13% to +8%).")


def test_repeat_rate_gap_is_in_percentage_points_and_says_when_it_is_indistinguishable():
    s = measure_plain("On-time delivery", m("difference in 180-day repeat rate", -0.0042, -0.0101, 0.0015, 56123))
    assert s == ("Comparing 56,123 customers by on-time delivery, the difference in how many came back within 180 days was -0.42 percentage points "
                 "(likely range -1.01 to +0.15). That is too small to tell apart from no difference.")
    r = measure_plain("On-time delivery", m("difference in 180-day repeat rate", 0.02, 0.01, 0.03, 1000))
    assert r.endswith("which is a real difference.") and "+2.00 percentage points" in r


def test_review_score_link_gives_direction_strength_and_the_scale():
    s = measure_plain("Delivery time", m("standardised effect on review score", -0.294, -0.30, -0.28, 95560))
    assert s == ("Across 95,560 orders, more delivery time goes with lower review scores. The link strength is 0.29, "
                 "where 0 is no link and 1 is a very strong one (likely range -0.30 to -0.28).")
    up = measure_plain("Order value", m("standardised effect on review score", 0.028, 0.02, 0.04, 10))
    assert "goes with higher review scores" in up
    none = measure_plain("Order value", m("standardised effect on review score", 0.01, -0.02, 0.04, 10))
    assert none.startswith("Across 10 orders, no clear link was found between order value and review scores")


def test_an_interval_that_just_touches_zero_counts_as_no_clear_effect():
    assert "no clear link" in measure_plain("X", m("standardised effect on review score", 0.05, 0.0, 0.1, 5))


def test_an_unknown_quantity_gives_nothing_rather_than_a_guess():
    assert measure_plain("X", m("something new", 1, 0, 2, 3)) is None


def test_guides_have_an_intro_glossary_and_the_shared_label_explanations():
    for page in ("overview", "performance", "components"):
        g = guide(page)
        assert g["intro"] and g["glossary"] == GLOSSARY[page] and g["explain"] is EXPLAIN
        assert all(x["term"] and x["meaning"] for x in g["glossary"])
        assert any("Percentage points" in x["term"] for x in g["glossary"])
    assert guide("overview")["intro"] != guide("components")["intro"]


def test_the_four_evidence_labels_are_each_explained_in_plain_words():
    for lab in ("Empirically validated", "Model-based estimate", "Assumption-based simulation", "Insufficient evidence"):
        assert len(EXPLAIN[lab]) > 40


def test_no_explanation_uses_the_statistical_words_it_exists_to_replace():
    banned = ("variance", "standardised", "confidence interval", "bootstrap", "regression", "coefficient", "p-value")
    for text in list(KPI_PLAIN.values()) + list(EXPLAIN.values()):
        assert not any(b in text.lower() for b in banned), text


# ------------------------------------------------------------ real data
@pytest.fixture(scope="module")
def real():
    from src.api.components import build_components_payload
    from src.api.overview import build_overview_payload
    from src.api.performance import build_performance_payload
    from src.data_pipeline import load_datasets
    d = load_datasets()
    return {"overview": build_overview_payload(d, "x"), "performance": build_performance_payload(d, "x"),
            "components": build_components_payload(d, "x")}


@pytest.mark.needs_data
def test_every_kpi_on_every_page_has_its_plain_sentence_and_no_entry_is_unused(real):
    ov = {k["key"]: k["plain"] for k in real["overview"]["kpis"]}
    pf = {k["key"]: k["plain"] for sec in ("sales_customers", "orders_operations") for k in real["performance"][sec]["kpis"]}
    comp = {k["key"]: k["plain"] for c in real["components"]["components"] for k in c["kpis"]}
    for d in (ov, pf, comp):
        assert d and all(v for v in d.values())
        assert all(KPI_PLAIN[k] == v for k, v in d.items())
    assert set(KPI_PLAIN) == set(comp)           # the Components page carries every KPI, so nothing in the table is dead


@pytest.mark.needs_data
def test_every_ranked_factor_has_a_sentence_built_from_its_own_numbers(real):
    for lens in real["overview"]["top_kpis"]["lenses"].values():
        for r in lens:
            assert r["measure_plain"], r["name"]
            assert f"{r['measure']['n']:,}" in r["measure_plain"] or f"{r['measure']['n']} months" in r["measure_plain"]
            assert r["name"].lower() in r["measure_plain"].lower()


@pytest.mark.needs_data
def test_every_label_the_pages_show_can_be_looked_up(real):
    ov, pf, cp = real["overview"], real["performance"], real["components"]
    labels = {ov["assessment"]["health"]["label"]}
    labels |= {k["evidence"] for k in ov["kpis"]} | {r["evidence"] for lens in ov["top_kpis"]["lenses"].values() for r in lens}
    labels |= {r["impact_level"] for lens in ov["top_kpis"]["lenses"].values() for r in lens}
    labels |= {a["status"] for a in ov["assessment"]["actions"]} | {a["evidence"] for a in ov["assessment"]["actions"]}
    labels |= {k["availability"] for sec in ("sales_customers", "orders_operations") for k in pf[sec]["kpis"]}
    labels |= {k["availability"] for c in cp["components"] for k in c["kpis"]}
    labels |= {n["availability"] for c in cp["components"] for n in c["not_measured"]}
    labels |= {l["kind_label"] for r in cp["relationships"] for l in r["links"]}
    assert not {x for x in labels if x not in EXPLAIN}, sorted(x for x in labels if x not in EXPLAIN)
    for kind in ("Deteriorating", "Needs attention", "Improving", "Structural"):
        assert kind in EXPLAIN
    assert all(x for x in (EXPLAIN[v] for v in labels))


@pytest.mark.needs_data
def test_each_page_carries_its_own_guide_and_still_meets_its_contract(real):
    for page, model in (("overview", Overview), ("performance", Performance), ("components", Components)):
        p = real[page]
        model.model_validate(p)
        json.loads(json.dumps(p, allow_nan=False))
        assert p["guide"] == guide(page)


def test_the_wording_version_is_part_of_the_cache_fingerprint_so_old_cached_pages_are_rebuilt(tmp_path):
    from src.api.app import VERSIONS
    from src.api.plain import PLAIN_VERSION
    from src.api.service import dataset_fingerprint
    from src.data_governance import schema as sc
    assert VERSIONS["plain"] == PLAIN_VERSION
    for fname in sc.FILES.values():
        (tmp_path / fname).write_text("x")
    assert dataset_fingerprint(tmp_path, VERSIONS) != dataset_fingerprint(tmp_path, {**VERSIONS, "plain": "plain-0.9"})

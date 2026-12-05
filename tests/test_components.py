"""
Business Components: the regrouping is checked on hand-built inputs with known answers, then (real data)
against the Overview and Performance payloads and the dependency graph it must be a faithful re-grouping of.
"""
import json
import threading
import warnings

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from src.analysis.dependency import NODES
from src.api.app import create_app
from src.api.components import COMPONENTS, NOT_MEASURED, OVERVIEW_KPIS, PERFORMANCE_KPIS, assemble
from src.api.schemas import Components
from src.api.service import OverviewService
from src.data_governance.metrics_catalog import METRICS

warnings.filterwarnings("ignore", category=DeprecationWarning)
CATALOG = {m.name: m for m in METRICS}


# ------------------------------------------------------------------ hand-built inputs
def cmp(valid=True, text="+5.0%", direction="good"):
    return {"valid": valid, "change_text": text, "direction": direction}      # text kept even when invalid: the API must not show it


def ov_kpi(key, text, valid=True):
    return {"key": key, "name": f"N-{key}", "value_text": text, "definition": f"def-{key}", "limitation": f"lim-{key}",
            "evidence": "Empirically validated", "sample_size": 10, "plain": f"plain-{key}", "vs_previous": cmp(valid)}


def pf_kpi(key, text):
    return {"key": key, "name": f"N-{key}", "value": 1.0, "value_text": text, "availability": "Calculated from available fields",
            "definition": f"def-{key}", "limitation": f"lim-{key}", "sample_size": 7, "evidence": "Empirically validated", "plain": f"plain-{key}"}


def insight(i, kind, component):
    return {"id": i, "kind": kind, "kpi": "orders", "title": f"T-{i}", "summary": f"S-{i}", "happened": f"H-{i}", "matters": "m", "component": component,
            "investigate": "i", "evidence": "Empirically validated", "matters_evidence": "x"}


def edge(cause, effect, kind="association", sign=-1):
    return {"cause": cause, "effect": effect, "kind": kind, "sign": sign, "evidence": "Model-based estimate",
            "summary": f"{cause}->{effect}", "effect_id": None, "strength": 3}


def inputs(**over):
    overview = {"meta": {"window": {"start": "2017-01", "end": "2018-08"}},
                "kpis": [ov_kpi(k, f"v-{k}") for k in OVERVIEW_KPIS],
                "assessment": {"insights": [insight("a", "deteriorating", "Order & Sales Management"),
                                            insight("b", "structural", "Customer Management"),
                                            insight("c", "attention", "Order & Sales Management")]}}
    performance = {
        "sales_customers": {"kpis": [pf_kpi(k, f"v-{k}") for k, c in PERFORMANCE_KPIS.items() if c == "Customer Management"],
                            "category": {"top5_share": 0.4, "uncategorised_share": 0.01, "named_categories": 73},
                            "sellers": {"largest_share": 0.02, "top_fraction": 0.1, "top_fraction_share": 0.7, "count": 3000}},
        "orders_operations": {"kpis": [pf_kpi(k, f"v-{k}") for k, c in PERFORMANCE_KPIS.items() if c != "Customer Management"],
                              "sellers": {"median_late_rate": 0.05, "late_days": 3.0, "eligible": 600},
                              "payments": {"orders_with_payment": 99000, "methods": [{"type": "credit_card", "share": 0.78, "value": 1, "payments": 1}]}}}
    graph = {"nodes": {k: dict(zip(("label", "role", "controllable", "component"), v)) for k, v in NODES.items()},
             "edges": [edge("late_days", "satisfaction"),                 # same component: must not appear
                       edge("late_days", "repeat_purchase"),              # Delivery -> Customer
                       edge("satisfaction", "repeat_purchase", "association_ns", 0),   # Delivery -> Customer
                       edge("repeat_orders", "orders", "identity", 1),    # Customer -> Order & Sales
                       edge("price", "orders", "untestable", 0)]}         # Product -> Order & Sales
    out = {"overview": overview, "performance": performance, "graph": graph}
    out.update(over)
    return out


def built(**over):
    i = inputs(**over)
    return assemble(i["overview"], i["performance"], i["graph"], "fp")


def comp(payload, name):
    return next(c for c in payload["components"] if c["name"] == name)


# ------------------------------------------------------------------ regrouping
def test_six_components_in_the_agreed_order_and_the_payload_meets_the_contract():
    p = built()
    assert [c["name"] for c in p["components"]] == list(COMPONENTS)
    assert len(p["components"]) == 6
    Components.model_validate(p)


def test_every_kpi_lands_in_exactly_one_component_with_its_own_numbers():
    p = built()
    keys = [k["key"] for c in p["components"] for k in c["kpis"]]
    assert len(keys) == len(set(keys))
    assert {k["key"] for c in p["components"] for k in c["kpis"]} >= set(OVERVIEW_KPIS) | set(PERFORMANCE_KPIS)
    for key, (name, _) in OVERVIEW_KPIS.items():
        k = next(k for k in comp(p, name)["kpis"] if k["key"] == key)
        assert k["value_text"] == f"v-{key}" and k["change_text"] == "+5.0%" and k["direction"] == "good"
    for key, name in PERFORMANCE_KPIS.items():
        k = next(k for k in comp(p, name)["kpis"] if k["key"] == key)
        assert k["value_text"] == f"v-{key}" and k["change_text"] is None and k["direction"] is None


def test_kpis_are_placed_where_the_business_expects_them():
    """Written out by hand, not read from the module's own mapping."""
    p = built()
    placed = {c["name"]: [k["key"] for k in c["kpis"]] for c in p["components"]}
    assert placed == {
        "Customer Management": ["repeat_180", "sales_per_customer", "orders_per_customer"],
        "Product Management": ["top5_category_share", "uncategorised_share"],
        "Seller Management": ["largest_seller_share", "top_seller_group_share", "seller_late_median"],
        "Order & Sales Management": ["gmv", "orders", "aov", "cancellation_rate"],
        "Payment & Revenue Management": ["freight_ratio", "top_payment_share"],
        "Delivery & Customer Experience": ["on_time_rate", "satisfaction", "delivery_mean", "delivery_median", "delivery_p90", "late_3d"],
    }


def test_overview_kpi_availability_comes_from_the_catalogue():
    p = built()
    for key, (name, cat) in OVERVIEW_KPIS.items():
        k = next(k for k in comp(p, name)["kpis"] if k["key"] == key)
        assert k["availability"] == CATALOG[cat].availability.value


def test_an_invalid_comparison_shows_no_change_rather_than_a_made_up_one():
    i = inputs()
    i["overview"]["kpis"][0] = ov_kpi("gmv", "v-gmv", valid=False)
    p = assemble(i["overview"], i["performance"], i["graph"], "fp")
    k = next(k for k in comp(p, "Order & Sales Management")["kpis"] if k["key"] == "gmv")
    assert k["change_text"] is None and k["direction"] is None


def test_product_seller_and_payment_kpis_are_the_performance_blocks_values():
    p = built()
    prod = {k["key"]: k["value_text"] for k in comp(p, "Product Management")["kpis"]}
    assert prod == {"top5_category_share": "40.0%", "uncategorised_share": "1.0%"}
    sel = {k["key"]: k["value_text"] for k in comp(p, "Seller Management")["kpis"]}
    assert sel == {"largest_seller_share": "2.0%", "top_seller_group_share": "70.0%", "seller_late_median": "5.0%"}
    top = next(k for k in comp(p, "Payment & Revenue Management")["kpis"] if k["key"] == "top_payment_share")
    assert top["value_text"] == "78.0%" and "credit card" in top["name"]
    assert next(k for k in comp(p, "Seller Management")["kpis"] if k["key"] == "top_seller_group_share")["name"].startswith("Top 10%")


def test_a_missing_seller_late_rate_is_left_out_not_filled_in():
    i = inputs()
    i["performance"]["orders_operations"]["sellers"]["median_late_rate"] = None
    p = assemble(i["overview"], i["performance"], i["graph"], "fp")
    assert "seller_late_median" not in {k["key"] for k in comp(p, "Seller Management")["kpis"]}


def test_not_measured_items_are_catalogue_entries_with_their_own_limitation():
    p = built()
    assert [n["name"] for n in comp(p, "Customer Management")["not_measured"]] == NOT_MEASURED["Customer Management"]
    for c in p["components"]:
        for n in c["not_measured"]:
            assert n["availability"] == CATALOG[n["name"]].availability.value and n["limitation"] == CATALOG[n["name"]].limitation
    assert comp(p, "Delivery & Customer Experience")["not_measured"] == []
    assert all(CATALOG[n].availability.value in ("Unavailable", "Proxy-based", "Requires additional assumptions")
               for names in NOT_MEASURED.values() for n in names)


def test_issues_go_to_the_component_the_insight_names_and_nowhere_else():
    p = built()
    assert [i["id"] for i in comp(p, "Order & Sales Management")["issues"]] == ["a", "c"]
    assert [i["id"] for i in comp(p, "Customer Management")["issues"]] == ["b"]
    assert sum(len(c["issues"]) for c in p["components"]) == 3
    assert comp(p, "Product Management")["issues"] == []
    assert comp(p, "Customer Management")["issues"][0]["happened"] == "H-b"


# ------------------------------------------------------------------ relationships
def test_only_edges_between_different_components_appear_grouped_by_direction():
    p = built()
    pairs = [(r["from_component"], r["to_component"], len(r["links"])) for r in p["relationships"]]
    assert pairs == [("Customer Management", "Order & Sales Management", 1),
                     ("Product Management", "Order & Sales Management", 1),
                     ("Delivery & Customer Experience", "Customer Management", 2)]
    assert sum(len(r["links"]) for r in p["relationships"]) == 4          # the within-component edge is excluded


def test_relationship_links_carry_their_evidence_class_direction_and_wording():
    p = built()
    r = next(r for r in p["relationships"] if r["from_component"] == "Delivery & Customer Experience")
    first, second = r["links"]
    assert (first["cause"], first["effect"], first["kind"], first["direction"]) == ("Late delivery", "Repeat purchase", "association", "negative")
    assert first["kind_label"] == "Association in observed history" and first["summary"] == "late_days->repeat_purchase"
    assert (second["kind"], second["direction"], second["kind_label"]) == ("association_ns", "none", "No measurable effect")
    ident = next(r for r in p["relationships"] if r["from_component"] == "Customer Management")["links"][0]
    assert (ident["kind"], ident["direction"], ident["kind_label"]) == ("identity", "positive", "Identity (true by definition)")
    unt = next(r for r in p["relationships"] if r["from_component"] == "Product Management")["links"][0]
    assert unt["kind"] == "untestable" and unt["kind_label"] == "Not testable with this data"


def test_each_component_lists_who_it_influences_and_who_influences_it():
    p = built()
    assert comp(p, "Customer Management")["influences"] == ["Order & Sales Management"]
    assert comp(p, "Customer Management")["influenced_by"] == ["Delivery & Customer Experience"]
    assert comp(p, "Order & Sales Management")["influenced_by"] == ["Customer Management", "Product Management"]
    assert comp(p, "Seller Management")["influences"] == [] and comp(p, "Seller Management")["influenced_by"] == []


def test_the_payload_states_that_relationships_are_not_causes_and_there_is_no_health_score():
    p = built()
    assert "not proven causes" in p["note"] and "no health score" in p["note"]
    assert not any("health" in k or "status" in k for c in p["components"] for k in c)


def test_models_are_strict():
    p = built()
    with pytest.raises(ValidationError):
        Components.model_validate({**p, "unexpected": 1})
    bad = json.loads(json.dumps(p))
    bad["components"][0]["kpis"][0]["surprise"] = 1
    with pytest.raises(ValidationError):
        Components.model_validate(bad)


# ------------------------------------------------------------------ endpoint
def fake():
    return {"meta": {"generated_at": "2026-01-01T00:00:00+00:00"}, "marker": 1}


def svc(build=None):
    return OverviewService(build or (lambda fp: fake()), lambda: "fp1", None)


def test_endpoint_lifecycle_failure_and_unconfigured():
    gate = threading.Event()
    comps = svc(lambda fp: (gate.wait(5), fake())[1])
    with TestClient(create_app(svc(), cors_origins=[], components_service=comps)) as c:
        r = c.get("/api/components")
        assert r.status_code == 503 and r.json()["state"] == "preparing"
        gate.set(); assert comps.wait(5)

    def boom(fp):
        raise ValueError("graph failed")
    bad = svc(boom)
    with TestClient(create_app(svc(), cors_origins=[], components_service=bad)) as c:
        assert bad.wait(5)
        r = c.get("/api/components")
        assert r.status_code == 500 and r.json()["detail"] == "ValueError: graph failed" and "Traceback" not in r.text

    with TestClient(create_app(svc(), cors_origins=[])) as c:
        r = c.get("/api/components")
        assert r.status_code == 500 and "not configured" in r.json()["detail"]


# ------------------------------------------------------------------ real data
@pytest.fixture(scope="module")
def real():
    from src.analysis.drivers import build_order_frame
    from src.analysis.ranking import analyse
    from src.api.components import build_components_payload
    from src.api.overview import N_BOOT, build_overview_payload
    from src.api.performance import build_performance_payload
    from src.data_pipeline import load_datasets
    d = load_datasets()
    graph = analyse(build_order_frame(d["orders"], d["items"], d["reviews"], d["customers"]), d["items"], n_boot=N_BOOT)["dependency"]
    return {"payload": build_components_payload(d, "test-fingerprint"), "overview": build_overview_payload(d, "x"),
            "performance": build_performance_payload(d, "x"), "graph": graph}


@pytest.mark.needs_data
def test_real_payload_meets_the_contract_and_is_plain_json(real):
    p = real["payload"]
    Components.model_validate(p)
    json.loads(json.dumps(p, allow_nan=False))
    assert p["meta"]["window"] == {"start": "2017-01", "end": "2018-08"} and p["meta"]["dataset_fingerprint"] == "test-fingerprint"
    assert [c["name"] for c in p["components"]] == list(COMPONENTS)


@pytest.mark.needs_data
def test_real_kpis_equal_the_overview_and_performance_payloads(real):
    got = {k["key"]: k for c in real["payload"]["components"] for k in c["kpis"]}
    for k in real["overview"]["kpis"]:
        assert got[k["key"]]["value_text"] == k["value_text"] and got[k["key"]]["sample_size"] == k["sample_size"]
        assert got[k["key"]]["change_text"] == k["vs_previous"]["change_text"]
    perf = real["performance"]
    for k in perf["sales_customers"]["kpis"] + perf["orders_operations"]["kpis"]:
        assert got[k["key"]]["value_text"] == k["value_text"] and got[k["key"]]["availability"] == k["availability"]


@pytest.mark.needs_data
def test_real_every_insight_and_every_cross_component_edge_appears_exactly_once(real):
    p = real["payload"]
    shown = sorted(i["id"] for c in p["components"] for i in c["issues"])
    assert shown == sorted(i["id"] for i in real["overview"]["assessment"]["insights"])
    nodes = real["graph"]["nodes"]
    cross = [e for e in real["graph"]["edges"] if nodes[e["cause"]]["component"] != nodes[e["effect"]]["component"]]
    assert sum(len(r["links"]) for r in p["relationships"]) == len(cross)
    for r in p["relationships"]:
        assert r["from_component"] != r["to_component"] and r["links"]
        for link in r["links"]:
            assert any(nodes[e["cause"]]["label"] == link["cause"] and nodes[e["effect"]]["label"] == link["effect"]
                       and e["kind"] == link["kind"] and e["summary"] == link["summary"] for e in cross)


@pytest.mark.needs_data
def test_real_untestable_price_and_discount_links_stay_labelled_not_testable(real):
    links = [l for r in real["payload"]["relationships"] for l in r["links"] if l["cause"] in ("Product prices", "Discounts")]
    assert links and all(l["kind"] == "untestable" and l["direction"] == "none" for l in links)


# ------------------------------------------------------------------ the component map
def test_map_nodes_follow_the_component_order_with_issue_notes_and_an_attention_flag():
    p = built()
    nodes = p["map"]["nodes"]
    assert [n["name"] for n in nodes] == list(COMPONENTS)
    assert [n["key"] for n in nodes] == ["customer", "product", "seller", "order_sales", "payment_revenue", "delivery_experience"]
    assert {n["name"]: n["note"] for n in nodes} == {
        "Customer Management": "1 issue found", "Product Management": "No issue found", "Seller Management": "No issue found",
        "Order & Sales Management": "2 issues found", "Payment & Revenue Management": "No issue found", "Delivery & Customer Experience": "No issue found"}
    # Customer has only a structural finding (not a problem); Order & Sales has a deteriorating and an attention one
    assert {n["name"]: n["attention"] for n in nodes} == {"Customer Management": False, "Product Management": False, "Seller Management": False,
                                                          "Order & Sales Management": True, "Payment & Revenue Management": False,
                                                          "Delivery & Customer Experience": False}


def test_map_edges_are_the_cross_component_pairs_drawn_with_their_strongest_link():
    edges = {(e["source"], e["target"]): e for e in built()["map"]["edges"]}
    assert set(edges) == {("delivery_experience", "customer"), ("customer", "order_sales"), ("product", "order_sales")}
    d = edges[("delivery_experience", "customer")]            # an association and a 'no measurable effect' link: the association wins
    assert (d["kind"], d["count"], d["kind_label"]) == ("association", 2, "Association in observed history")
    assert (edges[("customer", "order_sales")]["kind"], edges[("customer", "order_sales")]["count"]) == ("identity", 1)
    assert (edges[("product", "order_sales")]["kind"], edges[("product", "order_sales")]["kind_label"]) == ("untestable", "Not testable with this data")


@pytest.mark.parametrize("kinds, expected", [
    (["association_ns", "assumption", "untestable", "association", "identity"], "identity"),
    (["association_ns", "assumption", "untestable", "association"], "association"),
    (["association_ns", "assumption", "untestable"], "untestable"),
    (["association_ns", "assumption"], "assumption"),
    (["association_ns"], "association_ns"),
])
def test_when_two_parts_share_several_links_the_map_shows_the_strongest_in_a_fixed_order(kinds, expected):
    graph = inputs()["graph"]
    graph["edges"] = [edge("late_days", "repeat_purchase", k) for k in kinds]
    e = built(graph=graph)["map"]["edges"]
    assert len(e) == 1 and e[0]["kind"] == expected and e[0]["count"] == len(kinds)


def test_map_legend_lists_only_the_kinds_drawn_strongest_first_with_the_shared_explanations():
    from src.api.plain import EXPLAIN
    legend = built()["map"]["legend"]
    assert [x["kind"] for x in legend] == ["identity", "association", "untestable"]       # 'no measurable effect' lost to the association
    assert all(x["meaning"] == EXPLAIN[x["label"]] for x in legend)


def test_map_caption_names_the_most_connected_parts_and_says_how_to_read_the_arrows():
    cap = built()["map"]["caption"]
    assert cap.startswith("Each arrow points from the part that influences to the part that is influenced.")
    assert " Customer Management and Order & Sales Management are joined to the most other parts (2)." in cap
    assert cap.endswith(" Seller Management and Payment & Revenue Management have no measured link to another part.")
    graph = inputs()["graph"]
    graph["edges"] = [edge("price", "orders", "untestable", 0)]
    one = built(graph=graph)["map"]["caption"]
    assert " Product Management and Order & Sales Management are joined to the most other parts (1)." in one
    assert one.endswith(" Customer Management, Seller Management, Payment & Revenue Management and Delivery & Customer Experience have no measured link to another part.")
    graph["edges"] = [edge("price", "orders", "untestable", 0), edge("repeat_orders", "orders", "identity", 1)]
    two = built(graph=graph)["map"]["caption"]
    assert " Order & Sales Management is joined to the most other parts (2)." in two
    assert two.endswith(" Seller Management, Payment & Revenue Management and Delivery & Customer Experience have no measured link to another part.")
    graph["edges"] = [edge("price", "orders", "untestable", 0), edge("late_days", "repeat_purchase")]
    assert built(graph=graph)["map"]["caption"].endswith(" Seller Management and Payment & Revenue Management have no measured link to another part.")


def test_map_with_no_cross_component_links_is_empty_but_valid():
    graph = inputs()["graph"]
    graph["edges"] = [edge("late_days", "satisfaction")]
    p = built(graph=graph)
    assert p["map"]["edges"] == [] and p["map"]["legend"] == [] and "joined to the most" not in p["map"]["caption"]
    assert p["map"]["caption"].endswith(" No part has a measured link to another part.")
    Components.model_validate(p)


@pytest.mark.needs_data
def test_real_map_matches_the_relationship_table_pair_for_pair(real):
    p = real["payload"]
    key = {c["name"]: c["key"] for c in p["components"]}
    assert {(e["source"], e["target"]): e["count"] for e in p["map"]["edges"]} == {
        (key[r["from_component"]], key[r["to_component"]]): len(r["links"]) for r in p["relationships"]}
    assert [n["key"] for n in p["map"]["nodes"]] == [c["key"] for c in p["components"]]

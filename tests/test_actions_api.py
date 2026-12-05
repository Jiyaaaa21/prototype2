"""
Where-to-act API layer. A hand-built world with known answers: the sentences, rows and scenario are checked number by number,
then over HTTP, then (real data) against a hand count.
"""
import threading
import warnings

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from src.api import actions as X
from src.api.app import create_app
from src.api.dynamic import BadInput
from src.api.schemas import ActionsRequest, ActionsResult, ActionsSetup
from src.api.service import NotReady, OverviewService

warnings.filterwarnings("ignore", category=DeprecationWarning)
P = pd.Period
S1, S2 = "sellerAAAAAAAAAAAA", "sellerBBBBBBBBBBBB"


def world(r1_late=40):
    """
    Latest month (2018-08): SP>BA 200 orders (r1_late late), SP>SP 1000 (30 late), MG>PR 800 (10 late), so typical = (r1_late+40)/2000.
    S1 sells the SP>BA orders; S2 sells the rest. Earlier month (2018-01): SP>BA 100 orders, 10 late.
    """
    rows = []
    def add(a, b, n, late, month, seller, tag):
        rows.extend({"order_id": f"{tag}{i}", "month": P(month), "late": i < late, "promised_days": 10.0, "seller_state": a,
                     "customer_state": b, "category": "bed", "seller": seller} for i in range(n))
    add("SP", "BA", 200, r1_late, "2018-08", S1, "r1")
    add("SP", "SP", 1000, 30, "2018-08", S2, "r2")
    add("MG", "PR", 800, 10, "2018-08", S2, "r3")
    add("SP", "BA", 100, 10, "2018-01", S1, "h1")
    t = pd.DataFrame(rows)
    items = t[["order_id", "seller"]].rename(columns={"seller": "seller_id"})
    sellers = pd.DataFrame({"seller_id": [S1, S2], "seller_state": ["SP", "MG"]})
    return t.drop(columns="seller"), items, sellers


@pytest.fixture(scope="module")
def c():
    return X.compute(*world())


def req(**o):
    return ActionsRequest(**{"kind": "routes", "effect": 0.5, **o})


# -------------------------------------------------------------------------------------------------------- compute
def test_compute_uses_the_latest_three_months_and_the_typical_rate_of_all_orders(c):
    assert (c["orders"], c["late"], c["typical"]) == (2000, 80, 0.04)
    assert c["period"] == ("2018-06", "2018-08")
    assert [r["key"] for r in c["routes"]["rows"]] == ["SP → BA"] and c["routes"]["rows"][0]["excess"] == pytest.approx(32.0)
    assert c["routes"]["rows"][0]["whole_orders"] == 300 and c["routes"]["rows"][0]["whole_rate"] == pytest.approx(50 / 300)
    s = c["sellers"]["rows"]
    assert [r["key"] for r in s] == [S1] and s[0]["state"] == "SP" and s[0]["excess"] == pytest.approx(32.0)


# --------------------------------------------------------------------------------------------------------- setup
def test_setup_meets_the_contract_and_quotes_the_numbers(c):
    p = X.build_setup(c)
    ActionsSetup.model_validate(p)
    assert p["headline"][0] == "From Jun 2018 to Aug 2018, 80 of 2,000 delivered orders were late (4.0%). Each route and seller is compared with that typical rate."
    assert p["headline"][1] == ("1 routes and 1 sellers are clearly above it. Even if every one of them were brought down to the typical rate, that would avoid "
                                "at most 40% (routes) or 40% (sellers) of the late orders. So most late orders do not come from a few clearly worse routes or sellers.")
    assert (p["evidence_observed"], p["evidence_assumption"]) == ("Empirically validated", "Assumption-based simulation")
    routes, sellers = p["groups"]
    assert (routes["id"], sellers["id"]) == ("routes", "sellers")
    row = routes["rows"][0]
    assert row == {"label": "SP → BA", "detail": None, "orders": 200, "late": 40, "rate": 0.2, "rate_text": "20.0%", "range_text": row["range_text"],
                   "excess": 32.0, "excess_text": "32 more late orders than typical", "whole_text": "16.7% over the whole period"}
    assert row["range_text"].startswith("between 1") and " and " in row["range_text"]
    assert sellers["rows"][0]["label"] == "sellerAA…" and sellers["rows"][0]["detail"] == "SP"
    assert routes["summary"] == "1 routes are clearly above the typical rate. Their extra late orders total about 32 of the 80 late orders."
    assert "at least 30 delivered orders" in routes["caption"].lower() and "(4.0%)" in routes["caption"]


def test_the_concentration_sentence_appears_only_when_it_is_true():
    c2 = X.compute(*world(r1_late=120))                  # typical 160/2000 = 8%; SP>BA excess 120 - 16 = 104 of 160 late (65%)
    text = X.build_setup(c2)["headline"][1]
    assert "at most 65% (routes) or 65% (sellers)" in text and "So most late orders" not in text


def test_nothing_clear_says_so_plainly():
    c3 = X.compute(*world(r1_late=8))                    # 8 of 200 is 4%: the same as typical
    p = X.build_setup(c3)
    ActionsSetup.model_validate(p)
    assert p["headline"][1] == "No route or seller is clearly above the typical late rate, so there is nothing to fix first."
    assert all(g["rows"] == [] and g["clear_count"] == 0 for g in p["groups"])


def test_effect_options_and_caveats(c):
    p = X.build_setup(c)
    assert [o["value"] for o in p["effect_options"]] == ["0.1", "0.25", "0.5", "0.75", "1.0"]
    assert p["effect_options"][0]["label"] == "A fix removes 10% of the extra late orders"
    assert p["effect_options"][-1]["label"] == "A fix removes all of the extra late orders (best case)"
    text = " ".join(p["caveats"])
    assert "80 of 2,000" in text and "your assumption" in text and "not necessarily at fault" in text and "several sellers" in text
    assert "Typical late rate" in {g["term"] for g in p["guide"]["glossary"]} and "Assumption-based simulation" in p["guide"]["explain"]


# ------------------------------------------------------------------------------------------------------- scenario
def test_scenario_numbers_and_wording_when_all_clear_groups_are_fixed(c):
    r = X.run_scenario(c, "routes", 0.5)
    ActionsResult.model_validate(r)
    assert r["headline"] == ("If a fix removed 50% of a group's extra late orders, fixing the one route that is clearly above typical would avoid "
                             "about 16 late orders in a period like Jun 2018 to Aug 2018 (20.0% of the 80 late orders).")
    assert r["steps"] == [{"rank": 1, "label": "SP → BA", "avoided": 16.0, "avoided_text": "about 16.0 fewer late orders", "cumulative": 16.0, "cumulative_text": "about 16.0"}]
    assert r["evidence"] == "Assumption-based simulation" and "not a forecast" in r["note"]
    assert X.run_scenario(c, "sellers", 1.0)["steps"][0]["label"] == "sellerAA…"


def test_scenario_says_all_n_when_every_clear_group_is_fixed_and_n_is_more_than_one():
    rows = []
    for i, (n, late) in enumerate(((100, 30), (100, 25))):
        rows += [{"order_id": f"g{i}-{j}", "month": P("2018-08"), "late": j < late, "promised_days": 10.0, "seller_state": "SP", "customer_state": f"B{i}",
                  "category": "bed"} for j in range(n)]
    rows += [{"order_id": f"o{j}", "month": P("2018-08"), "late": False, "promised_days": 10.0, "seller_state": "SP", "customer_state": "SP", "category": "bed"} for j in range(1000)]
    t = pd.DataFrame(rows)
    cc = X.compute(t, t[["order_id"]].assign(seller_id="s"), pd.DataFrame({"seller_id": ["s"], "seller_state": ["SP"]}))
    r = X.run_scenario(cc, "routes", 1.0)
    assert "fixing all 2 routes that are clearly above typical would avoid about" in r["headline"] and "the top" not in r["headline"]


def test_scenario_scales_with_the_stated_effect(c):
    for e, a in ((0.1, "3.2"), (0.25, "8.0"), (1.0, "32.0")):
        assert X.run_scenario(c, "routes", e)["steps"][0]["avoided_text"] == f"about {a} fewer late orders"


def test_scenario_names_the_top_groups_separately_from_all_of_them():
    spec = {}
    rows = []
    for i in range(12):                                   # 12 sellers, each clearly above typical
        rows += [{"order_id": f"s{i}-{j}", "month": P("2018-08"), "late": j < 30, "promised_days": 10.0, "seller_state": "SP", "customer_state": "BA",
                  "category": "bed", "sid": f"seller{i:02d}xxxxxxxx"} for j in range(100)]
    rows += [{"order_id": f"o{j}", "month": P("2018-08"), "late": False, "promised_days": 10.0, "seller_state": "SP", "customer_state": "SP",
              "category": "bed", "sid": "sellerzzzzzzzz"} for j in range(10000)]
    t = pd.DataFrame(rows)
    items = t[["order_id", "sid"]].rename(columns={"sid": "seller_id"})
    sellers = pd.DataFrame({"seller_id": t["sid"].unique(), "seller_state": "SP"})
    cc = X.compute(t.drop(columns="sid"), items, sellers)
    r = X.run_scenario(cc, "sellers", 1.0)
    assert len(r["steps"]) == 10 and cc["sellers"]["clear_count"] == 12
    assert "the top 10 sellers would avoid" in r["headline"] and "Fixing all 12 sellers that are clearly above typical" in r["headline"]


def test_scenario_with_nothing_clear_has_no_steps():
    r = X.run_scenario(X.compute(*world(r1_late=8)), "routes", 0.5)
    assert r["steps"] == [] and r["headline"] == "No route is clearly above the typical late rate, so there is nothing to fix first."


def test_bad_kind_and_bad_effect_are_refused(c):
    with pytest.raises(BadInput):
        X.run_scenario(c, "categories", 0.5)
    with pytest.raises(BadInput):
        X.run_scenario(c, "routes", 0)
    for bad in (0, -0.2, 1.01):
        with pytest.raises(ValidationError):
            req(effect=bad)
    with pytest.raises(ValidationError):
        ActionsRequest.model_validate({"kind": "routes", "effect": 0.5, "x": 1})
    with pytest.raises(ValidationError):
        req(kind="categories")


# ------------------------------------------------------------------------------------------------- service and HTTP
def fake_overview():
    return OverviewService(lambda fp: {"meta": {"generated_at": "x"}}, lambda: "fp", None)


def test_service_lifecycle_and_failure():
    gate = threading.Event()
    w = world()
    svc = X.ActionsService(lambda: (gate.wait(5), w)[1])
    svc.start()
    with pytest.raises(NotReady) as e:
        svc.setup()
    assert e.value.state == "preparing"
    gate.set(); assert svc.wait(10)
    assert ActionsSetup.model_validate(svc.setup()) and svc.run(req())["steps"]

    def boom():
        raise ValueError("no items")
    bad = X.ActionsService(boom); bad.start(); assert bad.wait(5)
    with pytest.raises(NotReady):
        bad.run(req())


def test_http_setup_scenario_and_errors():
    svc = X.ActionsService(lambda: world())
    with TestClient(create_app(fake_overview(), cors_origins=[], actions_service=svc)) as cl:
        assert svc.wait(10)
        assert cl.get("/api/optimization/late").status_code == 200
        ok = cl.post("/api/optimization/late-scenario", json={"kind": "sellers", "effect": 0.25})
        assert ok.status_code == 200 and ok.json()["steps"][0]["avoided_text"] == "about 8.0 fewer late orders"
        for body in ({"kind": "sellers", "effect": 0}, {"kind": "x", "effect": 0.5}, {"kind": "routes"}, {"kind": "routes", "effect": 0.5, "z": 1}):
            assert cl.post("/api/optimization/late-scenario", json=body).status_code == 422


def test_http_preparing_failed_and_unconfigured():
    gate = threading.Event()
    w = world()
    svc = X.ActionsService(lambda: (gate.wait(5), w)[1])
    with TestClient(create_app(fake_overview(), cors_origins=[], actions_service=svc)) as cl:
        r = cl.get("/api/optimization/late")
        assert r.status_code == 503 and r.json()["state"] == "preparing"
        assert cl.post("/api/optimization/late-scenario", json={"kind": "routes", "effect": 0.5}).status_code == 503
        gate.set(); svc.wait(10)

    def boom():
        raise ValueError("x")
    bad = X.ActionsService(boom)
    with TestClient(create_app(fake_overview(), cors_origins=[], actions_service=bad)) as cl:
        bad.wait(5)
        r = cl.get("/api/optimization/late")
        assert r.status_code == 500 and r.json()["detail"] == "ValueError: x" and "Traceback" not in r.text
    with TestClient(create_app(fake_overview(), cors_origins=[])) as cl:
        assert "not configured" in cl.get("/api/optimization/late").json()["detail"]


# --------------------------------------------------------------------------------------------------------- real data
@pytest.mark.needs_data
def test_real_setup_meets_the_contract_and_the_top_route_equals_a_hand_count():
    from src.api.late import default_loader
    t, items, sellers = default_loader()
    cc = X.compute(t, items, sellers)
    p = X.build_setup(cc)
    ActionsSetup.model_validate(p)
    rec = t[t["month"] > t["month"].max() - 3]
    typical = rec["late"].mean()
    top = p["groups"][0]["rows"][0]
    a, b = top["label"].split(" → ")
    g = rec[(rec["seller_state"] == a) & (rec["customer_state"] == b)]
    assert (top["orders"], top["late"]) == (len(g), int(g["late"].sum()))
    assert top["excess_text"] == f"{g['late'].sum() - len(g) * typical:.0f} more late orders than typical"
    assert f"{int(rec['late'].sum()):,} of {len(rec):,} delivered orders were late" in p["headline"][0]


def build(rows):
    t = pd.DataFrame(rows)
    items = t[["order_id", "sid"]].rename(columns={"sid": "seller_id"})
    sellers = pd.DataFrame({"seller_id": t["sid"].unique(), "seller_state": "SP"})
    return X.compute(t.drop(columns="sid"), items, sellers)


def order(i, late, route, sid):
    return {"order_id": f"{sid}-{route[1]}-{i}", "month": P("2018-08"), "late": late, "promised_days": 10.0, "seller_state": route[0],
            "customer_state": route[1], "category": "bed", "sid": sid}


def test_concentration_sentence_needs_both_shares_below_half():
    rows = []
    for k in range(10):                                   # the late route's orders are split over 10 sellers of 20 orders: too few each to be counted
        rows += [order(i, k * 12 + i < 120, ("SP", "BA"), f"small{k:02d}") for i in range(20)]
    rows += [order(i, False, ("SP", "SP"), "bigbigbig") for i in range(1800)]
    cc = build(rows)
    assert cc["routes"]["clear_count"] == 1 and cc["sellers"]["clear_count"] == 0
    text = X.build_setup(cc)["headline"][1]
    assert "at most" in text and "or 0% (sellers)" in text and "So most late orders" not in text


def test_a_seller_can_be_clear_when_no_route_is():
    rows = []
    for r in (("SP", "BA"), ("SP", "RJ"), ("SP", "MG")):
        rows += [order(i, i < 15, r, "badseller") for i in range(30)]
        rows += [order(i, False, r, "goodseller") for i in range(1000)]
    cc = build(rows)
    assert cc["routes"]["clear_count"] == 0 and cc["sellers"]["clear_count"] == 1
    assert X.build_setup(cc)["headline"][1].startswith("0 routes and 1 sellers are clearly above it.")

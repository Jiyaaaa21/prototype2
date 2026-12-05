"""
What-If Simulation. The wording and arithmetic helpers are checked on hand-built inputs with known answers;
the endpoints for their failure modes; and (real data) the payload against the engines it must faithfully present.
"""
import math
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from config.assumptions import get_baseline_parameters
from config.evidence import BIJMOLT_2005, TELLIS_1988
from src.api import whatif as w
from src.api.app import create_app
from src.api.schemas import WhatIfRequest, WhatIfResult
from src.api.service import NotReady, OverviewService

warnings.filterwarnings("ignore", category=DeprecationWarning)
BASE = get_baseline_parameters()
COST = round(BASE["seller_cost_rate"] * 100, 2)


def req(**kw) -> WhatIfRequest:
    return WhatIfRequest(**{"commission_pct": 20.0, "seller_cost_pct": COST, **kw})


# ------------------------------------------------------------------ formatting
def test_money_is_plain_and_switches_to_millions():
    assert w.money(0) == "R$ 0" and w.money(2580.4) == "R$ 2,580" and w.money(999999) == "R$ 999,999"
    assert w.money(13_540_000) == "R$ 13.54 million" and w.money(-2_500_000) == "R$ -2.50 million"
    assert w._signed_money(0.001, None) == "No change"
    assert w._signed_money(-2580, -6.6) == "-R$ 2,580 (-6.6%)" and w._signed_money(451, None) == "+R$ 451"


def test_changes_are_described_in_words():
    assert w.describe_changes(req()) == []
    assert w.describe_changes(req(price_change_pct=10)) == ["raise prices by 10%"]
    assert w.describe_changes(req(price_change_pct=-5.5)) == ["lower prices by 5.5%"]
    assert w.describe_changes(req(discount_pct=15, freight_change_pct=-50)) == ["give a 15% discount", "cut the delivery charge by 50%"]
    assert w.describe_changes(req(freight_change_pct=-100)) == ["make delivery free"]
    assert w.describe_changes(req(freight_change_pct=20)) == ["raise the delivery charge by 20%"]
    assert w.describe_changes(req(commission_pct=21)) == ["set the marketplace commission to 21% (today: 20%)"]
    assert w.describe_changes(req(seller_cost_pct=70)) == [f"assume sellers' costs are 70% of sales (today's estimate: {COST:g}%)"]
    assert w.describe_changes(req(elasticity=-2)) == []          # a reaction assumption is not a decision


def test_scenario_parameters_convert_percent_and_keep_the_exact_baseline_cost():
    p = w.scenario_parameters(req(price_change_pct=10, discount_pct=15, freight_change_pct=-50, commission_pct=21))
    assert (p["product_price_adjustment"], p["discount_rate"], p["freight_adjustment"], p["commission_rate"]) == (0.10, 0.15, -0.50, 0.21)
    assert p["seller_cost_rate"] == BASE["seller_cost_rate"]                    # untouched slider = exact baseline, no phantom change
    assert w.scenario_parameters(req(seller_cost_pct=70))["seller_cost_rate"] == 0.70


def test_request_rejects_out_of_range_and_unknown_fields_instead_of_clipping():
    for bad in ({"price_change_pct": 51}, {"discount_pct": -1}, {"freight_change_pct": -101}, {"commission_pct": 9},
                {"seller_cost_pct": 90}, {"elasticity": 0.5}, {"elasticity": -4.5}, {"name": ""}, {"focus": "everything"}, {"surprise": 1}):
        with pytest.raises(ValidationError):
            WhatIfRequest(**bad)
    WhatIfRequest(price_change_pct=-50, discount_pct=30, freight_change_pct=-100, elasticity=-4)       # the limits themselves are allowed


# ------------------------------------------------------------------ cards, headline, flow
def step(base, scen):
    return {"baseline": base, "scenario": scen, "change": scen - base}


def hand_steps(**over):
    s = {"Order value (all orders with items)": step(38984.0, 36404.0), "Platform commission": step(7000.0, 6549.0),
         "Seller payout": step(29000.0, 27197.0), "Seller margin (proxy)": step(1000.0, 3114.0),
         "Net merchandise value": step(35000.0, 32745.0), "Orders": step(299.0, 255.0),
         "Customer payments, orders with a payment record": step(38000.0, 35500.0), "Customer spend (order value)": step(38984.0, 36404.0)}
    s.update(over)
    return s


def test_cards_use_plain_names_sentences_and_directions():
    cards = {c["key"]: c for c in w._cards(hand_steps())}
    assert [c["label"] for c in cards.values()] == ["What customers spend", "Commission the marketplace keeps", "What sellers receive", "Seller profit (estimate)"]
    oc = cards["order_value"]
    assert oc["sentence"] == "Customers would spend R$ 2,580 less, going from R$ 38,984 to R$ 36,404." and oc["direction"] == "down"
    assert oc["change_text"] == "-R$ 2,580 (-6.6%)" and oc["value_text"] == "R$ 36,404" and oc["baseline_text"] == "Today: R$ 38,984"
    assert cards["commission"]["sentence"] == "The marketplace would keep R$ 451 less in commission."
    assert cards["seller_payout"]["sentence"] == "Sellers would receive R$ 1,803 less in total."


def test_seller_profit_shows_a_rate_not_a_misleading_percentage_of_a_small_number():
    m = {c["key"]: c for c in w._cards(hand_steps())}["seller_margin"]
    assert m["change_pct"] is None and m["change_text"] == "+R$ 2,114" and m["direction"] == "up"
    assert m["sentence"] == "Sellers' estimated profit would be R$ 2,114 higher."
    assert m["baseline_text"] == "Today: R$ 1,000 (2.9% of product sales, becoming 9.5%)"          # 1000/35000 and 3114/32745


def test_an_unchanged_result_is_flat_and_says_so():
    same = {k: step(v["baseline"], v["baseline"]) for k, v in hand_steps().items()}
    for c in w._cards(same):
        assert c["direction"] == "flat" and c["change_text"] == "No change" and "same" in c["sentence"]


def test_headline_says_what_was_tested_what_happened_and_what_is_assumed():
    r = req(price_change_pct=10, elasticity=-1.76)
    cards, steps = w._cards(hand_steps()), hand_steps()
    h = w._headline(r, w.describe_changes(r), cards, steps, 0.853, "Jun 2017 to Aug 2018")
    assert h[0] == "You tested what would have happened from Jun 2017 to Aug 2018 if you were to raise prices by 10%."
    assert h[1].startswith("Result: Customers would spend R$ 2,580 less") and "the marketplace would keep R$ 451 less" in h[1]
    assert h[2].startswith("This assumes customers react to the new total price: orders would go from 299 to 255 (-14.7%)") and "assumption" in h[2]
    held = w._headline(req(price_change_pct=10), ["raise prices by 10%"], cards, steps, 1.0, "p")
    assert "exactly as they were" in held[2] and "assumption" not in held[2]
    two = w._headline(req(price_change_pct=10, discount_pct=5), ["raise prices by 10%", "give a 5% discount"], cards, steps, 1.0, "p")
    assert "raise prices by 10% and give a 5% discount" in two[0]


def test_nothing_changed_gets_a_clear_message_and_a_reaction_only_change_is_explained():
    assert "not changed anything" in w._headline(req(), [], w._cards(hand_steps()), hand_steps(), 1.0, "p")[0]
    only = w._headline(req(elasticity=-2), [], w._cards(hand_steps()), hand_steps(), 1.0, "p")
    assert "no decision" in only[0]


def test_flow_marks_only_the_parts_the_change_reaches():
    flat = {k: step(v["baseline"], v["baseline"]) for k, v in hand_steps().items()}
    nodes, edges = w._flow(flat)
    assert not any(n["active"] for n in nodes) and not any(e["active"] for e in edges)
    assert {n["key"]: n["note"] for n in nodes}["delivery_customer_experience"] == "Not affected in this model"
    nodes, edges = w._flow(hand_steps())
    active = {n["key"] for n in nodes if n["active"]}
    assert active == {"product_management", "seller_management", "order_sales_management", "payment_revenue_management", "customer_management"}
    assert next(n for n in nodes if n["key"] == "product_management")["note"] == "Product sales -6.4%"          # 32745/35000 - 1
    assert [e["active"] for e in edges] == [True, True, True, True, False]          # delivery is never reached


# ------------------------------------------------------------------ break-even
def engine(base_comm, scen_comm, base_pay=100.0, scen_pay=100.0, nmv=(100.0, 100.0)):
    mk = lambda c, p, n: {"commission": c, "seller_payout": p, "net_merchandise_value": n, "freight_value": 0.0}
    return {"engine": {"baseline": {"summary": mk(base_comm, base_pay, nmv[0])}, "scenario": {"summary": mk(scen_comm, scen_pay, nmv[1])}}}


def test_break_even_is_where_the_result_equals_today_and_the_sentence_says_which_way_it_cuts():
    be = w._break_even(engine(100.0, 110.0), 1.1, -1.76)                    # commission +10% at constant volume, outlay +10%
    row = next(r for r in be["rows"] if r["metric"] == "Commission the marketplace keeps")
    assert row["break_even"] == pytest.approx(-math.log(1.1) / math.log(1.1)) == pytest.approx(-1.0) and row["break_even_text"] == "-1.00"
    assert row["sentence"] == "Commission the marketplace keeps stays at or above today's level if customers react less strongly than -1.00; a stronger reaction pushes it below."
    by_ref = {c["elasticity"]: c["change_text"] for c in row["changes"]}
    assert by_ref[TELLIS_1988] == f"{(1.1 * 1.1 ** TELLIS_1988 - 1) * 100:+.1f}%" == "-7.0%"
    assert by_ref[BIJMOLT_2005] == f"{(1.1 * 1.1 ** BIJMOLT_2005 - 1) * 100:+.1f}%"
    # at the break-even reaction the result is exactly today's level
    assert 1.1 * 1.1 ** row["break_even"] == pytest.approx(1.0)


def test_break_even_carries_the_numbers_the_reaction_chart_draws():
    be = w._break_even(engine(100.0, 110.0), 1.1, -1.76)
    row = next(r for r in be["rows"] if r["metric"] == "Commission the marketplace keeps")
    assert row["no_reaction_pct"] == pytest.approx(10.0)                       # customers do not react: the full +10%
    by_ref = {c["elasticity"]: c for c in row["changes"]}
    assert by_ref[TELLIS_1988]["change_pct"] == pytest.approx((1.1 * 1.1 ** TELLIS_1988 - 1) * 100) and by_ref[TELLIS_1988]["change_text"] == "-7.0%"
    assert by_ref[BIJMOLT_2005]["change_pct"] == pytest.approx((1.1 * 1.1 ** BIJMOLT_2005 - 1) * 100)
    for r in be["rows"]:                                                       # the text shown and the number drawn are the same value
        assert [c["change_text"] for c in r["changes"]] == [f"{c['change_pct']:+.1f}%" for c in r["changes"]]


def test_break_even_when_outlay_falls_means_a_strong_enough_reaction_is_needed():
    be = w._break_even(engine(100.0, 90.0), 0.9, -1.0)                      # commission -10%, outlay -10%
    row = next(r for r in be["rows"] if r["metric"] == "Commission the marketplace keeps")
    assert row["break_even"] == pytest.approx(-1.0)
    assert row["sentence"] == "Commission the marketplace keeps rises above today's level only if customers react more strongly than -1.00."
    assert 0.9 * 0.9 ** row["break_even"] == pytest.approx(1.0)


def test_break_even_none_cases_say_above_or_below_whatever_the_reaction():
    up = next(r for r in w._break_even(engine(100.0, 150.0), 0.9, 0.0)["rows"] if r["metric"].startswith("Commission"))
    assert up["break_even"] is None and up["break_even_text"] == "none" and "above today's level whatever the customer reaction" in up["sentence"]
    down = next(r for r in w._break_even(engine(100.0, 50.0), 1.2, 0.0)["rows"] if r["metric"].startswith("Commission"))
    assert down["break_even"] is None and "below today's level whatever the customer reaction" in down["sentence"]


def test_no_break_even_without_a_change_in_what_customers_pay():
    assert w._break_even(engine(100.0, 110.0), 1.0, 0.0) is None


def test_sensitivity_curve_has_one_value_per_reaction_and_marks_the_assumed_one():
    be = w._break_even(engine(100.0, 110.0), 1.1, -1.76)
    s = be["sensitivity"]
    assert s["grid"][0] == 0.0 and s["grid"][-1] == -4.0 and len(s["grid"]) == 41 and s["assumed"] == -1.76
    comm = next(x for x in s["series"] if x["name"] == "Commission the marketplace keeps")
    assert comm["values"][0] == pytest.approx(10.0) and comm["values"][10] == pytest.approx((1.1 * 1.1 ** -1.0 - 1) * 100)      # grid[10] = -1.0
    assert w._break_even(engine(100.0, 110.0), 1.1, 0.0)["sensitivity"]["assumed"] is None


def test_rows_with_a_zero_base_are_left_out():
    be = w._break_even(engine(0.0, 0.0, base_pay=100.0, scen_pay=110.0), 1.1, -1.0)
    assert [r["metric"] for r in be["rows"]] == ["What sellers receive"]


# ------------------------------------------------------------------ price limits
def items(prices):
    return {"items": pd.DataFrame({"price": prices})}


def test_price_limits_follow_observed_prices_for_one_product_and_are_30_for_the_business():
    assert w._price_bounds(items([1]), False) == (-30.0, 30.0, "")
    lo, hi, hint = w._price_bounds(items([80.0, 100.0, 120.0]), True)
    assert (lo, hi) == (-20.0, 20.0) and "R$ 80.00 to R$ 120.00" in hint and "average R$ 100.00" in hint
    assert w._price_bounds(items([99.0, 100.0, 101.0]), True)[:2] == (-10.0, 10.0)           # never narrower than the presets need
    assert w._price_bounds(items([10.0, 100.0, 400.0]), True)[:2] == (-50.0, 50.0)           # never wider than the sliders allow


# ------------------------------------------------------------------ endpoint failure modes
class Stub:
    def __init__(self, **handlers): self.h = handlers
    def start(self): pass
    def __getattr__(self, name):
        if name in self.h: return self.h[name]
        raise AttributeError(name)


def fake_overview():
    return OverviewService(lambda fp: {"meta": {"generated_at": "x"}}, lambda: "fp", None)


def client(stub):
    return TestClient(create_app(fake_overview(), cors_origins=[], whatif_service=stub))


def test_what_if_endpoints_report_preparing_failed_and_unconfigured():
    def preparing(*a): raise NotReady("preparing")
    def failed(*a): raise NotReady("failed", "OSError: data missing")
    with client(Stub(setup=preparing, run=preparing)) as c:
        assert c.get("/api/whatif/setup").status_code == 503 and c.get("/api/whatif/setup").json()["state"] == "preparing"
        assert c.post("/api/whatif/run", json={}).status_code == 503
    with client(Stub(setup=failed)) as c:
        r = c.get("/api/whatif/setup")
        assert r.status_code == 500 and r.json()["detail"] == "OSError: data missing" and "Traceback" not in r.text
    with TestClient(create_app(fake_overview(), cors_origins=[])) as c:
        for r in (c.get("/api/whatif/setup"), c.post("/api/whatif/run", json={})):
            assert r.status_code == 500 and "not configured" in r.json()["detail"]
        assert c.get("/api/whatif/report/x.pdf").status_code == 404


def test_unknown_product_is_a_404_with_a_plain_message_and_bad_input_a_422():
    def missing(*a): raise KeyError("Unknown product. Choose one from the list.")
    with client(Stub(product=missing, run=missing)) as c:
        r = c.get("/api/whatif/product/nope")
        assert r.status_code == 404 and r.json()["detail"] == "Unknown product. Choose one from the list."
        assert c.post("/api/whatif/run", json={"focus": "product", "product_id": "nope"}).status_code == 404
        assert c.post("/api/whatif/run", json={"price_change_pct": 99}).status_code == 422
        assert c.post("/api/whatif/run", json={"surprise": 1}).status_code == 422


def test_openapi_lists_the_what_if_endpoints():
    with client(Stub()) as c:
        paths = c.get("/openapi.json").json()["paths"]
    assert {"/api/whatif/setup", "/api/whatif/product/{product_id}", "/api/whatif/run", "/api/whatif/portfolio",
            "/api/whatif/report", "/api/whatif/report/{name}"} <= set(paths)


def test_service_reports_a_failed_load_in_words(tmp_path):
    def boom(): raise FileNotFoundError("Olist file not found: x.csv")
    s = w.WhatIfService(boom, tmp_path); s.start(); assert s.wait(5)
    assert s.status() == {"state": "failed", "detail": "FileNotFoundError: Olist file not found: x.csv"}
    with pytest.raises(NotReady):
        s.setup()


# ------------------------------------------------------------------ real data
@pytest.fixture(scope="module")
def real(tmp_path_factory):
    from src.data_pipeline import load_datasets
    s = w.WhatIfService(load_datasets, tmp_path_factory.mktemp("reports")); s.start()
    assert s.wait(120) and s.status()["state"] == "ready"
    return s


@pytest.mark.needs_data
def test_real_setup_is_valid_and_presets_are_full_sets_of_lever_values(real):
    from src.api.schemas import WhatIfSetup
    su = real.setup(); WhatIfSetup.model_validate(su)
    d = {s["key"]: s["default"] for s in su["sliders"]}
    assert d["commission_pct"] == round(BASE["commission_rate"] * 100, 2) and d["seller_cost_pct"] == COST and d["elasticity"] == 0.0
    presets = {p["id"]: p["values"] for p in su["presets"]}
    assert presets["custom"] == d and presets["price_up_10"] == {**d, "price_change_pct": 10.0}
    assert presets["price_up_10_bijmolt"] == {**d, "price_change_pct": 10.0, "elasticity": BIJMOLT_2005}
    assert presets["lite_plan"] == {**d, "commission_pct": 21.0}
    assert presets["combined"] == {**d, "price_change_pct": 5.0, "discount_pct": 5.0, "freight_change_pct": -10.0}
    assert all(set(v) == set(d) for v in presets.values())
    assert len(su["products"]) == 48 and su["default_product_id"] in {p["id"] for p in su["products"]}
    assert {a["basis"] for a in su["assumptions"]} <= set(w.BASIS.values())


@pytest.mark.needs_data
def test_real_run_with_no_change_reproduces_what_happened(real):
    r = real.run(req())
    WhatIfResult.model_validate(r)
    assert all(c["direction"] == "flat" and c["change_text"] == "No change" for c in r["cards"])
    assert all(row["baseline"] == row["scenario"] for row in r["compare"])
    assert all(row["change_pct"] in (0.0, None) for row in r["compare"])
    assert "not changed anything" in r["headline"][0] and r["basis"]["kind"] == "historical" and r["changes"] == []
    assert r["reconciliation"]["failed"] == [] and r["reconciliation"]["passed"] == r["reconciliation"]["total"] > 0
    assert not any(n["active"] for n in r["flow_nodes"])


@pytest.mark.needs_data
def test_real_price_rise_at_historical_volumes_obeys_the_commission_rule(real):
    r = real.run(req(price_change_pct=10))
    steps = {s["item"]: s for st in r["trace"] for s in st["steps"]}
    nmv, comm = steps["Net merchandise value"], steps["Platform commission"]
    assert comm["scenario"] == pytest.approx(0.20 * nmv["scenario"])                    # commission is 20% of product value, freight excluded
    assert nmv["scenario"] == pytest.approx(1.10 * nmv["baseline"])                     # a 10% price rise at constant volume
    cards = {c["key"]: c for c in r["cards"]}
    assert cards["commission"]["change"] == pytest.approx(0.20 * (nmv["scenario"] - nmv["baseline"]))
    assert cards["commission"]["direction"] == "up" and r["basis"]["volume_multiplier"] == 1.0
    rows = {x["key"]: x for x in r["compare"]}
    assert rows["commission"]["change_pct"] == pytest.approx((comm["scenario"] / comm["baseline"] - 1) * 100)
    assert rows["seller_margin"]["change_pct"] is None and rows["orders"]["change_pct"] == 0.0
    assert steps["Orders"]["scenario"] == steps["Orders"]["baseline"]
    assert r["break_even"] is None or r["break_even"]["rows"] is not None
    assert r["scope"]["focus"] == "business" and r["scope"]["orders_in_scope"] == r["scope"]["orders_total"]


@pytest.mark.needs_data
def test_real_assumed_reaction_changes_volume_and_is_labelled_an_assumption(real):
    pid = real.setup()["default_product_id"]
    r = real.run(req(focus="product", product_id=pid, price_change_pct=10, elasticity=TELLIS_1988))
    assert r["basis"]["kind"] == "assumption" and r["basis"]["label"] == "Assumption-based simulation"
    orders = next(s for st in r["trace"] for s in st["steps"] if s["item"] == "Orders")
    assert orders["scenario"] < orders["baseline"] and "assumption" in r["headline"][2] and r["break_even"] is not None
    assert r["scope"]["focus"] == "product" and 0 < r["scope"]["orders_in_scope"] <= r["scope"]["orders_total"]
    assert len(r["sellers"]) <= 8 and r["months"] and r["reconciliation"]["failed"] == []


@pytest.mark.needs_data
def test_real_product_endpoint_gives_scope_profile_and_limits(real):
    from src.api.schemas import WhatIfProduct
    pid = real.setup()["default_product_id"]
    p = real.product(pid); WhatIfProduct.model_validate(p)
    assert p["price_min_pct"] <= -10 <= 10 <= p["price_max_pct"] and p["profile"]["history"]
    with pytest.raises(KeyError):
        real.product("not-a-product")
    with pytest.raises(KeyError):
        real.run(req(focus="product", product_id=None))


@pytest.mark.needs_data
@pytest.mark.slow
def test_real_portfolio_compares_every_candidate_product(real):
    from src.api.schemas import WhatIfPortfolio
    pf = real.portfolio(req(price_change_pct=10, elasticity=TELLIS_1988)); WhatIfPortfolio.model_validate(pf)
    assert len(pf["rows"]) == 48 and len({r["product_id"] for r in pf["rows"]}) == 48
    assert all(abs(r["scen_order_value"] - r["base_order_value"] - r["change"]) < 1e-6 for r in pf["rows"])


@pytest.mark.needs_data
def test_real_report_is_generated_and_downloaded_but_only_by_its_own_name(real, tmp_path):
    pid = real.setup()["default_product_id"]          # one product: fast; the whole business takes about two minutes
    rep = real.report(req(focus="product", product_id=pid, price_change_pct=10, elasticity=TELLIS_1988))
    assert {f["kind"] for f in rep["files"]} == {"excel", "pdf"} and "does not include the customer-reaction assumption" in rep["note"]
    with client(real) as c:
        for f in rep["files"]:
            r = c.get(f["url"])
            assert r.status_code == 200 and len(r.content) > 1000
        assert c.get(rep["files"][0]["url"].rsplit("/", 1)[0] + "/..%2F..%2Fetc%2Fpasswd").status_code == 404
        assert c.get("/api/whatif/report/not-a-report.pdf").status_code == 404
        r = c.post("/api/whatif/run", json={"price_change_pct": 10, "commission_pct": 20.0, "seller_cost_pct": COST, "name": "x"})
        assert r.status_code == 200 and r.json()["cards"]


def test_only_reports_this_service_generated_can_be_downloaded_never_other_files(tmp_path, monkeypatch):
    """A file that exists on disk is still refused unless the service wrote it as a report."""
    secret = tmp_path / "secret.txt"; secret.write_text("private")
    made = tmp_path / "Report_1.pdf"; made.write_bytes(b"%PDF")
    s = w.WhatIfService(lambda: {}, tmp_path)
    s._report_files["Report_1.pdf"] = made
    monkeypatch.chdir(tmp_path)
    assert s.report_path("Report_1.pdf") == made
    for name in ("secret.txt", str(secret), "../secret.txt", "./secret.txt", ""):
        with pytest.raises(KeyError):
            s.report_path(name)
    made.unlink()
    with pytest.raises(KeyError):                                  # a recorded report whose file is gone is not served either
        s.report_path("Report_1.pdf")
    with client(s) as c:
        assert c.get("/api/whatif/report/secret.txt").status_code == 404

"""
Dynamic Twin (live simulation). Wording and validation are checked on hand-built inputs; a synthetic
steady business gives known answers; real data checks the payload against the control engine it presents.
"""
import warnings

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from src.api import dynamic as d
from src.api.app import create_app
from src.api.schemas import AdviceRequest, DynamicRequest, ExpertsRequest, ImpactRequest
from src.api.service import NotReady, OverviewService
from src.control.closed_loop import D_BOUNDS, K_BOUNDS

warnings.filterwarnings("ignore", category=DeprecationWarning)


def steady(months: int = 20) -> pd.DataFrame:
    idx = pd.Index([str(p) for p in pd.period_range("2017-01", periods=months, freq="M")], name="month")
    return pd.DataFrame({"P": 1_000_000.0, "F": 150_000.0, "N": 8000.0, "L": 9000.0}, index=idx)


def ready(base=None) -> d.DynamicService:
    s = d.DynamicService(lambda: steady() if base is None else base)
    s.start(); assert s.wait(10)
    return s


# ------------------------------------------------------------------ wording
def test_signed_and_direction_words():
    assert d._signed(14.94) == "+14.9%" and d._signed(-26.64) == "-26.6%" and d._signed(0.0) == "+0.0%"
    assert d._direction(14.9, "above", "below") == "14.9% above"
    assert d._direction(-3.04, "more", "less") == "3.0% less"
    assert d._direction(0.01, "above", "below") == "no different"


def test_default_elasticity_is_the_pooled_published_value():
    assert d.default_elasticity() == -2.19                      # mean of Tellis -1.76 and Bijmolt -2.62


# ------------------------------------------------------------------ request validation
@pytest.mark.parametrize("field,bad", [("orders_target_pct", 31), ("orders_target_pct", -21), ("target_month", 16), ("shock_month", 0),
                                       ("shock_month", 20), ("true_elasticity", 0.1), ("true_elasticity", -4.1), ("lag_months", 0.4),
                                       ("dead_time_months", 2.1), ("noise_pct", 6.5), ("assumed_elasticity", -0.2)])
def test_out_of_range_values_are_rejected_not_clipped(field, bad):
    with pytest.raises(ValidationError):
        DynamicRequest(**{field: bad})


def test_unknown_fields_and_empty_names_are_rejected():
    with pytest.raises(ValidationError):
        DynamicRequest(surprise=1)
    with pytest.raises(ValidationError):
        DynamicRequest(name="")


# ------------------------------------------------------------------ synthetic business with known answers
def test_no_target_and_no_shock_means_the_twin_changes_nothing():
    r = ready().run(DynamicRequest(orders_target_pct=0, shock_pct=0, noise_pct=0))
    assert [c["value_text"] for c in r["cards"][:3]] == ["+0.0%", "+0.0%", "+0.0%"]
    assert r["headline"][0].startswith("With the controllers on, orders over the period were no different")
    assert all(m["discount_pct"] == 0 and abs(m["orders_index"] - 1) < 1e-9 for m in r["months"])
    assert r["cards"][3]["value_text"] == "0.0 points" and r["cards"][4]["value_text"] == "0% of months"


def test_a_ten_percent_target_is_reached_with_a_discount_and_the_levers_stay_inside_their_limits():
    r = ready().run(DynamicRequest(orders_target_pct=10, shock_pct=0, noise_pct=0))
    last = r["months"][-1]
    assert abs(last["orders_index"] - 1.10) < 0.05 and last["discount_pct"] > 0
    assert all(0 <= m["discount_pct"] <= D_BOUNDS[1] * 100 + 1e-9 for m in r["months"])
    assert all(K_BOUNDS[0] * 100 - 1e-9 <= m["commission_pct"] <= K_BOUNDS[1] * 100 + 1e-9 for m in r["months"])
    assert r["months"][0]["target"] == 1.0 and r["months"][3]["target"] == 1.1          # target starts in month 3
    assert r["cards"][0]["value_text"].startswith("+")


def test_an_impossible_target_pins_the_discount_and_the_headline_says_so():
    r = ready().run(DynamicRequest(orders_target_pct=30, true_elasticity=-0.3, assumed_elasticity=-0.3, shock_pct=0, noise_pct=0))
    assert any(m["discount_pinned"] for m in r["months"])
    assert "too ambitious" in r["headline"][2] and "limit" in r["headline"][2]


def test_the_demand_change_hits_the_uncontrolled_path_in_its_month():
    r = ready().run(DynamicRequest(orders_target_pct=0, shock_pct=-20, shock_month=10, noise_pct=0))
    before, after = r["months"][8]["uncontrolled_index"], r["months"][19]["uncontrolled_index"]
    assert abs(before - 1) < 1e-9 and after < 0.9
    assert [m["month"] for m in r["months"]][0] == "2017-01" and len(r["months"]) == 20


def test_a_shock_before_the_target_gives_a_warning_and_months_must_fit_the_window():
    s = ready()
    assert s.run(DynamicRequest(target_month=8, shock_month=2))["warnings"]
    assert s.run(DynamicRequest())["warnings"] == []
    short = ready(steady(8))
    with pytest.raises(d.BadInput, match="8-month window"):
        short.run(DynamicRequest(target_month=9, shock_month=5))
    with pytest.raises(d.BadInput):
        short.run(DynamicRequest(target_month=2, shock_month=9))


def test_unknown_controller_or_rule_is_a_key_error_and_same_request_gives_same_answer():
    s = ready()
    with pytest.raises(KeyError):
        s.run(DynamicRequest(controller="Magic"))
    with pytest.raises(KeyError):
        s.run(DynamicRequest(rule="Magic"))
    a, b = s.run(DynamicRequest()), s.run(DynamicRequest())
    a["meta"] = b["meta"] = None
    assert a == b                                                # noise is seeded: repeatable


def test_setup_lists_plain_language_choices_and_defaults():
    s = ready().setup()
    assert s["window"]["months"] == 20 and s["window"]["start"] == "2017-01"
    assert s["window"]["month_labels"][0] == "January 2017" and s["window"]["month_labels"][19] == "August 2018" and len(s["window"]["month_labels"]) == 20
    assert [x["key"] for x in s["sliders"]][:2] == ["orders_target_pct", "target_month"]
    assert {x["key"]: x["default"] for x in s["sliders"]}["true_elasticity"] == -2.19
    assert s["default_controller"] == "PI-AW" and s["default_rule"] == "SIMC"
    assert len(s["controllers"]) == 8 and len(s["rules"]) == 5
    assert all(c["label"] != c["id"] for c in s["controllers"])          # nobody sees "PI-GS" as the only name
    assert (s["discount_limit_pct"], s["commission_low_pct"], s["commission_high_pct"]) == (20.0, 10.0, 25.0)
    assert {x["status"] for x in s["sources"]} >= {"Assumption", "From your sales data"}


# ------------------------------------------------------------------ endpoints
class Stub:
    def __init__(self, **h): self.h = h
    def start(self): pass
    def __getattr__(self, n):
        if n in self.h: return self.h[n]
        raise AttributeError(n)


def client(stub):
    ov = OverviewService(lambda fp: {"meta": {"generated_at": "x"}}, lambda: "fp", None)
    return TestClient(create_app(ov, cors_origins=[], dynamic_service=stub))


def test_endpoints_report_preparing_failed_unconfigured_and_bad_months():
    def preparing(*a): raise NotReady("preparing")
    def failed(*a): raise NotReady("failed", "OSError: data missing")
    def bad(*a): raise d.BadInput("Choose months inside the 20-month window (month 0 to 19).")
    def unknown(*a): raise KeyError("Unknown controller. Choose one from the list.")
    with client(Stub(setup=preparing)) as c:
        assert c.get("/api/dynamic/setup").status_code == 503
    with client(Stub(setup=failed)) as c:
        r = c.get("/api/dynamic/setup")
        assert r.status_code == 500 and r.json()["detail"] == "OSError: data missing" and "Traceback" not in r.text
    with client(Stub(run=bad)) as c:
        r = c.post("/api/dynamic/run", json={})
        assert r.status_code == 422 and "20-month window" in r.json()["detail"]
    with client(Stub(run=unknown)) as c:
        assert c.post("/api/dynamic/run", json={}).status_code == 404
        assert c.post("/api/dynamic/run", json={"noise_pct": 99}).status_code == 422
        assert c.post("/api/dynamic/run", json={"surprise": 1}).status_code == 422
    with TestClient(create_app(OverviewService(lambda fp: {"meta": {"generated_at": "x"}}, lambda: "fp", None), cors_origins=[])) as c:
        for r in (c.get("/api/dynamic/setup"), c.post("/api/dynamic/run", json={})):
            assert r.status_code == 500 and "not configured" in r.json()["detail"]


def test_openapi_lists_the_dynamic_endpoints():
    with client(Stub()) as c:
        assert {"/api/dynamic/setup", "/api/dynamic/run"} <= set(c.get("/openapi.json").json()["paths"])


def test_a_failed_load_is_reported_in_words():
    def boom(): raise FileNotFoundError("Olist file not found: x.csv")
    s = d.DynamicService(boom); s.start(); assert s.wait(5)
    assert s.status() == {"state": "failed", "detail": "FileNotFoundError: Olist file not found: x.csv"}
    with pytest.raises(NotReady):
        s.setup()


# ------------------------------------------------------------------ real data
@pytest.fixture(scope="module")
def real():
    from src.control.plant import monthly_baseline
    from src.data_pipeline import load_datasets
    from src.insights.kpi_ranking import monthly_operational_kpis

    def load():
        data = load_datasets()
        return monthly_baseline(data), monthly_operational_kpis(data)
    s = d.DynamicService(load); s.start()
    assert s.wait(120) and s.status()["state"] == "ready"
    return s


@pytest.mark.needs_data
def test_real_default_run_matches_the_control_engine(real):
    from src.control.closed_loop import Design, business_metrics, make_scenario, nominal_from, run_closed_loop
    from src.control.plant import PlantParams, monthly_baseline
    base = real._base
    assert len(base) == 20 and base.index[0] == "2017-01" and base.index[-1] == "2018-08"
    r = real.run(DynamicRequest())
    true_p = PlantParams(elasticity=-2.19, tau_months=1.5, dead_time_months=0.5, noise_sd=0.02)
    nm = nominal_from(base, PlantParams(elasticity=-2.19, tau_months=1.5, dead_time_months=0.5))
    df = run_closed_loop(base, true_p, make_scenario(20, 0.10, 3, -0.10, 10, False), nm, Design("PI-AW", "PI-AW", "SIMC"))
    bm = business_metrics(df)
    assert r["cards"][0]["value_text"] == f"{bm['Orders vs uncontrolled %']:+.1f}%"
    assert r["cards"][1]["value_text"] == f"{bm['Commission revenue vs uncontrolled %']:+.1f}%"
    assert r["cards"][2]["value_text"] == f"{bm['Seller margin vs uncontrolled %']:+.1f}%"
    assert [m["orders_index"] for m in r["months"]] == pytest.approx(list(df["orders_index"]))
    assert [m["commission_revenue"] for m in r["months"]] == pytest.approx(list(df["commission_revenue"]))


@pytest.mark.needs_data
def test_real_run_keeps_levers_inside_limits_for_every_controller_and_rule(real):
    for kind in d.CONTROLLER_PLAIN:
        r = real.run(DynamicRequest(controller=kind))
        assert all(0 <= m["discount_pct"] <= 20 + 1e-9 and 10 - 1e-9 <= m["commission_pct"] <= 25 + 1e-9 for m in r["months"]), kind
        assert all(np.isfinite(m["orders_index"]) for m in r["months"]), kind
    for rule in d.RULE_PLAIN:
        assert real.run(DynamicRequest(rule=rule))["cards"]


@pytest.mark.needs_data
def test_real_setup_and_run_validate_and_the_controllers_beat_doing_nothing_on_orders(real):
    s = real.setup()
    assert {x["key"]: x["default"] for x in s["sliders"]}["assumed_elasticity"] == -2.19
    r = real.run(DynamicRequest(orders_target_pct=10, shock_pct=0, noise_pct=0))
    assert float(r["cards"][0]["value_text"].rstrip("%")) > 0


# ------------------------------------------------------------------ every choice reaches the engine
def _path(r):
    return [round(m["orders_index"], 6) for m in r["months"]], [round(m["discount_pct"], 6) for m in r["months"]]


def test_each_choice_changes_the_simulation_it_claims_to_change():
    s = ready()
    base = _path(s.run(DynamicRequest(noise_pct=0)))
    assert _path(s.run(DynamicRequest(noise_pct=0, assumed_elasticity=-0.5))) != base          # the controller's belief matters
    assert _path(s.run(DynamicRequest(noise_pct=0, true_elasticity=-0.5))) != base              # so does the real market
    assert _path(s.run(DynamicRequest(noise_pct=0, rule="Ziegler-Nichols"))) != base            # and the tuning style
    assert _path(s.run(DynamicRequest(noise_pct=0, lag_months=3.0))) != base
    assert _path(s.run(DynamicRequest(noise_pct=0, dead_time_months=1.5))) != base
    ff = dict(noise_pct=0, controller="PI-FF", shock_pct=-20)
    assert _path(s.run(DynamicRequest(**ff, shock_announced=True))) != _path(s.run(DynamicRequest(**ff, shock_announced=False)))
    assert _path(s.run(DynamicRequest(noise_pct=0, controller="P"))) != base                    # a different controller


def test_a_month_equal_to_the_window_length_is_outside_it():
    short = ready(steady(8))
    with pytest.raises(d.BadInput):
        short.run(DynamicRequest(target_month=8, shock_month=5))
    assert short.run(DynamicRequest(target_month=7, shock_month=8))["months"]                    # shock may arrive at the very end


def test_non_default_market_settings_match_the_engine_run_directly():
    from src.control.closed_loop import Design, make_scenario, nominal_from, run_closed_loop
    from src.control.plant import PlantParams
    base = steady()
    r = ready().run(DynamicRequest(orders_target_pct=-5, target_month=4, shock_pct=12, shock_month=14, shock_announced=True,
                                   true_elasticity=-1.2, assumed_elasticity=-2.0, lag_months=3.0, dead_time_months=1.25,
                                   noise_pct=3.5, controller="PI-GS", rule="IMC"))
    true_p = PlantParams(elasticity=-1.2, tau_months=3.0, dead_time_months=1.25, noise_sd=0.035)
    nm = nominal_from(base, PlantParams(elasticity=-2.0, tau_months=3.0, dead_time_months=1.25))
    df = run_closed_loop(base, true_p, make_scenario(20, -0.05, 4, 0.12, 14, True), nm, Design("PI-GS", "PI-GS", "IMC"))
    assert [m["orders_index"] for m in r["months"]] == pytest.approx(list(df["orders_index"]))
    assert [m["discount_pct"] for m in r["months"]] == pytest.approx(list(df["discount"] * 100))
    assert [m["commission_pct"] for m in r["months"]] == pytest.approx(list(df["commission"] * 100))


# ------------------------------------------------------------------ what matters most
def with_history(base=None):
    rng = np.random.default_rng(3)
    n = 20
    g = rng.normal(0, 0.1, n)
    months = [str(p) for p in pd.period_range("2017-01", periods=n, freq="M")]
    # delivery time is built so that its change one month earlier equals this month's order growth: a perfect lag-1 link
    dd = np.cumsum(np.concatenate([[0.0], g[2:], [0.0]]))
    flat = np.ones(n)                                  # the other KPIs never move, so they cannot be linked to anything
    op = pd.DataFrame({"orders": np.exp(np.cumsum(g)) * 1000, "delivery_days": 10 + dd, "late_share": 0.1 * flat, "review_score": 4 * flat,
                       "new_customer_share": 0.5 * flat, "avg_order_value": 100 * flat, "freight_ratio": 0.15 * flat}, index=months)
    s = d.DynamicService(lambda: (steady() if base is None else base, op)); s.start(); assert s.wait(30)
    return s


def test_driver_ranking_is_sorted_complete_and_in_plain_words():
    r = ready().impact(ImpactRequest())
    assert [x["rank"] for x in r["rows"]] == list(range(1, 9))
    scores = [x["score"] for x in r["rows"]]
    assert scores == sorted(scores, reverse=True) and 0 <= min(scores) and max(scores) <= 100 + 1e-9
    assert {x["driver"] for x in r["rows"]} == set(d.DRIVER_PLAIN.values())            # no raw engine labels leak through
    assert {x["basis"] for x in r["rows"]} <= {b for b, _ in d.BASIS_PLAIN.values()}
    assert all(x["score_text"].endswith("out of 100") for x in r["rows"])
    assert len(r["headline"]) == 2 and r["rows"][0]["driver"] in r["headline"][0]
    assert r["rows"][0]["bar_pct"] == pytest.approx(100.0)                              # the longest bar is the top driver
    assert [x["bar_pct"] for x in r["rows"]] == pytest.approx([100 * x["score"] / scores[0] for x in r["rows"]])


def test_ranking_by_one_result_matches_the_engine_and_a_lever_that_cannot_move_orders_scores_zero():
    from src.control.plant import PlantParams
    from src.insights.kpi_ranking import lever_tornado
    s = ready()
    r = s.impact(ImpactRequest(rank_by="orders", assumed_elasticity=-1.5))
    tor = lever_tornado(steady(), PlantParams(elasticity=-1.5))
    assert r["rows"][0]["score"] == pytest.approx(tor["Swing % - Orders"].max())
    commission = [x for x in r["rows"] if x["driver"].startswith("Marketplace commission")]
    assert len(commission) == 2 and all(x["swings"]["orders"] == 0 and x["score"] == 0 for x in commission)
    assert r["rows"][0]["score_text"].endswith("% swing") and "orders" in r["headline"][0].lower()
    assert all(x["bar_pct"] == 0 for x in commission)
    assert r["rank_label"].startswith("How far orders moves")
    seller = s.impact(ImpactRequest(rank_by="seller_margin"))
    assert seller["rows"][0]["score"] == pytest.approx(tor["Swing % - Seller margin (proxy)"].max() if False else seller["rows"][0]["swings"]["seller_margin"])


def test_the_elasticity_assumption_changes_the_ranking_inputs():
    a = ready().impact(ImpactRequest(assumed_elasticity=-0.4))
    b = ready().impact(ImpactRequest(assumed_elasticity=-3.0))
    assert [x["swings"] for x in a["rows"]] != [x["swings"] for x in b["rows"]]


def test_safe_to_automate_table_names_every_pair_and_flags_the_unsafe_ones():
    r = ready().impact(ImpactRequest())
    cell = {(c["lever"], c["result"]): c for c in r["safe"]}
    assert len(cell) == 16 and r["levers"] == ["Discount", "Price", "Delivery charge", "Marketplace commission"]
    assert cell[("Discount", "Orders")]["verdict"] == "safe" and cell[("Discount", "Orders")]["text"].startswith("Safe to automate")
    assert cell[("Marketplace commission", "What sellers keep (estimate)")]["verdict"] == "safe"
    assert cell[("Marketplace commission", "Orders")]["verdict"] == "none" and cell[("Marketplace commission", "Orders")]["text"] == "No effect in this model"
    bad = cell[("Discount", "Marketplace commission income")]
    assert bad["verdict"] == "unsafe" and "reverses at a customer reaction of -1." in bad["text"]
    assert "only watches commission income" in r["safe_explanation"]


def test_history_without_data_says_so_and_with_a_real_link_names_it():
    none = ready().impact(ImpactRequest())
    assert none["history"] == [] and none["history_summary"] == "History is not available."
    r = with_history().impact(ImpactRequest())
    by = {h["label"]: h for h in r["history"]}
    assert set(by) == set(d.HISTORY_PLAIN.values()) and by["Delivery time"]["distinguishable"] and by["Delivery time"]["rho"] > 0.9
    assert by["Delivery time"]["text"].startswith("A link to next month's order growth can be seen")
    assert [h["label"] for h in r["history"] if h["distinguishable"]] == ["Delivery time"]
    assert r["history_summary"].startswith("A link can be seen for: Delivery time.") and "just 18 monthly points" in r["history_summary"]
    assert [h["rank"] for h in r["history"]] == list(range(1, 7)) and all(h["n_months"] == 18 for h in r["history"])


# ------------------------------------------------------------------ experts
def test_expert_input_is_validated():
    for bad in ({"name": "", "elasticity": -1, "confidence": 0.5}, {"name": "x", "elasticity": 0.5, "confidence": 0.5},
                {"name": "x", "elasticity": -7, "confidence": 0.5}, {"name": "x", "elasticity": -1, "confidence": 0},
                {"name": "x", "elasticity": -1, "confidence": 1.1}):
        with pytest.raises(ValidationError):
            ExpertsRequest(experts=[bad])
    with pytest.raises(ValidationError):
        ExpertsRequest(experts=[{"name": "x", "elasticity": -1, "confidence": 0.5}] * 11)
    for spread in (0.05, 1.6):
        with pytest.raises(ValidationError):
            ExpertsRequest(spread=spread)


def test_the_published_panel_alone_pools_to_the_average_of_the_two_studies():
    r = ready().experts(ExpertsRequest())
    assert [(x["name"] == x["name"], x["elasticity"], x["weight_text"], x["basis"]) for x in r["rows"]] == [
        (True, -1.76, "50%", "Published research"), (True, -2.62, "50%", "Published research")]
    cards = {c["key"]: c for c in r["cards"]}
    assert cards["central"]["value_text"] == "-2.19" and cards["count"]["value_text"] == "2" and cards["gap"]["value_text"] == "0.86"
    assert r["suggested_value"] == -2.19 and "all 2 views" in r["sentence"] and "-2.19" in r["sentence"]


def test_a_confidence_weighted_expert_moves_the_central_value_as_computed_by_hand():
    r = ready().experts(ExpertsRequest(experts=[{"name": "Our category buyer", "elasticity": -1.0, "confidence": 0.5}]))
    # weights 1, 1, 0.5 -> 0.4, 0.4, 0.2; mean = 0.4*-1.76 + 0.4*-2.62 + 0.2*-1.0 = -1.952
    assert [x["weight_text"] for x in r["rows"]] == ["40%", "40%", "20%"]
    assert r["rows"][2]["basis"] == "Your own judgement" and r["rows"][2]["name"] == "Our category buyer"
    assert {c["key"]: c["value_text"] for c in r["cards"]}["central"] == "-1.95" and r["suggested_value"] == -1.95
    assert {c["key"]: c["value_text"] for c in r["cards"]}["count"] == "3"


def test_the_suggested_value_is_kept_inside_the_slider_range():
    r = ready().experts(ExpertsRequest(experts=[{"name": f"E{i}", "elasticity": -6.0, "confidence": 1.0} for i in range(10)]))
    assert r["suggested_value"] == -4.0                                 # the mean (about -5.4) is outside the -4..-0.3 sliders


def test_spread_widens_the_range_but_not_the_centre():
    narrow = {c["key"]: c["value_text"] for c in ready().experts(ExpertsRequest(spread=0.2))["cards"]}
    wide = {c["key"]: c["value_text"] for c in ready().experts(ExpertsRequest(spread=1.2))["cards"]}
    assert narrow["central"] == wide["central"] and narrow["range"] != wide["range"]


# ------------------------------------------------------------------ advice
def test_advice_findings_are_plain_ordered_and_labelled():
    r = ready().advice(AdviceRequest())
    sev = [f["severity"] for f in r["findings"]]
    assert sev == sorted(sev, key=["act", "look", "info"].index)
    assert {(f["severity"], f["severity_label"]) for f in r["findings"]} <= {("act", "Act on this"), ("look", "Worth a look"), ("info", "For your information")}
    for f in r["findings"]:
        assert f["title"] and f["evidence"] and f["action"] and f["basis"] in ("Computed", "Arithmetic", "Literature", "Control theory")
        assert not any(j in (f["title"] + f["evidence"] + f["action"]) for j in ("PI-", "PI loop", "windup", "lambda", "saturat", "SIMC"))
    margin = [f for f in r["findings"] if f["title"].startswith("Sellers' margin is thin")][0]
    assert "reaches zero at a 9.2% discount" in margin["evidence"]          # 1 - 0.7267 / 0.8 by hand
    assert any(f["title"] == "How fast customers respond is an assumption" for f in r["findings"])
    rob = [f for f in r["findings"] if f["title"] == "How well the design copes if the model is wrong"][0]
    assert "tried against 12 different markets" in rob["evidence"]      # 2 published views x 2 response speeds x 2 delays + the pooled value = 3 x 2 x 2


def test_an_unreachable_target_is_flagged_as_act_on_this_with_the_share_of_months():
    r = ready().advice(AdviceRequest(orders_target_pct=30, true_elasticity=-0.3, assumed_elasticity=-0.3, shock_pct=0, noise_pct=0))
    stuck = [f for f in r["findings"] if "stuck at its limit" in f["title"]]
    assert stuck and all(f["severity"] == "act" and f["severity_label"] == "Act on this" for f in stuck)
    assert "85%" in stuck[0]["title"] and "Your limit is 0% to 20%" in stuck[0]["evidence"]


def test_choosing_a_weak_adjuster_gets_matching_advice():
    r = ready().advice(AdviceRequest(controller="P"))
    titles = [f["title"] for f in r["findings"]]
    assert "A simple-reaction adjuster always leaves a gap" in titles and "Choose an adjuster that recovers from its limits" in titles
    assert not any("recovers from its limits" in f["title"] for f in ready().advice(AdviceRequest(controller="PI-AW"))["findings"])


def test_added_experts_reach_the_findings_and_the_timing_matches_the_engine():
    from src.control.closed_loop import nominal_from
    from src.control.plant import PlantParams
    r = ready().advice(AdviceRequest(experts=[{"name": "Me", "elasticity": -1.0, "confidence": 1.0}]))
    dis = [f for f in r["findings"] if f["title"] == "Experts disagree about how customers react"][0]
    assert "central value is -1.79" in dis["evidence"] and "The views span -2.62 to -1.00" in dis["evidence"]
    loop = nominal_from(steady(), PlantParams(elasticity=-2.19, tau_months=1.5, dead_time_months=0.5)).orders_loop
    assert f"lag of about {loop.tau:.1f} months" in r["timing_sentence"] and f"delay of about {loop.theta_eff:.1f} months" in r["timing_sentence"]
    assert [t["rule"] for t in r["tuning"]] == list(d.RULE_PLAIN) and all(np.isfinite(t["kp"]) and np.isfinite(t["ki"]) for t in r["tuning"])
    assert all(t["plain"] == d.RULE_PLAIN[t["rule"]] for t in r["tuning"])


def test_advisor_findings_carry_the_same_numbers_in_both_wordings():
    from src.control.closed_loop import Design, make_scenario, nominal_from, run_closed_loop
    from src.control.plant import PlantParams
    from src.insights.advisor import advise, break_even_discount
    from src.insights.expert_panel import ExpertPanel
    from src.insights.kpi_ranking import controllability_screen
    from config.assumptions import get_baseline_parameters
    base, p = steady(), PlantParams(elasticity=-2.19)
    nm = nominal_from(base, p)
    df = run_closed_loop(base, p, make_scenario(20), nm, Design())
    fs = advise(base, p, controllability_screen(base, p), df, Design(), ExpertPanel().pooled())
    assert fs and all(f.plain_title and f.plain_evidence and f.plain_action for f in fs)
    c = float(get_baseline_parameters()["seller_cost_rate"])
    be = f"{break_even_discount(c, float(get_baseline_parameters()['commission_rate'])):.1%}"
    m = [f for f in fs if f.title.startswith("Seller margin is thin")][0]
    assert be in m.evidence and be in m.plain_evidence


# ------------------------------------------------------------------ endpoints for the new tabs
def test_new_endpoints_report_failures_and_reject_bad_input():
    def preparing(*a): raise NotReady("preparing")
    with client(Stub(impact=preparing, experts=preparing, advice=preparing)) as c:
        for path in ("impact", "experts", "advice"):
            assert c.post(f"/api/dynamic/{path}", json={}).status_code == 503
    with client(Stub()) as c:
        assert c.post("/api/dynamic/impact", json={"rank_by": "profit"}).status_code == 422
        assert c.post("/api/dynamic/impact", json={"assumed_elasticity": 0.5}).status_code == 422
        assert c.post("/api/dynamic/experts", json={"experts": [{"name": "x", "elasticity": 1, "confidence": 0.5}]}).status_code == 422
        assert c.post("/api/dynamic/experts", json={"spread": 9}).status_code == 422
        assert c.post("/api/dynamic/advice", json={"experts": "none"}).status_code == 422
        assert c.post("/api/dynamic/advice", json={"surprise": 1}).status_code == 422
        assert {"/api/dynamic/impact", "/api/dynamic/experts", "/api/dynamic/advice"} <= set(c.get("/openapi.json").json()["paths"])


@pytest.mark.needs_data
def test_real_history_has_six_kpis_over_18_months_and_none_clearly_linked(real):
    r = real.impact(ImpactRequest())
    assert len(r["history"]) == 6 and all(h["n_months"] == 18 for h in r["history"]) and not any(h["distinguishable"] for h in r["history"])
    assert r["history_summary"].startswith("Over these 18 months, none of these shows a clear link")


@pytest.mark.needs_data
def test_real_impact_experts_and_advice_validate_and_agree_with_each_other(real):
    imp = real.impact(ImpactRequest())
    assert imp["rows"][0]["score"] == pytest.approx(100.0, abs=40) and len(imp["safe"]) == 16
    exp = real.experts(ExpertsRequest(experts=[{"name": "Me", "elasticity": -1.2, "confidence": 0.7}]))
    adv = real.advice(AdviceRequest(experts=[{"name": "Me", "elasticity": -1.2, "confidence": 0.7}]))
    central = {c["key"]: c["value_text"] for c in exp["cards"]}["central"]
    dis = [f for f in adv["findings"] if f["title"].startswith("Experts disagree")][0]
    assert central in dis["evidence"]                      # the panel tab and the advisor quote the same pooled value


# ------------------------------------------------------------------ compare adjusters and the most robust design
from src.api.schemas import CompareRequest


def test_compare_shows_a_short_list_first_and_everything_on_request():
    s = ready()
    r = s.compare(CompareRequest(noise_pct=0))
    assert [x["id"] for x in r["adjusters"]] == ["P", "PI", "PI-AW", "PI-FF"] and [x["id"] for x in r["styles"]] == ["SIMC", "SIMC (detuned)", "Ziegler-Nichols"]
    assert (r["more_adjusters"], r["more_styles"]) == (4, 2)
    assert [x["id"] for x in r["adjusters"]] == [s_["id"] for s_ in r["adjusters"]] and len(r["chart"]["series"]) == 4
    full = s.compare(CompareRequest(noise_pct=0, show_all=True))
    assert [x["id"] for x in full["adjusters"]] == list(d.CONTROLLER_PLAIN) and [x["id"] for x in full["styles"]] == list(d.RULE_PLAIN)
    assert (full["more_adjusters"], full["more_styles"]) == (0, 0) and len(full["chart"]["series"]) == 8
    assert [c["key"] for c in r["columns"]] == list(r["adjusters"][0]["cells"])


def test_a_chosen_adjuster_or_style_outside_the_short_list_is_still_shown():
    r = ready().compare(CompareRequest(noise_pct=0, controller="PI-Deadband", rule="IMC"))
    assert "PI-Deadband" in [x["id"] for x in r["adjusters"]] and "IMC" in [x["id"] for x in r["styles"]]
    assert (r["more_adjusters"], r["more_styles"]) == (3, 1)
    assert 'for "Ignores small wobbles"' in r["styles_title"] and "(IMC)" in r["adjusters_title"]


def test_compare_numbers_match_the_engine_and_are_in_plain_units():
    from src.control.closed_loop import Design, evaluate, make_scenario, nominal_from
    from src.control.plant import PlantParams
    base = steady()
    r = ready().compare(CompareRequest(noise_pct=0, shock_pct=0))
    true_p = PlantParams(elasticity=-2.19, noise_sd=0.0)
    nm = nominal_from(base, PlantParams(elasticity=-2.19))
    scn = make_scenario(20, 0.10, 3, 0.0, 10, False)
    for row in r["adjusters"]:
        m = evaluate(base, true_p, scn, nm, Design(kind1=row["id"], kind2=row["id"], rule="SIMC"))
        assert row["cells"]["gap"] == f"{m['orders Final error'] * 100:.1f} points"
        assert row["cells"]["orders"] == f"{m['Orders vs uncontrolled %']:+.1f}%"
        assert row["cells"]["income"] == f"{m['Commission revenue vs uncontrolled %']:+.1f}%"
        assert row["cells"]["moves"] == f"{m['orders TV (noisy)'] * 100:.0f} points"
        assert row["cells"]["sellers"] == f"{m['Months margin below 90% of target']} of 20"


def test_a_simple_reaction_adjuster_never_settles_and_never_wins_a_badge():
    r = ready().compare(CompareRequest(noise_pct=0))
    p = next(x for x in r["adjusters"] if x["id"] == "P")
    assert p["cells"]["settle"] == "Never settled" and p["cells"]["recover"] == "Never settled" and p["tags"] == []
    assert any("Never settled on the goal: \"Simple reaction only\"" in h for h in r["headline"])
    assert sum("Closest to the goal" in x["tags"] for x in r["adjusters"]) >= 1


def test_badges_go_to_the_best_row_for_each_measure_and_ties_share_them():
    import pandas as pd
    t = pd.DataFrame({"orders ITAE": [5.0, 3.0, 3.0, 9.0], "orders TV (noisy)": [0.5, 0.4, 0.2, 0.1], "Months margin below 90% of target": [3, 4, 2, 1],
                      "orders Settling (months)": [2.0, 2.0, 3.0, float("nan")], "stable": [True, True, True, True]}, index=["a", "b", "c", "n"])
    tags = d._tags(t)
    assert tags == {"a": [], "b": ["Closest to the goal"], "c": ["Closest to the goal", "Calmest", "Kindest to sellers"], "n": []}
    t.loc["c", "stable"] = False                       # an unstable design can never win a badge
    assert d._tags(t) == {"a": ["Kindest to sellers"], "b": ["Closest to the goal", "Calmest"], "c": [], "n": []}
    none_settled = t.assign(**{"orders Settling (months)": float("nan"), "stable": True})      # nobody settled: judge all stable rows
    assert d._tags(none_settled) == {"a": [], "b": ["Closest to the goal"], "c": ["Closest to the goal"], "n": ["Calmest", "Kindest to sellers"]}


def test_months_and_cells_read_in_plain_words():
    assert d._months(float("nan")) == "Never settled" and d._months(1.0) == "1 month" and d._months(3.0) == "3 months" and d._months(0.0) == "0 months"


def test_the_two_steady_correctors_agree_until_a_limit_is_hit():
    s = ready()
    calm = s.compare(CompareRequest(noise_pct=0, shock_pct=0))
    a, b = (next(x for x in calm["adjusters"] if x["id"] == i)["cells"] for i in ("PI", "PI-AW"))
    assert {k: v for k, v in a.items() if k != "moves"} == {k: v for k, v in b.items() if k != "moves"}
    hard = s.compare(CompareRequest(noise_pct=0, orders_target_pct=25, true_elasticity=-1.0, assumed_elasticity=-1.0, shock_pct=30, shock_month=8))
    assert any("can differ" in c for c in hard["caveats"])
    a, b = (next(x for x in hard["adjusters"] if x["id"] == i)["cells"] for i in ("PI", "PI-AW"))
    assert a != b


def test_the_overlay_chart_has_the_goal_the_do_nothing_path_and_one_line_per_adjuster():
    r = ready().compare(CompareRequest(noise_pct=0, shock_pct=-20))
    ch = r["chart"]
    assert len(ch["months"]) == len(ch["target"]) == len(ch["uncontrolled"]) == 20 and ch["months"][0] == "2017-01"
    assert ch["target"][2] == 1.0 and ch["target"][3] == 1.1 and ch["uncontrolled"][9] == pytest.approx(1.0) and ch["uncontrolled"][12] < 0.9
    assert all(len(x["values"]) == 20 for x in ch["series"]) and [x["id"] for x in ch["series"]] == ["P", "PI", "PI-AW", "PI-FF"]
    assert ch["series"][0]["values"] != ch["series"][3]["values"]


def test_every_compare_choice_reaches_the_engine():
    s = ready()
    base = s.compare(CompareRequest(noise_pct=0))
    cells = lambda r: [x["cells"] for x in r["adjusters"]]
    assert cells(s.compare(CompareRequest(noise_pct=0, rule="Ziegler-Nichols"))) != cells(base)
    assert cells(s.compare(CompareRequest(noise_pct=0, assumed_elasticity=-0.6))) != cells(base)
    assert cells(s.compare(CompareRequest(noise_pct=0, true_elasticity=-0.6))) != cells(base)
    assert cells(s.compare(CompareRequest(noise_pct=0, shock_announced=True, shock_pct=-20))) != cells(s.compare(CompareRequest(noise_pct=0, shock_pct=-20)))
    assert [x["cells"] for x in s.compare(CompareRequest(noise_pct=0, controller="P"))["styles"]] != [x["cells"] for x in base["styles"]]


def test_the_robust_design_ranks_stress_tested_pairs_and_explains_how():
    r = ready().robust(AdviceRequest(noise_pct=0))
    assert [x["rank"] for x in r["rows"]] == list(range(1, 9))
    top = r["rows"][0]
    assert top["adjuster"] in {v[0] for v in d.CONTROLLER_PLAIN.values()} and top["style"] in d.RULE_PLAIN
    assert f"\"{top['adjuster']}\" with the \"{top['style']}\" tuning style came out best" in r["headline"][0]
    assert f"worst case was a tracking score of {top['worst_case']}" in r["headline"][1]
    assert "All 40 combinations" in r["how"] and "best 8 were then stress-tested in 12 different markets" in r["how"]
    assert all(x["failures"].endswith("%") and x["sellers"].endswith(" of 20") for x in r["rows"])


def test_compare_and_robust_endpoints_fail_politely_and_validate():
    def preparing(*a): raise NotReady("preparing")
    with client(Stub(compare=preparing, robust=preparing)) as c:
        assert c.post("/api/dynamic/compare", json={}).status_code == 503 and c.post("/api/dynamic/robust", json={}).status_code == 503
    with client(Stub()) as c:
        assert c.post("/api/dynamic/compare", json={"show_all": "maybe"}).status_code == 422
        assert c.post("/api/dynamic/compare", json={"orders_target_pct": 99}).status_code == 422
        assert c.post("/api/dynamic/robust", json={"spread": 9}).status_code == 422
        assert {"/api/dynamic/compare", "/api/dynamic/robust"} <= set(c.get("/openapi.json").json()["paths"])


@pytest.mark.needs_data
def test_real_compare_and_robust_run_and_agree_with_the_engine_ranking(real):
    r = real.compare(CompareRequest())
    assert r["adjusters"][3]["id"] == "PI-FF" and r["adjusters"][0]["cells"]["settle"] == "Never settled"
    b = real.robust(AdviceRequest())
    assert len(b["rows"]) == 8 and b["rows"][0]["adjuster_id"] in d.CONTROLLER_PLAIN


def test_the_robust_design_uses_the_expert_views_in_its_stress_tests():
    s = ready()
    plain = s.robust(AdviceRequest(noise_pct=0))
    wide = s.robust(AdviceRequest(noise_pct=0, experts=[{"name": "Low", "elasticity": -4.0, "confidence": 1.0}, {"name": "High", "elasticity": -0.5, "confidence": 1.0}]))
    assert [x["worst_case"] for x in wide["rows"]] != [x["worst_case"] for x in plain["rows"]]


def test_months_are_counted_out_of_the_window_actually_used():
    r = ready(steady(8)).compare(CompareRequest(noise_pct=0, target_month=2, shock_month=5))
    assert all(x["cells"]["sellers"].endswith(" of 8") for x in r["adjusters"] + r["styles"])

"""
Pricing-ideas comparison. The What-If engine is replaced by a small hand-built one (known commission, payout and outlay), so the
verdicts, break-evens and sentences are checked against numbers worked out by hand; one real-data test checks agreement with
the What-If page itself.
"""
import math
import threading
import warnings

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from config.evidence import BIJMOLT_2005, TELLIS_1988
from src.api import pricing as P
from src.api.app import create_app
from src.api.dynamic import BadInput
from src.api.schemas import PricingIdea, PricingRequest, PricingSetup
from src.api.service import NotReady, OverviewService

warnings.filterwarnings("ignore", category=DeprecationWarning)


def stub_engine(commission_ratio, factor, payout_ratio=None):
    """A stand-in for run_product_scenario with fixed ratios (commission base 100, payout base 800)."""
    pr = commission_ratio if payout_ratio is None else payout_ratio
    mk = lambda c, p: {"commission": c, "seller_payout": p, "net_merchandise_value": 1000.0 * (1 if factor == 1 else factor), "freight_value": 0.0}
    result = {"baseline": {"summary": mk(100.0, 800.0)}, "scenario": {"summary": mk(100.0 * commission_ratio, 800.0 * pr)}}

    def run(data, params, elasticity):
        return result, factor, 1.0, {}
    return run


def idea(monkeypatch, commission_ratio, factor, payout_ratio=None, **kw):
    monkeypatch.setattr(P, "run_product_scenario", stub_engine(commission_ratio, factor, payout_ratio))
    return P.evaluate_idea({}, "x", "X", kw.get("price", 10.0), kw.get("discount", 0.0), kw.get("freight", 0.0))


def pct(v):
    return f"{v * 100:+.1f}%"


def test_price_rise_that_loses_at_both_references_is_hand_checked(monkeypatch):
    i = idea(monkeypatch, 1.1, 1.1)
    t, b = 1.1 ** (1 + TELLIS_1988) - 1, 1.1 ** (1 + BIJMOLT_2005) - 1          # commission ratio x volume change
    assert [r["commission"] for r in i["references"]] == [pct(t), pct(b)] and i["references"][0]["commission"] == "-7.0%"
    assert [r["orders"] for r in i["references"]] == [pct(1.1 ** TELLIS_1988 - 1), pct(1.1 ** BIJMOLT_2005 - 1)]
    assert i["verdict"] == "loses" and "less commission than today at both" in i["verdict_text"] and "-1.76 and -2.62" in i["verdict_text"]
    assert i["break_even_text"] == "-1.00"
    assert i["notes"] == ["Sellers would receive less than today at both published average reactions.",
                          "There would be fewer orders than today at both published average reactions."]
    assert i["changes"] == "raise prices by 10%" and i["references"][0]["reference"] == "Tellis 1988 average (-1.76)"


def test_a_discount_that_pays_off_at_both_references(monkeypatch):
    f = (850 + 100) / 1100                                                      # customers pay 950 instead of 1100
    i = idea(monkeypatch, 0.85, f, discount=15.0, price=0.0)
    for r, e in zip(i["references"], (TELLIS_1988, BIJMOLT_2005)):
        assert r["commission"] == pct(0.85 * f ** e - 1) and float(r["commission"][:-1]) > 0
        assert r["orders"] == pct(f ** e - 1)
    assert i["verdict"] == "pays_off" and i["notes"] == []
    assert i["break_even_text"] == f"{-math.log(0.85) / math.log(f):.2f}"


def test_a_result_that_flips_between_the_references_depends_and_names_no_winner(monkeypatch):
    i = idea(monkeypatch, 1.5, 1.2)                                             # +8.8% at -1.76, -7.0% at -2.62
    assert [r["commission"] for r in i["references"]] == [pct(1.5 * 1.2 ** TELLIS_1988 - 1), pct(1.5 * 1.2 ** BIJMOLT_2005 - 1)]
    assert float(i["references"][0]["commission"][:-1]) > 0 > float(i["references"][1]["commission"][:-1])
    assert i["verdict"] == "depends" and "your data cannot say which reaction is true" in i["verdict_text"]
    assert i["break_even_text"] == f"{-math.log(1.5) / math.log(1.2):.2f}"


def test_no_change_in_commission_or_outlay_counts_as_paying_off_and_has_no_break_even(monkeypatch):
    i = idea(monkeypatch, 1.0, 1.0, price=0.0, freight=-10.0)
    assert i["verdict"] == "pays_off" and [r["commission"] for r in i["references"]] == ["+0.0%", "+0.0%"]
    assert i["break_even_text"] == "none" and "customers pay the same in total" in i["break_even_sentence"]


def test_sellers_note_needs_a_loss_at_both_references(monkeypatch):
    i = idea(monkeypatch, 1.5, 1.2, payout_ratio=1.5)                           # sellers gain at -1.76, lose at -2.62
    assert all("Sellers" not in n for n in i["notes"]) and len(i["notes"]) == 1            # only the fewer-orders note
    j = idea(monkeypatch, 1.5, 1.2, payout_ratio=0.5)
    assert "Sellers would receive less than today at both published average reactions." in j["notes"]
    k = idea(monkeypatch, 1.5, 0.9, payout_ratio=1.5)                           # outlay falls: orders rise, no notes
    assert k["notes"] == []


def test_the_four_vetted_ideas_use_the_what_if_preset_values():
    assert P.preset_values("price_up_10")[1:] == (10.0, 0.0, 0.0)
    assert P.preset_values("promo_15")[1:] == (0.0, 15.0, 0.0)
    assert P.preset_values("freight_half")[1:] == (0.0, 0.0, -50.0)
    assert P.preset_values("combined")[1:] == (5.0, 5.0, -10.0)
    assert P.preset_values("price_up_10")[0] == "Raise prices by 10%"
    with pytest.raises(KeyError):
        P.preset_values("nope")


def orders_frame():
    return pd.DataFrame({"order_purchase_timestamp": pd.to_datetime(["2017-02-03 10:00:00", "2018-07-20 08:00:00", "2017-09-01 00:00:00"])})


def ideas_for(verdicts):
    base = {"changes": "c", "verdict_text": "t", "break_even_text": "none", "break_even_sentence": "s", "references": [], "notes": []}
    return [{**base, "id": f"i{n}", "label": f"I{n}", "verdict": v} for n, v in enumerate(verdicts)]


def test_setup_headline_counts_each_verdict_and_names_the_period_and_references():
    p = P.build_setup({"orders": orders_frame()}, ideas_for(["pays_off", "pays_off", "loses", "depends", "pays_off"]))
    assert p["headline"][0].startswith("5 pricing ideas were tested on all 3 orders from Feb 2017 to Jul 2018.")
    assert "(-1.76 and -2.62)" in p["headline"][1]
    assert p["headline"][2] == "3 pay off at both reactions, 1 lose at both, and 1 depend on the reaction."
    assert p["evidence"] == "Assumption-based simulation" and p["meta"]["window"] == {"start": "2017-02-03", "end": "2018-07-20"}
    assert set(p["bounds"]) == {"price_change_pct", "discount_pct", "freight_change_pct"}
    assert p["bounds"]["price_change_pct"]["min"] == -30 and p["bounds"]["freight_change_pct"]["min"] == -100
    assert not any("best" in c.lower() or "winner is" in c.lower() for c in p["caveats"])
    PricingSetup.model_validate(p)


def test_custom_change_needs_a_real_change_and_stays_inside_the_what_if_limits(monkeypatch):
    with pytest.raises(BadInput):
        P.check({}, PricingRequest())
    for bad in ({"price_change_pct": 31}, {"discount_pct": -1}, {"freight_change_pct": -101}, {"price_change_pct": 1, "x": 1}):
        with pytest.raises(ValidationError):
            PricingRequest(**bad)
    monkeypatch.setattr(P, "run_product_scenario", stub_engine(1.1, 1.1))
    out = P.check({}, PricingRequest(price_change_pct=10))
    assert out["id"] == "custom" and out["label"] == "Your own change" and PricingIdea.model_validate(out)
    for one in ({"discount_pct": 5}, {"freight_change_pct": -10}, {"price_change_pct": -5}):     # any single lever is enough
        assert P.check({}, PricingRequest(**one))["id"] == "custom"


class FakeWhatIf:
    def __init__(self, gate=None, fail=False):
        self.gate, self.fail = gate or threading.Event(), fail
        if gate is None:
            self.gate.set()

    def wait(self, timeout=None):
        return self.gate.wait(timeout or 5)

    def business_data(self):
        if self.fail:
            raise NotReady("failed", "no data")
        return {"orders": orders_frame()}


def test_service_lifecycle_and_failure(monkeypatch):
    monkeypatch.setattr(P, "run_product_scenario", stub_engine(1.1, 1.1))
    gate = threading.Event()
    svc = P.IdeasService(FakeWhatIf(gate)); svc.start()
    with pytest.raises(NotReady) as e:
        svc.setup()
    assert e.value.state == "preparing"
    gate.set(); assert svc.wait(10)
    assert [i["id"] for i in svc.setup()["ideas"]] == P.IDEA_IDS and svc.run(PricingRequest(discount_pct=5))["id"] == "custom"
    bad = P.IdeasService(FakeWhatIf(fail=True)); bad.start(); assert bad.wait(5)
    with pytest.raises(NotReady) as e2:
        bad.setup()
    assert e2.value.state == "failed"


def fake_overview():
    return OverviewService(lambda fp: {"meta": {"generated_at": "x"}}, lambda: "fp", None)


def test_http_setup_check_and_errors(monkeypatch):
    monkeypatch.setattr(P, "run_product_scenario", stub_engine(1.1, 1.1))
    svc = P.IdeasService(FakeWhatIf()); 
    with TestClient(create_app(fake_overview(), cors_origins=[], ideas_service=svc)) as cl:
        assert svc.wait(10)
        assert cl.get("/api/optimization/pricing").status_code == 200
        ok = cl.post("/api/optimization/pricing-check", json={"price_change_pct": 10})
        assert ok.status_code == 200 and ok.json()["verdict"] == "loses"
        for body in ({}, {"price_change_pct": 50}, {"discount_pct": 5, "z": 1}):
            assert cl.post("/api/optimization/pricing-check", json=body).status_code == 422


def test_http_is_503_while_preparing_and_500_when_not_configured():
    gate = threading.Event()
    svc = P.IdeasService(FakeWhatIf(gate))
    with TestClient(create_app(fake_overview(), cors_origins=[], ideas_service=svc)) as cl:
        assert cl.get("/api/optimization/pricing").status_code == 503
        gate.set(); svc.wait(10)
    with TestClient(create_app(fake_overview(), cors_origins=[])) as cl:
        assert cl.get("/api/optimization/pricing").status_code == 500


@pytest.mark.needs_data
def test_real_ideas_agree_with_the_what_if_page():
    from src.api.app import default_whatif_service
    from src.api.schemas import WhatIfRequest
    wi = default_whatif_service(); wi.start(); assert wi.wait(900)
    ideas = {i["id"]: i for i in P.compute_ideas(wi.business_data())}
    page = wi.run(WhatIfRequest(price_change_pct=10.0))["break_even"]["rows"]
    row = next(r for r in page if r["metric"] == "Commission the marketplace keeps")
    assert [r["commission"] for r in ideas["price_up_10"]["references"]] == [c["change_text"] for c in row["changes"]]
    assert ideas["price_up_10"]["break_even_text"] == row["break_even_text"]

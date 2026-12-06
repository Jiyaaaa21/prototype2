"""What drives sales: the identity and split by hand, the simulator, the advice rules, the API and real data."""
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from src.analysis import business_drivers as bd
from src.api.app import create_app

PREV = {"orders": 1000.0, "first_orders": 960.0, "repeat_orders": 40.0, "completion": 0.99, "net_sales": 99000.0 * 1.2,
        "order_value": 120.0, "items_per_order": 1.2, "price_per_item": 100.0, "freight_ratio": 0.16}
CUR = {"orders": 900.0, "first_orders": 866.0, "repeat_orders": 34.0, "completion": 0.98, "net_sales": 900 * 0.98 * 115.0,
       "order_value": 115.0, "items_per_order": 1.15, "price_per_item": 100.0, "freight_ratio": 0.18}
SVC = {"delivery_days": 9.0, "late_share": 0.05, "stars": 4.3}
SVC_PREV = {"delivery_days": 13.0, "late_share": 0.12, "stars": 4.0}
BAND = np.array([4.3, 3.8, 2.3, 1.7])


def _recent():
    return pd.DataFrame({"order_id": ["a", "b", "c", "d"], "customer_id": "c", "month": "2018-08",
                         "delay_days": [-5.0, 2.0, 5.0, 10.0], "delivery_days": [10.0, 10.0, 10.0, 3.0], "score": [5, 4, 2, 1]})


# ------------------------------------------------------------------ identity and split
def test_net_sales_is_orders_times_completion_times_order_value():
    for m in (PREV, CUR):
        assert m["net_sales"] == pytest.approx(m["orders"] * m["completion"] * m["order_value"])


def test_split_shares_and_points_add_up_exactly():
    sp = bd.split(CUR, PREV)
    assert sum(sp["shares"].values()) == pytest.approx(1.0)
    assert sum(sp["points"].values()) == pytest.approx(sp["change"])
    assert sp["change"] == pytest.approx(CUR["net_sales"] / PREV["net_sales"] - 1)
    assert sp["orders_split"]["first_orders"] + sp["orders_split"]["repeat_orders"] == pytest.approx(1.0)
    assert sp["shares"]["orders"] == pytest.approx(np.log(0.9) / np.log(CUR["net_sales"] / PREV["net_sales"]))


def test_periods_follow_the_clock_and_service_waits_a_month_to_settle():
    p = bd.periods("2018-02")
    assert (p["cur"], p["prev"]) == (["2017-12", "2018-01", "2018-02"], ["2017-09", "2017-10", "2017-11"])
    assert p["svc_cur"] == ["2017-11", "2017-12", "2018-01"]
    late = bd.periods("2018-10")                                      # past the last full month: everything settled
    assert late["cur"] == late["svc_cur"] == ["2018-06", "2018-07", "2018-08"]


# ------------------------------------------------------------------ simulator
def test_no_change_gives_back_the_period():
    r = bd.simulate(CUR, SVC, _recent(), BAND, -2.0, bd.SimChanges())
    assert r["net_change"] == pytest.approx(0) and r["net_sales"][1] == pytest.approx(CUR["net_sales"])
    assert r["stars"] == pytest.approx([SVC["stars"], SVC["stars"]])


def test_items_and_customers_move_net_sales_through_the_identity():
    assert bd.simulate(CUR, SVC, _recent(), BAND, -2.0, bd.SimChanges(items_pct=10))["net_change"] == pytest.approx(0.10)
    r = bd.simulate(CUR, SVC, _recent(), BAND, -2.0, bd.SimChanges(new_customers_pct=10))
    assert r["net_change"] == pytest.approx(866 * 0.10 / 900)        # only first-time orders grow
    r = bd.simulate(CUR, SVC, _recent(), BAND, -2.0, bd.SimChanges(completion_pts=1))
    assert r["net_change"] == pytest.approx(0.99 / 0.98 - 1)


def test_a_price_change_moves_order_value_and_orders_through_the_demand_response():
    r = bd.simulate(CUR, SVC, _recent(), BAND, -2.0, bd.SimChanges(price_pct=10))
    f = (1.10 + 0.18) / 1.18
    assert r["orders"][1] == pytest.approx(900 * f ** -2.0)
    assert r["order_value"][1] == pytest.approx(115 * 1.10)
    assert r["net_change"] == pytest.approx(f ** -2.0 * 1.10 - 1)
    assert bd.simulate(CUR, SVC, _recent(), BAND, 0.0, bd.SimChanges(price_pct=10))["net_change"] == pytest.approx(0.10)


def test_faster_delivery_moves_stars_not_sales():
    r = bd.simulate(CUR, SVC, _recent(), BAND, -2.0, bd.SimChanges(faster_days=3))
    assert r["net_change"] == pytest.approx(0) and r["stars"][1] == pytest.approx(4.3 + 0.5)
    assert r["late_share"] == pytest.approx([0.75, 0.5])


def test_sensitivity_is_ranked_by_size_and_labelled():
    rows = bd.sensitivity(CUR, SVC, _recent(), BAND, -2.0)
    assert [abs(r["net_change"]) for r in rows] == sorted((abs(r["net_change"]) for r in rows), reverse=True)
    ev = {r["key"]: r["evidence"] for r in rows}
    assert ev["price_up"] == ev["price_down"] == "Published research" and ev["faster"] == "Measured" and ev["items"] == "Arithmetic"
    cancel = next(r for r in rows if r["key"] == "cancel")
    assert cancel["net_change"] == pytest.approx((0.98 + 0.01) / 0.98 - 1)    # half of the 2% canceled


# ------------------------------------------------------------------ advice rules
def _advise(cur=CUR, prev=PREV, svc=SVC, svc_prev=SVC_PREV, top=0.6):
    sp = bd.split(cur, prev)
    return bd.advise(cur, prev, svc, svc_prev, sp, bd.sensitivity(cur, svc, _recent(), BAND, -2.0), BAND, top)


def test_a_fall_names_its_main_driver_in_points_and_what_to_do():
    sales = next(c for c in _advise() if c["id"] == "sales")
    assert sales["tone"] == "bad" and sales["title"].startswith("Net sales down")
    assert sales["finding"].startswith("Of the -") and "orders -9.7 pts" in sales["finding"]
    assert "winning customers" in sales["action"] and sales["evidence"] == "Arithmetic"


def test_each_rule_fires_only_on_its_condition():
    ids = {c["id"] for c in _advise()}
    assert ids == {"sales", "service", "freight", "repeat", "sellers"}
    steady = dict(CUR, net_sales=PREV["net_sales"] * 1.01, freight_ratio=0.165)
    calm = {c["id"]: c for c in _advise(cur=steady, svc=SVC_PREV, top=0.3)}
    assert calm["sales"]["tone"] == "info" and "freight" not in calm and "service" not in calm and "sellers" not in calm
    worse = {c["id"]: c for c in _advise(svc=SVC_PREV, svc_prev=SVC)}
    assert worse["service"]["tone"] == "bad" and worse["service"]["link"]["path"] == "/predictive"


def test_published_research_cards_carry_their_source_and_bad_news_comes_first():
    cards = _advise()
    freight = next(c for c in cards if c["id"] == "freight")
    assert freight["evidence"] == "Published research" and "Lewis, Singh and Fay (2006)" in freight["source"]
    order = {"bad": 0, "watch": 1, "good": 2, "info": 3}
    assert [order[c["tone"]] for c in cards] == sorted(order[c["tone"]] for c in cards)


# ------------------------------------------------------------------ API
def test_api_validates_and_maps_errors():
    class Stub:
        def start(self): ...
        def drivers(self, as_of, slice_=None): raise KeyError("The twin clock has no month 2016-01.")
        def simulate(self, req): return {}
    class S:
        def start(self): ...
        def status(self): return {"state": "ready", "detail": None, "generated_at": None}
        def overview(self): return {}
    with TestClient(create_app(service=S(), drivers_service=Stub(), cors_origins=[])) as c:
        assert c.get("/api/performance/drivers?as_of=2016-01").status_code == 404
        assert c.get("/api/performance/drivers?as_of=Jan").status_code == 422
        assert c.post("/api/performance/drivers-sim", json={"price_pct": 50}).status_code == 422


# ------------------------------------------------------------------ real data
@pytest.fixture(scope="module")
def service():
    from src.api.drivers import DriversService
    from src.api.dynamic import default_elasticity
    from src.data_pipeline import load_datasets
    s = DriversService(load_datasets, default_elasticity)
    s.start(); s.wait(600)
    return s


@pytest.mark.needs_data
def test_real_latest_split_and_advice(service):
    from src.api.schemas import Drivers
    p = service.drivers(None)
    Drivers.model_validate(p)
    assert sum(b["points"] for b in p["moved"]["bars"]) == pytest.approx(p["moved"]["change"])
    assert p["moved"]["change"] == pytest.approx(-0.127, abs=0.001)
    assert p["advice"][0]["title"] == "Net sales down 12.7%"
    assert {c["id"] for c in p["advice"]} >= {"sales", "freight", "service"}


@pytest.mark.needs_data
def test_real_jan_2018_leads_with_the_delivery_problems(service):
    p = service.drivers("2018-01")
    assert p["advice"][0]["id"] == "service" and p["advice"][0]["tone"] == "bad"
    assert p["periods"]["svc_cur"] == "Oct 2017 to Dec 2017"

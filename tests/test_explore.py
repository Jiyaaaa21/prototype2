"""Explore: slices, a chosen period against the one before, and one month in detail."""
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.api.explore import slice_data, slice_label


def _data():
    orders = pd.DataFrame({"order_id": ["o1", "o2", "o3"], "customer_id": ["c1", "c2", "c3"],
                           "order_status": "delivered", "order_purchase_timestamp": "2018-01-05"})
    items = pd.DataFrame({"order_id": ["o1", "o1", "o2", "o3"], "product_id": ["p1", "p2", "p1", "p2"],
                          "seller_id": ["s1", "s2", "s2", "s1"], "price": [10.0, 20.0, 30.0, 40.0]})
    products = pd.DataFrame({"product_id": ["p1", "p2"], "product_category_name": ["beleza_saude", "esporte"]})
    tr = pd.DataFrame({"product_category_name": ["beleza_saude", "esporte"], "product_category_name_english": ["health_beauty", "sports"]})
    customers = pd.DataFrame({"customer_id": ["c1", "c2", "c3"], "customer_state": ["SP", "RJ", "SP"]})
    sellers = pd.DataFrame({"seller_id": ["s1", "s2"], "seller_state": ["SP", "MG"]})
    reviews = pd.DataFrame({"order_id": ["o1", "o2", "o3"], "review_score": [5, 4, 1]})
    payments = pd.DataFrame({"order_id": ["o1", "o2", "o3"], "payment_value": [30.0, 30.0, 40.0]})
    return {"orders": orders, "items": items, "products": products, "translation": tr, "customers": customers,
            "sellers": sellers, "reviews": reviews, "payments": payments}


def test_no_filter_returns_the_data_unchanged():
    d = _data()
    assert slice_data(d) is d


def test_a_category_keeps_only_its_items_and_the_orders_that_have_them():
    s = slice_data(_data(), category="health_beauty")
    assert set(s["orders"]["order_id"]) == {"o1", "o2"}
    assert s["items"]["price"].sum() == 40.0                       # o1's sports item is left out
    assert set(s["reviews"]["order_id"]) == {"o1", "o2"}


def test_states_combine():
    s = slice_data(_data(), customer_state="SP", seller_state="SP")
    assert set(s["orders"]["order_id"]) == {"o1", "o3"}
    assert set(s["items"]["seller_id"]) == {"s1"}
    assert slice_label("health_beauty", "SP", None) == "Health beauty, customers in SP"


def test_api_validates_explore_inputs():
    from src.api.explore import BadExplore

    class Stub:
        def start(self): ...
        def month(self, m, a): raise BadExplore("Choose a month between Jan 2017 and Aug 2018.")
        def period(self, s, e, a): return {}
        def filters(self): return {}

    class S:
        def start(self): ...
        def status(self): return {"state": "ready", "detail": None, "generated_at": None}
        def overview(self): return {}
    with TestClient(create_app(service=S(), explore_service=Stub(), cors_origins=[])) as c:
        assert c.get("/api/explore/month?month=June").status_code == 422
        r = c.get("/api/explore/month?month=2019-01")
        assert r.status_code == 422 and "between" in r.json()["detail"]
        assert c.get("/api/explore/period?start=2018-01").status_code == 422


@pytest.fixture(scope="module")
def service():
    from src.api.explore import ExploreService
    from src.data_pipeline import load_datasets
    s = ExploreService(load_datasets)
    s.start(); s.wait(600)
    return s


@pytest.mark.needs_data
def test_real_period_matches_the_overview_comparison(service):
    """Jun to Aug 2018 against Mar to May 2018 is exactly the Overview's own latest comparison."""
    from src.api.schemas import ExPeriod
    p = service.period("2018-06", "2018-08", None)
    ExPeriod.model_validate(p)
    assert p["previous_label"] == "Mar 2018 to May 2018"
    gmv = next(k for k in p["kpis"] if k["key"] == "gmv")
    assert gmv["change"] == pytest.approx(-0.121, abs=0.002)          # the Overview shows -12.1%


@pytest.mark.needs_data
def test_real_month_and_clock(service):
    from src.api.explore import BadExplore
    from src.api.schemas import ExMonth
    m = service.month("2017-11", None)
    ExMonth.model_validate(m)
    assert next(k for k in m["kpis"] if k["key"] == "orders")["value"] == 7544
    assert len(m["categories"]) == 5 and sum(x["share"] for x in m["states"]) < 1
    with pytest.raises(BadExplore):
        service.month("2018-06", "2018-02")                          # after the clock month: not known yet


@pytest.mark.needs_data
def test_real_slice_performance(service):
    from src.api.schemas import Performance
    p = service.performance("health_beauty", "SP", None, "fp")
    Performance.model_validate(p)
    assert p["slice"]["label"] == "Health beauty, customers in SP" and p["slice"]["orders_recent"] > 300

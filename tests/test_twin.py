"""Live twin: the simulated monthly feed (no future data), the prediction record, the drift rule and the API."""
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.api.schemas import Twin
from src.api.service import NotReady, OverviewService
from src.api.twin import TwinService, twin_payload
from src.twin import feed
from src.twin.ledger import CAPS, TRACKED, at, build_ledger, likely_range, miss, summarise
from src.predict.outlook import outlook


# ------------------------------------------------------------------ feed: nothing from the future
def _data():
    orders = pd.DataFrame([
        # placed in March, delivered in March
        {"order_id": "a", "customer_id": "c1", "order_status": "delivered", "order_purchase_timestamp": "2018-03-02 10:00",
         "order_approved_at": "2018-03-02 11:00", "order_delivered_carrier_date": "2018-03-04", "order_delivered_customer_date": "2018-03-09",
         "order_estimated_delivery_date": "2018-03-20"},
        # placed in March, delivered in April: still on its way at the end of March
        {"order_id": "b", "customer_id": "c2", "order_status": "delivered", "order_purchase_timestamp": "2018-03-28 10:00",
         "order_approved_at": "2018-03-28 11:00", "order_delivered_carrier_date": "2018-04-01", "order_delivered_customer_date": "2018-04-05",
         "order_estimated_delivery_date": "2018-04-15"},
        # placed in April: does not exist at the end of March
        {"order_id": "c", "customer_id": "c3", "order_status": "delivered", "order_purchase_timestamp": "2018-04-03 10:00",
         "order_approved_at": "2018-04-03 11:00", "order_delivered_carrier_date": "2018-04-05", "order_delivered_customer_date": "2018-04-09",
         "order_estimated_delivery_date": "2018-04-20"},
        # delivered status with no date in the source: left as it is
        {"order_id": "d", "customer_id": "c4", "order_status": "delivered", "order_purchase_timestamp": "2018-03-05 10:00",
         "order_approved_at": None, "order_delivered_carrier_date": None, "order_delivered_customer_date": None,
         "order_estimated_delivery_date": "2018-03-25"},
    ])
    items = pd.DataFrame({"order_id": ["a", "b", "c", "d"], "price": [10.0, 20.0, 30.0, 40.0]})
    payments = pd.DataFrame({"order_id": ["a", "b", "c", "d"], "payment_value": [11.0, 21.0, 31.0, 41.0]})
    reviews = pd.DataFrame({"review_id": ["r1", "r2", "r3"], "order_id": ["a", "b", "c"], "review_score": [5, 1, 4],
                            "review_creation_date": ["2018-03-10", "2018-04-06", "2018-04-10"]})
    customers = pd.DataFrame({"customer_id": ["c1", "c2", "c3", "c4"], "customer_unique_id": ["u1", "u2", "u3", "u4"]})
    products = pd.DataFrame({"product_id": ["p"]})
    return {"orders": orders, "items": items, "payments": payments, "reviews": reviews, "customers": customers, "products": products}


def test_known_at_keeps_only_what_had_happened_by_month_end():
    d = _data()
    k = feed.known_at(d, "2018-03")
    o = k["orders"].set_index("order_id")
    assert set(o.index) == {"a", "b", "d"}                                        # the April order does not exist yet
    assert o.at["a", "order_status"] == "delivered" and o.at["a", "order_delivered_customer_date"] == "2018-03-09"
    assert o.at["b", "order_status"] == "shipped"                                 # delivered in April: on its way at end of March
    assert pd.isna(o.at["b", "order_delivered_customer_date"]) and pd.isna(o.at["b", "order_delivered_carrier_date"])
    assert o.at["b", "order_estimated_delivery_date"] == "2018-04-15"             # the estimate is known at purchase
    assert o.at["d", "order_status"] == "delivered"                               # no date in the source: unchanged
    assert set(k["items"]["order_id"]) == set(k["payments"]["order_id"]) == {"a", "b", "d"}
    assert list(k["reviews"]["review_id"]) == ["r1"]                              # r2 is written in April
    assert set(k["customers"]["customer_id"]) == {"c1", "c2", "c4"}
    assert k["products"] is d["products"]                                         # reference data passes through


def test_known_at_never_changes_the_input_and_a_later_month_sees_everything():
    d = _data()
    before = {key: v.copy() for key, v in d.items()}
    k = feed.known_at(d, "2018-04")
    for key in d:
        pd.testing.assert_frame_equal(d[key], before[key])
    assert len(k["orders"]) == 4 and len(k["reviews"]) == 3
    assert (k["orders"]["order_status"] == d["orders"]["order_status"]).all()


def test_clock_and_windows():
    d = _data()
    assert feed.data_end(d) == "2018-04"
    assert feed.resolve(None, d) == feed.resolve("latest", d) == "2018-04" and feed.resolve("2017-09", d) == "2017-09"
    assert feed.window_end("2017-09") == "2017-09" and feed.window_end("2018-10") == feed.RELIABLE_END
    stops = feed.clock_stops(d)
    assert stops[0] == feed.CLOCK_START and stops[-2] == feed.RELIABLE_END and stops[-1] == feed.LATEST
    assert pd.Timestamp("2018-02-28 23:59:59") < feed.cutoff("2018-02") < pd.Timestamp("2018-03-01")


def test_month_inflow_counts_what_arrived_in_the_month():
    assert feed.month_inflow(_data(), "2018-04") == {"orders": 1, "deliveries": 2, "reviews": 2}


# ------------------------------------------------------------------ the prediction record
MONTHS = [str(p) for p in pd.period_range("2017-01", "2018-08", freq="M")]


def _views(series: dict[str, list[float]], months=MONTHS) -> dict[str, pd.DataFrame]:
    """One view per as-of month; every view knows every month up to its own (the series never revise)."""
    full = pd.DataFrame({"month": months, **series})
    return {m: full[full["month"] <= m].reset_index(drop=True) for m in months}


def _linear():
    n = np.arange(len(MONTHS), dtype=float)
    return {"orders": 1000 + 100 * n, "net_gmv": 1e5 + 1e4 * n, "on_time_rate": 0.80 + 0.005 * n, "satisfaction": 3.9 + 0.01 * n}


def test_a_straight_line_is_forecast_exactly_and_always_in_range():
    ledger = build_ledger(_views(_linear()))
    for tr in summarise(at(ledger, "2018-08")):
        assert tr.typical_miss == pytest.approx(0, abs=1e-9) and tr.in_range == tr.recent == 6 and tr.alert is None
        assert all(p.method == "trend" for p in tr.scored)


def test_timing_settles_delivery_and_reviews_one_month_later():
    ledger = build_ledger(_views(_linear()))
    by = lambda k: [p for p in ledger if p.kpi == k]
    first = {k: by(k)[0] for k in ("orders", "on_time_rate")}
    # orders: 9 months of history (6 + 3 backtests) are known at Sep 2017, so the first forecast is for Oct 2017
    assert (first["orders"].made_at, first["orders"].month) == ("2017-09", "2017-10")
    # on-time: the latest settled month at as-of A is A - 1, so the first forecast (made at Oct 2017) is for Oct 2017
    assert (first["on_time_rate"].made_at, first["on_time_rate"].month) == ("2017-10", "2017-10")
    for p in ledger:
        assert p.scored_at is None or p.scored_at == str(pd.Period(p.made_at, "M") + 1)
        assert pd.Period(p.month, "M") <= pd.Period(feed.RELIABLE_END, "M")    # nothing forecast past the last full month


def test_a_forecast_only_uses_what_was_known_when_it_was_made():
    a = _linear()
    b = {k: v.copy() for k, v in a.items()}
    b["orders"][-1] = 99999                                                       # change only the last month
    la, lb = build_ledger(_views(a)), build_ledger(_views(b))
    fa = [(p.made_at, p.forecast) for p in la if p.kpi == "orders"]
    fb = [(p.made_at, p.forecast) for p in lb if p.kpi == "orders"]
    assert fa == fb                                                               # every forecast was made before Aug 2018 was known
    assert [p.actual for p in lb if p.kpi == "orders"][-1] == 99999               # ...and the last one is scored against it


def test_the_record_at_a_month_hides_later_forecasts_and_scores():
    ledger = build_ledger(_views(_linear()))
    seen = at(ledger, "2018-01")
    assert all(pd.Period(p.made_at, "M") <= pd.Period("2018-01", "M") for p in seen)
    pending = [p for p in seen if p.kpi == "orders" and not p.scored]
    assert [p.month for p in pending] == ["2018-02"]                              # made in Jan, scored in Feb
    assert next(p for p in ledger if p.kpi == "orders" and p.month == "2018-02").scored   # the full record has it scored


def test_drift_alert_needs_two_misses_in_a_row():
    one = _linear()
    one["orders"] = one["orders"].copy()
    i = MONTHS.index("2018-03")
    one["orders"][i] *= 1.6                                                       # one shock
    tr = {t.kpi.key: t for t in summarise(at(build_ledger(_views(one)), "2018-03"))}["orders"]
    assert tr.scored[-1].side == "above" and tr.alert is None
    two = _linear()
    two["orders"] = two["orders"].copy()
    two["orders"][i] *= 1.6
    two["orders"][i + 1] *= 1.6                                                   # two in a row
    tr = {t.kpi.key: t for t in summarise(at(build_ledger(_views(two)), "2018-04"))}["orders"]
    assert tr.alert is not None and [p.month for p in tr.alert] == ["2018-03", "2018-04"]


def test_likely_range_contains_the_forecast_and_rates_stay_possible():
    o = outlook(MONTHS[:12], [0.90, 0.95, 0.99, 0.93, 0.97, 0.99, 0.92, 0.98, 0.99, 0.94, 0.99, 0.99], 6)
    lo, hi = likely_range(TRACKED[2], o)
    assert lo <= o.forecast <= hi and hi <= CAPS["ratio"]
    rising = outlook(MONTHS[:12], list(np.arange(12) ** 2 + 100.0), 6)          # always under-forecast: misses all positive
    lo, hi = likely_range(TRACKED[0], rising)
    assert lo == pytest.approx(rising.forecast) and hi > rising.forecast


def test_miss_is_a_share_for_volumes_and_points_for_rates():
    ledger = build_ledger(_views(_linear()))
    p = next(p for p in ledger if p.kpi == "orders" and p.scored)
    p.actual = p.forecast * 1.1
    assert miss(TRACKED[0], p) == pytest.approx(0.1)
    q = next(p for p in ledger if p.kpi == "on_time_rate" and p.scored)
    q.actual = q.forecast + 0.02
    assert miss(TRACKED[2], q) == pytest.approx(0.02)


# ------------------------------------------------------------------ API
def _fake_bundle():
    stops = [{"key": "2018-07", "label": "Jul 2018"}, {"key": "latest", "label": "Latest"}]
    twin = lambda key, month: {"meta": {"version": "t", "dataset_fingerprint": "f"},
                               "clock": {"stops": stops, "as_of": key, "month": month, "label": month},
                               "inflow": {"month": month, "orders": 1, "deliveries": 1, "reviews": 1},
                               "summary": {"in_range": 0, "total": 0, "months": 6, "text": None}, "alerts": [], "kpis": []}
    return {"meta": {"generated_at": "x"}, "twin": {"2018-07": twin("2018-07", "2018-07"), "latest": twin("latest", "2018-10")},
            "overviews": {"2018-07": {"marker": "jul"}}}


class _Ready(OverviewService):
    def __init__(self, payload):
        super().__init__(build=lambda fp: payload, fingerprint=lambda: "fp")


def _client(bundle_service):
    class Stub:
        def start(self): ...
        def status(self): return {"state": "ready", "detail": None, "generated_at": None}
        def overview(self): return {"marker": "latest overview"}
    return TestClient(create_app(service=Stub(), twin_service=TwinService(bundle_service), cors_origins=[]))


def test_api_serves_each_clock_stop_and_rejects_others():
    svc = _Ready(_fake_bundle())
    with _client(svc) as c:
        svc.wait(5)
        r = c.get("/api/twin")
        assert r.status_code == 200 and r.json()["clock"]["as_of"] == "latest"
        assert c.get("/api/twin?as_of=2018-07").json()["clock"]["month"] == "2018-07"
        assert c.get("/api/twin?as_of=2016-01").status_code == 404
        assert c.get("/api/twin?as_of=July").status_code == 422


def test_overview_as_of_comes_from_the_twin_and_latest_from_the_overview_service():
    svc = _Ready(_fake_bundle())
    app = create_app(service=type("S", (), {"start": lambda self: None, "status": lambda self: {},
                                            "overview": lambda self: {"marker": "latest"}})(),
                     twin_service=TwinService(svc), cors_origins=[])
    svc.start(); svc.wait(5)
    tw = app.state.twin_service
    assert tw.overview("2018-07") == {"marker": "jul"}
    with pytest.raises(KeyError):
        tw.overview("2018-08")


def test_api_says_preparing_before_the_twin_is_built():
    slow = OverviewService(build=lambda fp: (_ for _ in ()).throw(RuntimeError("never")), fingerprint=lambda: "fp")
    tw = TwinService(slow)
    with pytest.raises(NotReady):
        tw.twin(None)


# ------------------------------------------------------------------ real data
@pytest.fixture(scope="module")
def real():
    from src.api.twin import build_views
    from src.data_pipeline import load_datasets
    d = load_datasets()
    views = build_views(d)
    return d, views, build_ledger(views)


@pytest.mark.needs_data
def test_real_latest_record_and_the_black_friday_drift(real):
    d, views, ledger = real
    latest = {t.kpi.key: t for t in summarise(at(ledger, feed.data_end(d)))}
    assert sum(t.in_range for t in latest.values()) == 18 and sum(t.recent for t in latest.values()) == 24
    assert not any(t.alert for t in latest.values())
    dec = {t.kpi.key: t for t in summarise(at(ledger, "2017-12"))}
    assert [p.month for p in dec["orders"].alert] == ["2017-11", "2017-12"]    # Black Friday, then the drop back
    assert dec["orders"].alert[0].side == "above" and dec["orders"].alert[1].side == "below"


@pytest.mark.needs_data
def test_real_views_never_count_a_delivery_before_it_happened(real):
    d, views, _ = real
    jul_at_jul = views["2018-07"].set_index("month").at["2018-07", "on_time_rate"]
    jul_at_oct = views["2018-10"].set_index("month").at["2018-07", "on_time_rate"]
    assert jul_at_jul != jul_at_oct                                               # late arrivals were not known in July
    for a, v in views.items():
        assert v["month"].max() <= a


@pytest.mark.needs_data
def test_real_payloads_meet_the_contract(real):
    d, views, ledger = real
    stops = feed.clock_stops(d)
    for s in ("2017-06", "2017-12", "latest"):
        p = twin_payload(s, d, views, ledger, stops, "fp")
        Twin.model_validate(p)
        assert all(r["month"] <= feed.RELIABLE_END for k in p["kpis"] for r in k["rows"])
    p = twin_payload("latest", d, views, ledger, stops, "fp")
    assert p["inflow"]["month"] == feed.RELIABLE_END and p["summary"]["text"] == "18 of 24 forecasts in range"

"""Forward simulation (T3) and the operations chain (T4): hand-checked numbers, the API contract, and real data."""
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.api.schemas import TwinForward, TwinForwardRequest
from src.twin import forward as fw
from src.twin import operations as ops
from src.twin.forward import Changes, NotEnoughHistory, baseline, project


# ------------------------------------------------------------------ operations: delivery -> satisfaction
def _orders(delays, took, scores):
    return pd.DataFrame({"order_id": [f"o{i}" for i in range(len(delays))], "customer_id": "c", "month": "2018-01",
                         "delay_days": delays, "delivery_days": took, "score": scores})


def test_bands_use_the_driver_analysis_edges():
    assert list(ops._band(np.array([-2, 0, 0.5, 3, 3.1, 7, 7.5]))) == [0, 0, 1, 1, 2, 2, 3]


def test_band_scores_are_the_measured_averages_and_fill_an_empty_band():
    o = _orders([-1, -2, 1, 10], [5, 5, 5, 20], [5, 4, 3, 1])
    assert list(ops.band_scores(o)) == [4.5, 3.0, 3.0, 1.0]           # band 2 (3-7 days) is empty: takes band 1's score


def test_deliver_faster_rebands_orders_and_shifts_scores_by_band_averages():
    o = _orders([-5, 2, 5, 10], [10, 10, 10, 3], [5, 4, 2, 1])
    band = np.array([4.3, 3.8, 2.3, 1.7])
    r = ops.deliver_faster(o, 3, band)
    # new delays: -8, -1, 2, and 10 - 2 = 8 (the last order took 3 days, so it can only be 2 days faster)
    assert (r.on_time_base, r.on_time_new) == (0.25, 0.5)
    assert (r.late_share_base, r.late_share_new) == (0.75, 0.5)
    # band moves: 0->0, 1->0 (+0.5), 2->1 (+1.5), 3->3 (0)  => mean +0.5
    assert r.satisfaction_shift == pytest.approx((0 + 0.5 + 1.5 + 0) / 4)
    none = ops.deliver_faster(o, 0, band)
    assert none.on_time_new == none.on_time_base and none.satisfaction_shift == 0


def test_unreviewed_orders_count_for_on_time_but_not_for_satisfaction():
    o = _orders([2, 2], [10, 10], [np.nan, 4])
    r = ops.deliver_faster(o, 3, np.array([4.0, 3.0, 2.0, 1.0]))
    assert r.on_time_new == 1.0 and r.satisfaction_shift == pytest.approx(1.0)


# ------------------------------------------------------------------ operations: satisfaction -> repeat -> orders
def test_repeat_link_settings():
    facts = ops.RepeatFacts(0.032, -0.12)
    assert ops.link_effect("measured", facts) == 0
    assert ops.link_effect("olist", facts) == -0.12
    assert ops.link_effect("olist", ops.RepeatFacts(0.03, 0.05)) == 0       # a positive gap is never used as a benefit of lateness
    assert ops.link_effect("literature", facts) == pytest.approx(1 / 1.0722 - 1)
    with pytest.raises(ValueError):
        ops.link_effect("guess", facts)


def test_extra_repeat_orders_spread_over_the_next_six_months():
    facts = ops.RepeatFacts(0.05, -0.2)
    out = ops.extra_repeat_orders(np.array([1000.0, 0, 0, 0, 0, 0, 0, 0]), 0.1, facts, -0.2)
    gained = 1000 * 0.1 * 0.05 * 0.2                                       # 1 repeat order in total
    assert out[0] == 0 and list(out[1:7]) == pytest.approx([gained / 6] * 6) and out[7] == 0
    assert ops.extra_repeat_orders(np.array([1000.0, 1000.0]), 0.1, facts, 0.0).sum() == 0
    assert ops.extra_repeat_orders(np.array([1000.0, 0.0]), 0.1, facts, -0.2).sum() == pytest.approx(gained / 6)  # beyond the horizon: dropped


# ------------------------------------------------------------------ forward baseline and changes
MONTHS = [str(p) for p in pd.period_range("2017-01", "2018-08", freq="M")]


def _view(last="2018-08"):
    n = np.arange(len(MONTHS), dtype=float)
    v = pd.DataFrame({"month": MONTHS, "orders": 1000 + 100 * n, "net_gmv": 1e5 + 1e4 * n,
                      "on_time_rate": 0.80 + 0.005 * n, "satisfaction": 3.9 + 0.01 * n})
    return v[v["month"] <= last].reset_index(drop=True)


def test_baseline_continues_the_twins_method_for_six_months_after_now():
    b = baseline(_view(), "2018-08")
    o = b["orders"]
    assert o.months == ["2018-09", "2018-10", "2018-11", "2018-12", "2019-01", "2019-02"] and o.method == "trend"
    assert list(o.forecast) == pytest.approx([1000 + 100 * k for k in range(20, 26)])
    # delivery KPIs are known to July at as-of August, but are projected over the same six months
    assert b["on_time_rate"].months == o.months
    assert b["on_time_rate"].forecast[0] == pytest.approx(0.80 + 0.005 * 20)


def test_the_range_widens_with_the_months_ahead():
    n = np.arange(len(MONTHS), dtype=float)
    v = _view().assign(orders=1000 + 100 * n + np.where(n % 2 == 0, 40.0, -40.0))
    o = baseline(v, "2018-08")["orders"]
    widths = (o.high - o.low) / o.forecast
    assert np.all(np.diff(widths) > 0) and np.all(o.low <= o.forecast) and np.all(o.forecast <= o.high)


def test_past_the_last_full_month_now_is_august_and_everything_is_settled():
    b = baseline(_view(), "2018-10")
    assert b["orders"].months[0] == b["on_time_rate"].months[0] == "2018-09"
    assert b["on_time_rate"].forecast[0] == pytest.approx(0.80 + 0.005 * 20)   # August is settled, so the first step is September


def test_too_little_history_is_refused():
    with pytest.raises(NotEnoughHistory):
        baseline(_view("2017-08"), "2017-08")


def _project(ch, elasticity=-1.76):
    recent = _orders([-5, 2, 5, 10], [10, 10, 10, 3], [5, 4, 2, 1])
    return project(_view(), "2018-08", recent, np.array([4.3, 3.8, 2.3, 1.7]), ops.RepeatFacts(0.05, -0.2),
                   0.15, 1.1, 0.97, elasticity, ch)


def test_no_change_equals_the_baseline():
    p = _project(Changes())
    for k in ("orders", "net_gmv", "on_time_rate", "satisfaction"):
        assert list(p.changed[k]) == pytest.approx(list(p.base[k].forecast))


def test_a_discount_moves_orders_up_through_the_plant_and_settles_over_time():
    p = _project(Changes(discount_pct=10))
    lift = p.changed["orders"] / p.base["orders"].forecast - 1
    assert np.all(lift > 0) and np.all(np.diff(lift) >= -1e-12)            # lagged response builds up
    assert lift[-1] == pytest.approx((1 - 0.10 * 1 / 1.15) ** -1.76 - 1, rel=0.05)   # near the steady state f ** e


def test_faster_delivery_lifts_service_and_only_moves_orders_through_the_repeat_link():
    measured = _project(Changes(faster_days=3))
    assert list(measured.changed["orders"]) == pytest.approx(list(measured.base["orders"].forecast))
    assert np.all(measured.changed["satisfaction"] > measured.base["satisfaction"].forecast)
    assert list(measured.changed["on_time_rate"]) == pytest.approx(list(np.minimum(measured.base["on_time_rate"].forecast + 0.25, 1.0)))
    lit = _project(Changes(faster_days=3, repeat_link="literature"))
    extra = lit.changed["orders"] - lit.base["orders"].forecast
    assert extra[0] == 0 and np.all(extra[1:] > 0)                          # repeat orders arrive from the next month on


# ------------------------------------------------------------------ API
class _Stub:
    def __init__(self, state="ready", result=None, exc=None):
        self.state, self.result, self.exc, self.seen = state, result, exc, None
    def start(self): ...
    def run(self, req):
        from src.api.service import NotReady
        self.seen = req
        if self.state != "ready":
            raise NotReady(self.state, "x")
        if self.exc:
            raise self.exc
        return self.result


def _client(fwd):
    class S:
        def start(self): ...
        def status(self): return {"state": "ready", "detail": None, "generated_at": None}
        def overview(self): return {}
    return TestClient(create_app(service=S(), forward_service=fwd, cors_origins=[]))


def test_api_validates_the_request_and_maps_errors():
    from src.api.twin_forward import BadForward
    with _client(_Stub(state="preparing")) as c:
        assert c.post("/api/twin/forward", json={}).status_code == 503
        assert c.post("/api/twin/forward", json={"discount_pct": 50}).status_code == 422
        assert c.post("/api/twin/forward", json={"repeat_link": "guess"}).status_code == 422
        assert c.post("/api/twin/forward", json={"as_of": "Aug"}).status_code == 422
    with _client(_Stub(exc=KeyError("The twin clock has no month 2016-01."))) as c:
        assert c.post("/api/twin/forward", json={"as_of": "2016-01"}).status_code == 404
    with _client(_Stub(exc=BadForward("needs 9 months"))) as c:
        r = c.post("/api/twin/forward", json={"as_of": "2017-08"})
        assert r.status_code == 422 and "9 months" in r.json()["detail"]


# ------------------------------------------------------------------ real data
@pytest.fixture(scope="module")
def service():
    from src.api.dynamic import default_elasticity
    from src.api.twin_forward import ForwardService
    from src.data_pipeline import load_datasets
    s = ForwardService(load_datasets, default_elasticity)
    s.start(); s.wait(600)
    return s


@pytest.mark.needs_data
def test_real_latest_projects_six_unknown_months(service):
    p = service.run(TwinForwardRequest())
    TwinForward.model_validate(p)
    assert p["clock"]["now"] == "2018-08" and p["months"][0] == "2018-09" and len(p["months"]) == 6
    assert all(r["actual"] is None for k in p["kpis"] for r in k["rows"] if r["baseline"] is not None)


@pytest.mark.needs_data
def test_real_past_clock_month_shows_what_actually_happened(service):
    p = service.run(TwinForwardRequest(as_of="2018-02"))
    for k in p["kpis"]:
        ahead = [r for r in k["rows"] if r["baseline"] is not None]
        assert [r["month"] for r in ahead] == [f"2018-0{m}" for m in range(3, 9)] and all(r["actual"] is not None for r in ahead)


@pytest.mark.needs_data
def test_real_faster_delivery_lifts_satisfaction_but_barely_moves_orders(service):
    base = {k["key"]: k for k in service.run(TwinForwardRequest())["kpis"]}
    p = service.run(TwinForwardRequest(faster_days=5, repeat_link="literature"))
    k = {x["key"]: x for x in p["kpis"]}
    assert k["satisfaction"]["changed"] - base["satisfaction"]["changed"] > 0.05
    assert k["on_time_rate"]["changed"] > base["on_time_rate"]["changed"]
    assert 0 < k["orders"]["change"] < 0.001                                 # few customers come back: the honest result
    assert p["chain"]["late_share"][1] < p["chain"]["late_share"][0]


@pytest.mark.needs_data
def test_real_early_clock_month_is_refused_with_the_first_usable_month(service):
    from src.api.twin_forward import BadForward
    with pytest.raises(BadForward, match="Oct 2017"):
        service.run(TwinForwardRequest(as_of="2017-08"))

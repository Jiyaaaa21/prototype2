"""Action log (T6): the verdict rule by hand, settling, the API contract and real data."""
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.api.schemas import ActionCheck, ActionCheckRequest
from src.twin.actions import actuals, settled_through, verdict

LOW = np.array([90.0, 90, 90, 90, 90, 90])
HIGH = np.array([110.0, 110, 110, 110, 110, 110])


@pytest.mark.parametrize("vals,kind", [
    ([120, 115, 118, None, None, None], "worked"),          # average 117.7 above 110
    ([100, 105, 95, 99, None, None], "no_effect"),
    ([80, 85, 70, None, None, None], "other_way"),
    ([150, 150, None, None, None, None], "too_early"),     # two months are not enough, however clear
])
def test_verdict_rule(vals, kind):
    v = verdict(vals, LOW, HIGH, started=True)
    assert v.kind == kind
    if kind != "too_early":
        n = sum(x is not None for x in vals)
        assert v.months == n and v.actual == pytest.approx(np.mean([x for x in vals if x is not None]))


def test_the_range_is_averaged_over_the_months_with_an_actual_only():
    low, high = np.array([90.0, 90, 90, 200, 200, 200]), np.array([110.0, 110, 110, 300, 300, 300])
    v = verdict([111, 112, 113, None, None, None], low, high, started=True)
    assert (v.low, v.high, v.kind) == (90, 110, "worked")


def test_a_plan_not_yet_started_has_no_verdict():
    assert verdict([120] * 6, LOW, HIGH, started=False).kind == "not_started"


def test_delivery_and_review_kpis_settle_a_month_later():
    assert settled_through("2018-03", "orders") == "2018-03"
    assert settled_through("2018-03", "satisfaction") == "2018-02"
    assert settled_through("2018-10", "satisfaction") == "2018-08"    # past the last full month everything is settled


def test_actuals_only_counts_settled_months():
    view = pd.DataFrame({"month": ["2018-01", "2018-02", "2018-03"], "satisfaction": [4.1, 4.2, 4.3], "orders": [1, 2, 3]})
    assert actuals(view, ["2018-02", "2018-03", "2018-04"], "2018-03", "satisfaction") == [4.2, None, None]
    assert actuals(view, ["2018-02", "2018-03", "2018-04"], "2018-03", "orders") == [2.0, 3.0, None]


def test_api_validates_and_maps_errors():
    class Stub:
        def start(self): ...
        def check(self, req): raise KeyError("The twin clock has no month 2016-01.")
    class S:
        def start(self): ...
        def status(self): return {"state": "ready", "detail": None, "generated_at": None}
        def overview(self): return {}
    with TestClient(create_app(service=S(), forward_service=Stub(), cors_origins=[])) as c:
        assert c.post("/api/twin/action-check", json={"made_at": "2016-01"}).status_code == 404
        assert c.post("/api/twin/action-check", json={}).status_code == 422                     # made_at is required
        assert c.post("/api/twin/action-check", json={"made_at": "2018-02", "goal": "profit"}).status_code == 422


@pytest.fixture(scope="module")
def service():
    from src.api.dynamic import default_elasticity
    from src.api.twin_forward import ForwardService
    from src.data_pipeline import load_datasets
    s = ForwardService(load_datasets, default_elasticity)
    s.start(); s.wait(600)
    return s


@pytest.mark.needs_data
def test_real_plan_moves_from_not_started_to_too_early_to_a_verdict(service):
    req = dict(made_at="2018-02", goal="orders", discount_pct=10)
    kinds = [service.check(ActionCheckRequest(**req, as_of=a))["verdict"]["kind"] for a in ("2018-02", "2018-04", "2018-05")]
    assert kinds[:2] == ["not_started", "too_early"] and kinds[2] in ("worked", "no_effect", "other_way")


@pytest.mark.needs_data
def test_real_check_uses_the_projection_made_at_logging_time(service):
    r = service.check(ActionCheckRequest(made_at="2017-10", as_of="2018-04", goal="orders", discount_pct=10))
    ActionCheck.model_validate(r)
    fwd = service.run(__import__("src.api.schemas", fromlist=["TwinForwardRequest"]).TwinForwardRequest(as_of="2017-10", discount_pct=10))
    orders = next(k for k in fwd["kpis"] if k["key"] == "orders")
    ahead = [x for x in orders["rows"] if x["baseline"] is not None]
    assert [x["baseline"] for x in r["rows"]] == pytest.approx([x["baseline"] for x in ahead])
    assert [x["changed"] for x in r["rows"]] == pytest.approx([x["changed"] for x in ahead])
    assert r["verdict"]["months"] == 6 and all(x["actual"] is not None for x in r["rows"])

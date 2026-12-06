"""PI Control: the new variants by hand, the Autopilot loops, the API contract and real data."""
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.control import autopilot as ap
from src.control.closed_loop import derivative_time, tuning_model
from src.control.controllers import CONTROLLERS, EXTENDED, make_controller
from src.control.tuning import FOPDT


# ------------------------------------------------------------------ the new variants
def test_the_existing_family_is_unchanged_and_the_extended_one_adds_two_variants():
    assert list(CONTROLLERS) == ["P", "PI", "PI-AW", "PI-Velocity", "PI-2DOF", "PI-FF", "PI-GS", "PI-Deadband"]
    assert set(EXTENDED) - set(CONTROLLERS) == {"PID", "PI-Smith"}


def _run(c, ys, r=1.0):
    return [c.update(r, y) for y in ys]


def test_pid_without_derivative_is_pi_aw_and_its_derivative_opposes_a_rising_measurement():
    ys = [0.8, 0.85, 0.95, 1.05, 1.0]
    pid0 = make_controller("PID", 0.3, 0.2, 0.0, 0.0, 0.5, kd=0.0)
    aw = make_controller("PI-AW", 0.3, 0.2, 0.0, 0.0, 0.5)
    assert _run(pid0, ys) == pytest.approx(_run(aw, ys))
    pid = make_controller("PID", 0.3, 0.2, 0.0, 0.0, 0.5, kd=0.2, filter_n=1e9)       # no filtering
    aw.reset()
    u_pid, u_aw = _run(pid, ys), _run(aw, ys)
    assert u_pid[0] == pytest.approx(u_aw[0])                                          # no derivative on the first sample
    assert u_pid[1] < u_aw[1]                                                          # y rising: the derivative eases off


def test_smith_predictor_with_no_delay_is_pi_aw():
    ys = [0.8, 0.9, 0.97, 1.02, 1.0]
    sm = make_controller("PI-Smith", 0.3, 0.2, 0.0, 0.0, 0.5, model_k=2.0, model_tau=1.5, delay_samples=0)
    aw = make_controller("PI-AW", 0.3, 0.2, 0.0, 0.0, 0.5)
    assert _run(sm, ys) == pytest.approx(_run(aw, ys))


def test_smith_predictor_controls_a_delayed_plant_with_less_overshoot_than_pi_at_the_same_gains():
    def plant_run(kind):
        K, tau, delay = 2.0, 1.5, 2
        c = make_controller(kind, 0.6, 0.4, 0.0, -1.0, 1.0, model_k=K, model_tau=tau, delay_samples=delay) if kind == "PI-Smith" \
            else make_controller(kind, 0.6, 0.4, 0.0, -1.0, 1.0)
        x, phi, us, ys = 0.0, np.exp(-1 / tau), [0.0] * delay, []
        y = 0.0
        for _ in range(30):
            u = c.update(1.0, y)
            us.append(u)
            x = phi * x + K * (1 - phi) * us[-1 - delay]
            y = x
            ys.append(y)
        return np.array(ys)
    pi, sm = plant_run("PI-AW"), plant_run("PI-Smith")
    assert sm.max() < pi.max() and abs(sm[-1] - 1) < 0.02


def test_tuning_choices():
    m = FOPDT(K=2.0, tau=1.5, theta=0.5)
    assert tuning_model("PI-Smith", m).theta == 0 and tuning_model("PI", m) is m
    assert derivative_time(m) == pytest.approx(1.5 * 1.5 / (2 * 1.5 + 1.5))


# ------------------------------------------------------------------ autopilot
MONTHS = [str(p) for p in pd.period_range("2018-09", periods=12, freq="M")]


def _base():
    P = lambda v: ap.Path12(MONTHS, np.full(12, v, float))
    return {"orders": P(6000.0), "net_gmv": P(800000.0), "on_time_rate": P(0.92), "satisfaction": P(4.2)}


def _recent():
    rng = np.random.default_rng(1)
    delay = rng.normal(-8, 6, 2000)
    return pd.DataFrame({"order_id": [f"o{i}" for i in range(2000)], "customer_id": "c", "month": "2018-08",
                         "delay_days": delay, "delivery_days": np.full(2000, 12.0), "score": np.where(delay > 0, 2.0, 4.5)})


BAND = np.array([4.3, 3.8, 2.3, 1.7])


def test_orders_autopilot_reaches_a_reachable_target():
    r = ap.orders_autopilot(_base(), 6600, "PI-AW", "SIMC", -2.0, 0.16, 1.13)
    assert abs(r["value"][-1] / 6600 - 1) < 0.01 and 0 < r["lever"][-1] < 20 and not r["at_limit"].any()
    assert r["net_sales"].shape == (12,)


def test_ops_autopilot_holds_on_time_and_does_nothing_when_already_above_target():
    r = ap.ops_autopilot(_base(), _recent(), BAND, "on_time", 0.95, "PI-AW", "SIMC", 10)
    assert abs(r["value"][-1] - 0.95) < 0.01
    idle = ap.ops_autopilot(_base(), _recent(), BAND, "on_time", 0.80, "PI-AW", "SIMC", 10)
    assert (idle["lever"] == 0).all()


def test_cascade_drives_stars_through_an_on_time_target_and_is_refused_for_other_goals():
    r = ap.ops_autopilot(_base(), _recent(), BAND, "satisfaction", 4.25, "PI-Cascade", "SIMC", 10)
    assert abs(r["value"][-1] - 4.25) < 0.02
    with pytest.raises(ValueError):
        ap.ops_autopilot(_base(), _recent(), BAND, "on_time", 0.95, "PI-Cascade", "SIMC", 10)


def test_an_unreachable_target_holds_the_lever_at_its_limit():
    r = ap.ops_autopilot(_base(), _recent(), BAND, "satisfaction", 4.9, "PI-AW", "SIMC", 5)
    assert r["at_limit"].sum() >= 6 and r["lever"].max() == pytest.approx(5)
    s = ap.summarise(r, 4.9, MONTHS, "satisfaction")
    assert s["settle_month"] is None and s["months_at_limit"] >= 6


def test_settling_uses_each_goals_tolerance():
    res = {"value": np.array([0.90, 0.955, 0.962, 0.964, 0.965, 0.965]), "at_limit": np.zeros(6, bool), "lever": np.ones(6)}
    assert ap.summarise(res, 0.965, MONTHS[:6], "on_time")["settle_month"] == MONTHS[2]          # within half a point from the third month


# ------------------------------------------------------------------ API
def test_api_validates_and_maps_errors():
    from src.api.control import BadControl
    class Stub:
        def start(self): ...
        def setup(self, rule): raise KeyError("Unknown tuning rule.")
        def compare(self, req): return {}
        def autopilot(self, req): raise BadControl("Set a target between 1000 and 20000.")
    class S:
        def start(self): ...
        def status(self): return {"state": "ready", "detail": None, "generated_at": None}
        def overview(self): return {}
    with TestClient(create_app(service=S(), control_service=Stub(), cors_origins=[])) as c:
        assert c.get("/api/control/setup?rule=Guess").status_code == 404
        assert c.post("/api/control/compare", json={"target_pct": 50}).status_code == 422
        assert c.post("/api/control/autopilot", json={"goal": "profit", "target": 1}).status_code == 422
        r = c.post("/api/control/autopilot", json={"goal": "orders", "target": 5})
        assert r.status_code == 422 and "between" in r.json()["detail"]


# ------------------------------------------------------------------ real data
@pytest.fixture(scope="module")
def service():
    from src.api.control import ControlService
    from src.api.dynamic import default_elasticity
    from src.data_pipeline import load_datasets
    s = ControlService(load_datasets, default_elasticity)
    s.start(); s.wait(600)
    return s


@pytest.mark.needs_data
def test_real_family_and_comparison(service):
    from src.api.schemas import ControlCompare, ControlCompareRequest, ControlSetup
    a = service.setup("SIMC")
    ControlSetup.model_validate(a)
    fam = {f["kind"]: f for f in a["family"]}
    assert len(fam) == 11 and fam["PI-Cascade"]["kp"] is None and fam["PID"]["kd"] > 0
    assert fam["PI-Smith"]["kp"] > fam["PI"]["kp"]                         # tuned without the dead time: tighter
    c = service.compare(ControlCompareRequest())
    ControlCompare.model_validate(c)
    kinds = [v["kind"] for v in c["variants"]]
    assert "PI-Cascade" not in kinds and len(kinds) == 10 and kinds[-1] == "P"
    assert all(v["stable"] for v in c["variants"])


@pytest.mark.needs_data
def test_real_autopilot_from_now(service):
    from src.api.schemas import Autopilot, AutopilotRequest
    r = service.autopilot(AutopilotRequest(goal="orders", target=7000))
    Autopilot.model_validate(r)
    assert r["clock"]["now"] == "2018-08" and r["rows"][0]["month"] == "2018-09" and len(r["rows"]) == 12
    assert abs(r["rows"][-1]["value"] / 7000 - 1) < 0.01 and r["summary"]["net_sales_change"] > 0
    from src.api.control import BadControl
    with pytest.raises(BadControl):
        service.autopilot(AutopilotRequest(goal="orders", target=7000, kind="PI-Cascade"))


@pytest.mark.needs_data
def test_real_default_targets(service):
    from src.api.schemas import AutopilotRequest
    r = service.autopilot(AutopilotRequest())
    base = np.mean([x["baseline"] for x in r["rows"]])
    assert r["target"] % 100 == 0 and abs(r["target"] / base - 1.08) < 0.02
    assert service.autopilot(AutopilotRequest(goal="on_time"))["target"] == 0.96
    assert service.autopilot(AutopilotRequest(goal="satisfaction", kind="PI-Cascade"))["target"] == 4.4


def test_orders_autopilot_stays_within_the_owners_largest_discount():
    free = ap.orders_autopilot(_base(), 7500, "PI-AW", "SIMC", -2.0, 0.16, 1.13)
    capped = ap.orders_autopilot(_base(), 7500, "PI-AW", "SIMC", -2.0, 0.16, 1.13, max_discount=0.03)
    assert free["lever"].max() > 3
    assert capped["lever"].max() <= 3 + 1e-9 and capped["at_limit"].any()
    assert capped["value"][-1] < free["value"][-1]

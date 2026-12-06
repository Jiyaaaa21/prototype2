"""Self-calibration (T2): the shift rule by hand, no future data, and the payload on real data."""
import numpy as np
import pandas as pd
import pytest

from src.twin import calibration as cal
from src.twin.calibration import shifted


# ------------------------------------------------------------------ the shift rule
def test_a_value_far_outside_its_last_six_months_has_shifted():
    hist = [0.10, 0.101, 0.099, 0.100, 0.102, 0.098]
    assert shifted(hist, 0.12)                       # 0.02 above a mean of 0.10 with a spread of about 0.0014
    assert not shifted(hist, 0.1015)                  # inside the normal range


def test_a_tiny_move_never_counts_even_when_the_history_is_flat():
    flat = [4.30] * 6
    assert not shifted(flat, 4.31)                    # 0.2% away: under the 2% floor
    assert shifted(flat, 4.50)                        # 4.7% away from a series that never moved


def test_too_little_history_or_no_value_never_counts():
    assert not shifted([0.1] * 5, 0.5)
    assert not shifted([0.1] * 6, None)
    assert not shifted([None, 0.1, 0.1, 0.1, 0.1, 0.1], 0.5)   # missing months do not count towards the six


def test_only_the_last_six_months_are_the_baseline():
    hist = [0.5] * 10 + [0.10, 0.101, 0.099, 0.100, 0.102, 0.098]
    assert shifted(hist, 0.12) and not shifted(hist, 0.101)


def test_series_flags_the_month_where_a_value_jumps():
    class C:
        def __init__(self, v): self.v = v
        def values(self): return {k: self.v for k, _, _ in cal.LEARNED}
    months = [str(p) for p in pd.period_range("2017-01", "2017-09", freq="M")]
    vals = [1.0, 1.01, 0.99, 1.0, 1.02, 0.98, 1.0, 1.5, 1.5]
    s = cal.series({m: C(v) for m, v in zip(months, vals)})
    flags = [f for _, _, f in s["late_share"]]
    assert flags == [False] * 7 + [True, False]       # the jump is flagged; the next month's six-month baseline includes it


# ------------------------------------------------------------------ real data
@pytest.fixture(scope="module")
def data():
    from src.data_pipeline import load_datasets
    return load_datasets()


@pytest.mark.needs_data
def test_real_calibration_never_uses_later_data(data):
    """Learning at Feb 2018 gives the same answer when every order placed after February 2018 is removed."""
    a = cal.calibrate(data, "2018-02")
    cut = pd.to_datetime(data["orders"]["order_purchase_timestamp"]) <= pd.Period("2018-02", "M").end_time
    trimmed = dict(data, orders=data["orders"][cut])
    b = cal.calibrate(trimmed, "2018-02")
    for k, v in a.values().items():
        assert v == pytest.approx(b.values()[k]), k


@pytest.mark.needs_data
def test_real_values_are_the_measured_ones(data):
    c = cal.calibrate(data, "2018-10")
    v = c.values()
    assert v["stars_on_time"] > v["stars_late_1_3"] > v["stars_late_3_7"] > v["stars_late_7"]
    assert v["stars_on_time"] == pytest.approx(4.30, abs=0.01) and v["stars_late_7"] == pytest.approx(1.73, abs=0.01)
    assert 0.02 < v["repeat_rate"] < 0.04 and 1.0 < v["items_per_order"] < 1.3


@pytest.mark.needs_data
def test_real_payload_flags_the_early_2018_delivery_problems(data):
    from src.api.twin import build_views, calibration_payload
    cals = {m: cal.calibrate(data, m) for m in build_views(data)}
    s = cal.series(cals)
    jan = {x["key"]: x for x in calibration_payload(s, "2018-01")["learned"]}
    assert jan["late_share"]["shifted_month"] == "2018-01"
    assert jan["late_share"]["series"][0]["month"] == "2017-06"          # drawn from the first clock month
    latest = calibration_payload(s, "2018-10")
    assert [x["key"] for x in latest["learned"]] == [k for k, _, _ in cal.LEARNED]
    assert [x["key"] for x in latest["fixed"]] == ["elasticity", "response_time"]
    assert all(np.isfinite(p["value"]) for x in latest["learned"] for p in x["series"])

"""The detailed 6-month outlook: seasonal steps, totals, components and mix."""
import numpy as np
import pandas as pd
import pytest

from src.predict import detailed as dt
from src.twin.ledger import Tracked


def _view(values, start="2017-01"):
    months = [str(p) for p in pd.period_range(start, periods=len(values), freq="M")]
    return pd.DataFrame({"month": months, "orders": values})


T = Tracked("orders", "Orders", "count", 0, "relative")


def test_flat_history_gives_a_flat_outlook_with_no_seasonal_flags():
    m = dt.measure(T, _view([1000.0] * 20), "2018-08")
    assert [r["month"] for r in m["rows"]] == ["2018-09", "2018-10", "2018-11", "2018-12", "2019-01", "2019-02"]
    assert all(r["expected"] == pytest.approx(1000) for r in m["rows"])
    assert not any(r["seasonal_flag"] for r in m["rows"])
    assert m["totals"]["expected"] == pytest.approx(6000) and m["summary"] == "total"
    assert m["rows"][0]["last_year"] == 1000 and m["rows"][0]["vs_last_year"] == pytest.approx(0)


def test_a_spike_last_november_is_flagged_and_drives_the_scenario():
    v = [1000.0] * 20
    v[10] = 1600.0                                     # Nov 2017
    m = dt.measure(T, _view(v), "2018-08")
    nov = next(r for r in m["rows"] if r["month"] == "2018-11")
    assert nov["ly_step"] == pytest.approx(1.6) and nov["seasonal_flag"]
    assert m["scenario"][2] == pytest.approx(1600)     # Sep, Oct flat; Nov up 60%
    assert m["scenario"][3] == pytest.approx(1000)     # and back down in Dec


def test_last_years_growth_is_not_read_as_a_season():
    v = [1000.0 * 1.05 ** k for k in range(20)]        # steady 5% a month growth
    m = dt.measure(T, _view(v), "2018-08")
    assert all(abs(r["ly_step"] - 1) < 1e-9 for r in m["rows"])
    assert not any(r["seasonal_flag"] for r in m["rows"])


def test_rates_are_averaged_and_low_high_bracket_the_expected():
    t = Tracked("cancellation_rate", "Cancellations", "ratio", 0, "absolute")
    rng = np.random.default_rng(0)
    view = pd.DataFrame({"month": [str(p) for p in pd.period_range("2017-01", periods=20, freq="M")],
                         "cancellation_rate": 0.01 + rng.normal(0, 0.001, 20)})
    m = dt.measure(t, view, "2018-08")
    assert m["summary"] == "average" and m["lower_is_better"]
    assert m["totals"]["low"] <= m["totals"]["expected"] <= m["totals"]["high"]
    assert m["record"]["in_range"] is None and m["record"]["tests"] > 0


@pytest.mark.needs_data
def test_real_outlook_at_latest():
    from src.api.dynamic import default_elasticity
    from src.api.schemas import OutlookDetail
    from src.api.twin_forward import ForwardService
    from src.data_pipeline import load_datasets
    s = ForwardService(load_datasets, default_elasticity)
    s.start(); s.wait(600)
    r = s.outlook(None)
    OutlookDetail.model_validate(r)
    by = {m["key"]: m for m in r["measures"]}
    assert set(by) >= {"orders", "net_gmv", "on_time_rate", "satisfaction", "aov", "cancellation_rate", "issue_rate"}
    nov = next(x for x in by["orders"]["rows"] if x["month"] == "2018-11")
    assert nov["seasonal_flag"] and nov["adjusted"] and nov["last_year"] == 7544        # Black Friday 2017
    assert len(r["months"]) == 6 and r["months"][2]["headline"] == "Black Friday"
    b = r["behind"]
    assert np.allclose(np.add(b["first"], b["repeat"]), b["orders"])
    assert sum(x["share"] for x in r["mix"]["categories"]) == pytest.approx(1)
    assert by["orders"]["record"]["scored"] == 6


def test_black_friday_months_are_adjusted_and_others_only_flagged():
    v = [1000.0] * 20
    v[10], v[11] = 1600.0, 1100.0                       # Nov 2017 spike, Dec 2017 still a little up
    v[8] = 1500.0                                       # a one-off September 2017 jump
    m = dt.measure(T, _view(v), "2018-08")
    rows = {r["month"]: r for r in m["rows"]}
    assert rows["2018-11"]["adjusted"] and rows["2018-11"]["adjust_label"] == "Black Friday"
    assert rows["2018-11"]["expected"] > rows["2018-11"]["trend"] and rows["2018-11"]["high"] >= rows["2018-11"]["expected"]
    assert rows["2018-09"]["seasonal_flag"] and not rows["2018-09"]["adjusted"]
    assert rows["2018-09"]["expected"] == rows["2018-09"]["trend"]
    assert m["totals"]["expected"] == pytest.approx(sum(r["expected"] for r in m["rows"]))
    assert m["totals"]["trend"] == pytest.approx(sum(r["trend"] for r in m["rows"]))

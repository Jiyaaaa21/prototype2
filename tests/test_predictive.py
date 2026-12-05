"""
Predictive Insights payload: sentences and chart rows are checked on hand-built series with known answers,
then (real data) against the outlook engine and the Overview's monthly orders.
"""
import threading
import warnings

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from src.api.app import create_app
from src.api.plain import guide
from src.api.predictive import build_orders_outlook, month_name
from src.api.schemas import OrdersOutlook, Predictive
from src.api.service import OverviewService

warnings.filterwarnings("ignore", category=DeprecationWarning)


def months(n, start=(2017, 1)):
    y, m = start
    out = []
    for _ in range(n):
        out.append(f"{y}-{m:02d}")
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


LINE = [100.0 + 10 * i for i in range(15)]          # an exact straight line: the trend method has no error


def line_outlook():
    ms = months(15)
    return ms, build_orders_outlook(ms, LINE, ms[-1])


def test_month_name_is_plain():
    assert month_name("2018-09") == "September 2018"


def test_straight_line_headline_methods_and_rows_use_the_engine_numbers():
    ms, o = line_outlook()
    OrdersOutlook.model_validate(o)
    assert o["status"] == "beats_naive" and o["evidence"] == "Model-based estimate"
    assert o["headline"][0] == "About 250 orders are expected in April 2018, most likely between 250 and 250."
    assert '"last month plus the usual monthly change"' in o["headline"][1] and "off by 0.0% on average" in o["headline"][1]
    assert 'against 4.7% for simply guessing "same as last month"' in o["headline"][1]    # mean of 10/190 ... 10/240 = 4.69%
    assert "Tested on 6 past months" in o["headline"][1]
    chosen = [m for m in o["methods"] if m["chosen"]]
    assert [m["id"] for m in chosen] == ["trend"] and chosen[0]["avg_miss"] == "0.0%" and chosen[0]["lean"] == "has no consistent lean"
    assert [m["id"] for m in o["methods"]] == ["last", "avg3", "trend"]


def test_each_method_carries_its_miss_as_a_number_that_matches_its_text():
    ms, o = line_outlook()
    by = {m["id"]: m for m in o["methods"]}
    assert by["trend"]["avg_miss_value"] == pytest.approx(0.0, abs=1e-9)
    assert by["last"]["avg_miss_value"] == pytest.approx(0.0469, abs=5e-4)                # the 4.7% in the headline
    for m in o["methods"]:
        assert f"{m['avg_miss_value'] * 100:.1f}%" == m["avg_miss"]
        if m["recent_miss"] is None:
            assert m["recent_miss_value"] is None
        else:
            assert f"{m['recent_miss_value'] * 100:.1f}%" == m["recent_miss"]


def test_rows_cover_history_tests_and_one_outlook_month_in_order():
    ms, o = line_outlook()
    rows = o["rows"]
    assert [r["month"] for r in rows] == ms + ["2018-04"]
    kinds = [r["kind"] for r in rows]
    assert kinds[:9] == ["history"] * 9 and kinds[9:15] == ["test"] * 6 and kinds[15] == "outlook"
    assert rows[0]["forecast"] is None and rows[0]["low"] is None
    t = rows[9]                                      # first tested month: forecast made from the 9 months before it
    assert t["actual"] == 190.0 and t["forecast"] == 190.0 and t["low"] == 190.0 and t["high"] == 190.0
    last = rows[-1]
    assert last["actual"] is None and last["forecast"] == 250.0


def test_band_around_a_test_month_scales_with_that_months_forecast():
    ms = months(15)
    vals = [100, 120, 100, 120, 100, 120, 100, 120, 100, 120, 100, 120, 100, 120, 100]
    o = build_orders_outlook(ms, [float(v) for v in vals], ms[-1])
    out = o["rows"][-1]
    for r in o["rows"]:
        if r["kind"] == "test":
            assert r["low"] / r["forecast"] == pytest.approx(out["low"] / out["forecast"])
            assert r["high"] / r["forecast"] == pytest.approx(out["high"] / out["forecast"])


def test_too_little_history_gives_no_forecast_and_says_why():
    ms = months(8)
    o = build_orders_outlook(ms, [100.0] * 8, ms[-1])
    OrdersOutlook.model_validate(o)
    assert o["status"] == "insufficient_history" and o["methods"] == [] and o["caveats"] == [] and o["how"] == ""
    assert o["headline"][0].startswith("No forecast is given.")
    assert all(r["kind"] == "history" for r in o["rows"]) and len(o["rows"]) == 8


def test_zero_month_gives_insufficient_evidence_not_a_number():
    ms = months(15)
    vals = list(LINE); vals[4] = 0.0
    o = build_orders_outlook(ms, vals, ms[-1])
    assert o["status"] == "insufficient_evidence" and o["methods"] == [] and "No forecast is given." in o["headline"][0]
    assert all(r["forecast"] is None for r in o["rows"])


def test_no_better_than_naive_is_said_plainly():
    ms = months(15)
    vals = [100.0] * 15                               # flat: nothing beats repeating last month
    o = build_orders_outlook(ms, vals, ms[-1])
    assert o["status"] == "no_better_than_naive"
    assert o["headline"][0].startswith("No method tested did better than simply repeating last month")
    assert [m["id"] for m in o["methods"] if m["chosen"]] == ["last"]


def test_caveats_name_the_data_end_and_real_limits():
    ms, o = line_outlook()
    text = " ".join(o["caveats"])
    assert "15 months of history" in text and "March 2018" in text and "April 2018 cannot be checked" in text
    assert "canceled" in text and "holidays" in text and "compared on the same tests" in text


def test_lean_direction_words():
    from src.api.predictive import _lean
    assert _lean(-386.4) == "tends to guess 386 too low" and _lean(238.0) == "tends to guess 238 too high"
    assert _lean(0.2) == "has no consistent lean"


def test_models_reject_undeclared_fields():
    ms, o = line_outlook()
    with pytest.raises(ValidationError):
        OrdersOutlook.model_validate({**o, "extra": 1})
    with pytest.raises(ValidationError):
        OrdersOutlook.model_validate({**o, "status": "great"})


def test_guide_for_predictive_page_has_glossary():
    g = guide("predictive")
    assert "tested on past months" in g["intro"]
    assert {"Average miss", "Likely range", "Lean"} <= {x["term"] for x in g["glossary"]}


# ------------------------------------------------------------------ endpoint
def fake(fp):
    return {"meta": {"generated_at": "x"}, "marker": 1}


def svc(build=fake):
    return OverviewService(build, lambda: "fp", None)


def test_endpoint_lifecycle_and_failures():
    gate = threading.Event()
    pred = svc(lambda fp: (gate.wait(5), fake(fp))[1])
    with TestClient(create_app(svc(), cors_origins=[], predictive_service=pred)) as c:
        r = c.get("/api/predictive")
        assert r.status_code == 503 and r.json()["state"] == "preparing"
        gate.set(); assert pred.wait(5)

    def boom(fp):
        raise ValueError("no orders table")
    bad = svc(boom)
    with TestClient(create_app(svc(), cors_origins=[], predictive_service=bad)) as c:
        assert bad.wait(5)
        r = c.get("/api/predictive")
        assert r.status_code == 500 and r.json()["detail"] == "ValueError: no orders table" and "Traceback" not in r.text


def test_endpoint_without_service_says_so():
    with TestClient(create_app(svc(), cors_origins=[])) as c:
        r = c.get("/api/predictive")
        assert r.status_code == 500 and "not configured" in r.json()["detail"]


def test_cache_key_changes_with_the_prediction_version():
    from src.api.app import VERSIONS
    assert "predict" in VERSIONS and "predict_page" in VERSIONS


# ------------------------------------------------------------------ real data
@pytest.fixture(scope="module")
def real():
    from src.data_pipeline import load_datasets
    from src.api.predictive import build_predictive_payload
    return load_datasets(), build_predictive_payload(load_datasets(), "fp")


@pytest.mark.needs_data
def test_real_payload_meets_contract_and_matches_the_engine(real):
    from src.predict.outlook import outlook
    _, p = real
    Predictive.model_validate(p)
    o = p["orders"]
    hist = [r for r in o["rows"] if r["kind"] != "outlook"]
    eng = outlook([r["month"] for r in hist], [r["actual"] for r in hist])
    out = o["rows"][-1]
    assert out["forecast"] == eng.forecast and out["low"] == eng.low and out["high"] == eng.high
    assert out["month"] == eng.outlook_month == "2018-09"
    assert sum(r["kind"] == "test" for r in o["rows"]) == len(eng.tests) == 11


@pytest.mark.needs_data
def test_real_history_equals_overview_monthly_orders(real):
    from src.api.overview import build_overview_payload
    data, p = real
    ov = build_overview_payload(data, "fp")
    ov_orders = {m["month"]: m["orders"] for m in ov["monthly"] if m.get("in_window", True)}
    hist = {r["month"]: r["actual"] for r in p["orders"]["rows"] if r["kind"] != "outlook"}
    assert hist and all(ov_orders[m] == v for m, v in hist.items())


def test_biggest_miss_says_higher_for_a_spike_and_lower_for_a_dip():
    ms = months(15)
    spike = [100.0] * 15; spike[12] = 200.0
    dip = [100.0] * 15; dip[12] = 50.0
    up = " ".join(build_orders_outlook(ms, spike, ms[-1])["caveats"])
    down = " ".join(build_orders_outlook(ms, dip, ms[-1])["caveats"])
    # same measure as the table: |forecast - actual| / actual
    assert "January 2018, when the forecast was 50% off the real number and orders came in higher than forecast" in up
    assert "January 2018, when the forecast was 100% off the real number and orders came in lower than forecast" in down

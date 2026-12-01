"""
API tests: lifecycle, failure reporting, cache, CORS, contract strictness, and (real data)
that the payload carries exactly what the engines compute.
"""
import json
import math
import threading
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from config.settings import DATA_DIR
from src.api.app import create_app
from src.api.overview import clean, compare_payload, value_text
from src.api.schemas import Compare, Overview, Status
from src.api.service import OverviewService, dataset_fingerprint
from src.data_governance import schema as sc
from tests.test_assessment import make_kpis

warnings.filterwarnings("ignore", category=DeprecationWarning)


def fake_payload():
    return {"meta": {"generated_at": "2026-01-01T00:00:00+00:00"}, "marker": 1}


def service(build=None, fingerprint=lambda: "fp1", cache_path=None):
    return OverviewService(build or (lambda fp: fake_payload()), fingerprint, cache_path)


# --------------------------------------------------------------- lifecycle
def test_preparing_then_ready():
    gate = threading.Event()
    svc = service(build=lambda fp: (gate.wait(5), fake_payload())[1])
    app = create_app(svc, cors_origins=[])
    app.router.routes  # noqa: B018 - touch routes
    with TestClient(app) as c:
        s = c.get("/api/status").json()
        assert s["state"] == "preparing" and s["api_version"]
        r = c.get("/api/overview")
        assert r.status_code == 503 and r.json()["state"] == "preparing"
        gate.set()
        assert svc.wait(5)
        assert c.get("/api/status").json()["state"] == "ready"
        assert svc.overview()["marker"] == 1


def test_build_failure_is_reported_without_a_traceback():
    def boom(fp):
        raise ValueError("boom")
    svc = service(build=boom)
    with TestClient(create_app(svc, cors_origins=[])) as c:
        assert svc.wait(5)
        r = c.get("/api/overview")
        assert r.status_code == 500 and r.json()["state"] == "failed" and r.json()["detail"] == "ValueError: boom"
        assert "Traceback" not in r.text
        assert c.get("/api/status").json()["state"] == "failed"


def test_missing_data_file_is_reported_by_name(tmp_path):
    for name, fname in list(sc.FILES.items())[1:]:                       # every file except the first
        (tmp_path / fname).write_text("x")
    svc = service(fingerprint=lambda: dataset_fingerprint(tmp_path, {"v": "1"}))
    svc.start(); assert svc.wait(5)
    st = svc.status()
    assert st["state"] == "failed" and "Olist file not found" in st["detail"] and sc.FILES[next(iter(sc.FILES))] in st["detail"]


# ------------------------------------------------------------------- cache
def test_cache_is_reused_invalidated_and_survives_corruption(tmp_path):
    cache = tmp_path / "sub" / "overview.json"
    builds = []
    def build(fp):
        builds.append(fp); return fake_payload()

    def run(fp="fp1"):
        s = service(build=build, fingerprint=lambda: fp, cache_path=cache)
        s.start(); assert s.wait(5); return s

    a = run(); assert a.computed == 1 and a.status()["state"] == "ready" and cache.exists()
    b = run(); assert b.computed == 0 and b.overview()["marker"] == 1            # loaded from the cache
    c = run("fp2"); assert c.computed == 1                                       # data or code changed: rebuilt
    cache.write_text("{not json")
    d = run("fp2"); assert d.computed == 1 and d.status()["state"] == "ready"    # corrupt cache: rebuilt, not fatal
    assert json.loads(cache.read_text())["fingerprint"] == "fp2"


def test_unwritable_cache_does_not_break_the_service(tmp_path):
    blocker = tmp_path / "blocker"; blocker.write_text("a file, not a folder")
    s = service(cache_path=blocker / "overview.json")
    s.start(); assert s.wait(5)
    assert s.status()["state"] == "ready"


def test_fingerprint_tracks_file_changes_and_versions(tmp_path):
    for fname in sc.FILES.values():
        (tmp_path / fname).write_text("abc")
    base = dataset_fingerprint(tmp_path, {"api": "1"})
    assert base == dataset_fingerprint(tmp_path, {"api": "1"})
    assert base != dataset_fingerprint(tmp_path, {"api": "2"})                   # code version changed
    path = tmp_path / sc.FILES["orders"]
    path.write_text("abcd")                                                      # size changed
    assert dataset_fingerprint(tmp_path, {"api": "1"}) != base


# -------------------------------------------------------------------- CORS
def test_cors_allows_only_listed_origins(monkeypatch):
    with TestClient(create_app(service(), cors_origins=["http://localhost:5173"])) as c:
        ok = c.get("/api/status", headers={"Origin": "http://localhost:5173"})
        assert ok.headers["access-control-allow-origin"] == "http://localhost:5173"
        assert "access-control-allow-origin" not in c.get("/api/status", headers={"Origin": "http://evil.example"}).headers
    monkeypatch.setenv("BIZTWIN_CORS_ORIGINS", "http://a.test, http://b.test")
    with TestClient(create_app(service())) as c:
        assert c.get("/api/status", headers={"Origin": "http://b.test"}).headers["access-control-allow-origin"] == "http://b.test"


# ---------------------------------------------------------------- contract
def test_models_reject_undeclared_fields_and_bad_values():
    good = dict(valid=True, reason=None, period="a", previous_period="b", current=1.0, previous=1.0, change=0.0,
                change_kind="relative", change_text="+0.0%", status="stable", direction="flat")
    Compare.model_validate(good)
    with pytest.raises(ValidationError):
        Compare.model_validate({**good, "surprise": 1})                           # an engine field the API does not declare
    with pytest.raises(ValidationError):
        Compare.model_validate({**good, "status": "great"})
    with pytest.raises(ValidationError):
        Status.model_validate({"state": "sleeping", "api_version": "x"})


def test_openapi_documents_endpoints_and_error_states():
    with TestClient(create_app(service(), cors_origins=[])) as c:
        spec = c.get("/openapi.json").json()
    assert set(spec["paths"]) == {"/api/status", "/api/overview"}
    assert {"200", "500", "503"} <= set(spec["paths"]["/api/overview"]["get"]["responses"])
    assert {"meta", "kpis", "monthly", "top_kpis", "assessment"} <= set(spec["components"]["schemas"]["Overview"]["required"])


# ---------------------------------------------------------------- cleaning
def test_clean_makes_everything_strict_json():
    raw = {"a": np.float64("nan"), "b": float("inf"), "c": np.int64(3), "d": np.bool_(True), "e": pd.Period("2018-08", "M"),
           "f": (1, np.float32(2.5)), "g": [{"h": pd.NA}], "i": np.float64(1.5)}
    out = clean(raw)
    assert out == {"a": None, "b": None, "c": 3, "d": True, "e": "2018-08", "f": [1, 2.5], "g": [{"h": None}], "i": 1.5}
    assert type(out["c"]) is int and type(out["d"]) is bool
    json.dumps(out, allow_nan=False)


# ------------------------------------------------------- KPI presentation
def test_comparison_status_direction_and_text():
    k = make_kpis(gmv=(-0.121, 0.738), cancellation_rate=(0.0044, 0.0), on_time_rate=(0.0, None), aov=(-0.029, 0.056))
    g = compare_payload(k["gmv"], k["gmv"].comparison)
    assert (g["status"], g["direction"], g["change_text"]) == ("declining", "bad", "-12.1%")
    y = compare_payload(k["gmv"], k["gmv"].year_over_year)
    assert (y["status"], y["direction"], y["change_text"]) == ("improving", "good", "+73.8%")
    c = compare_payload(k["cancellation_rate"], k["cancellation_rate"].comparison)
    assert (c["status"], c["direction"], c["change_text"]) == ("declining", "bad", "+0.4 pp")     # higher cancellation is worse
    a = compare_payload(k["aov"], k["aov"].comparison)
    assert (a["status"], a["direction"]) == ("stable", "flat")                                   # -2.9% is inside the 5% threshold
    u = compare_payload(k["on_time_rate"], k["on_time_rate"].year_over_year)
    assert (u["status"], u["direction"], u["change_text"], u["valid"]) == ("unavailable", "none", None, False) and u["reason"]


def test_value_text_formats():
    k = make_kpis()
    assert value_text(k["satisfaction"]) == "4.20 / 5" and value_text(k["gmv"]) == "R$ 1.00M"
    assert value_text(k["orders"]) == "10,000" and value_text(k["aov"]) == "R$ 100.00"
    assert value_text(k["cancellation_rate"]) == "1.00%" and value_text(k["on_time_rate"]) == "90.0%"


# --------------------------------------------------------------- real data
@pytest.fixture(scope="module")
def built():
    from src.analysis.drivers import build_order_frame
    from src.analysis.ranking import analyse
    from src.api.overview import build_overview_payload
    from src.assessment.lateness import lateness_summary
    from src.assessment.narrative import assess
    from src.data_pipeline import load_datasets
    from src.kpi import KPIEngine
    d = load_datasets()
    payload = build_overview_payload(d, "test-fingerprint")
    engine = KPIEngine(d["orders"], d["items"], d["reviews"])
    kpis = engine.compute()
    frame = build_order_frame(d["orders"], d["items"], d["reviews"], d["customers"])
    drivers = analyse(frame, d["items"], n_boot=1000)
    c = kpis["gmv"].comparison
    assessment = assess(kpis, drivers, lateness_summary(frame, d["items"], c.current_period, c.previous_period))
    return {"payload": payload, "kpis": kpis, "monthly": engine.monthly(), "drivers": drivers, "assessment": assessment}


@pytest.mark.needs_data
def test_real_payload_meets_the_contract_and_is_strict_json(built):
    p = built["payload"]
    Overview.model_validate(p)
    json.loads(json.dumps(p, allow_nan=False))
    assert p["meta"]["dataset_fingerprint"] == "test-fingerprint" and p["meta"]["window"] == {"start": "2017-01", "end": "2018-08"}
    assert p["meta"]["comparison_months"] == 3 and set(p["meta"]["formula_versions"]) == {"kpi", "health", "drivers"}
    with pytest.raises(ValidationError):
        Overview.model_validate({**p, "unexpected": 1})


@pytest.mark.needs_data
def test_real_kpis_equal_the_engine_and_show_the_agreed_figures(built):
    out = {k["key"]: k for k in built["payload"]["kpis"]}
    assert list(out) == ["gmv", "orders", "aov", "cancellation_rate", "on_time_rate", "satisfaction"]
    for key, e in built["kpis"].items():
        k = out[key]
        assert k["value"] == pytest.approx(e.value) and k["sample_size"] == e.sample_size and k["evidence"] == e.evidence
        for part, comp in (("vs_previous", e.comparison), ("vs_last_year", e.year_over_year)):
            assert k[part]["change"] == pytest.approx(comp.change) and k[part]["valid"] == comp.valid
            assert k[part]["period"] == comp.current_period and k[part]["previous_period"] == comp.previous_period
    assert [out[k]["value_text"] for k in out] == ["R$ 13.54M", "99,092", "R$ 137.37", "0.59%", "91.9%", "4.16 / 5"]
    assert out["gmv"]["vs_previous"]["change_text"] == "-12.1%" and out["gmv"]["vs_last_year"]["change_text"] == "+73.8%"
    assert out["gmv"]["net_gmv_text"] == "R$ 13.45M after removing canceled and unavailable orders"
    assert all(("net_gmv" in k) == (k["key"] == "gmv") for k in out.values())          # only GMV carries the net figure


@pytest.mark.needs_data
def test_real_monthly_series_equals_the_engine(built):
    got = pd.DataFrame(built["payload"]["monthly"]).set_index("month")
    exp = built["monthly"].set_index("month")
    assert list(got.index) == list(exp.index) and len(got) == 25
    for col in ("orders", "gmv", "net_gmv", "aov", "satisfaction", "on_time_rate", "cancellation_rate"):
        pd.testing.assert_series_equal(got[col].astype(float), exp[col].astype(float), check_names=False)
    assert got["in_window"].sum() == 20 and not any(isinstance(v, float) and math.isnan(v) for v in got["gmv"].dropna())


@pytest.mark.needs_data
def test_real_rankings_and_assessment_equal_the_backend(built):
    p, d, a = built["payload"], built["drivers"], built["assessment"]
    assert p["top_kpis"]["headline"] == d["headline"] and p["top_kpis"]["deferred"] == d["rankings"]["deferred"]
    for lens in ("overall", "satisfaction"):
        assert [r["name"] for r in p["top_kpis"]["lenses"][lens]] == [r["name"] for r in d["rankings"][lens]]
        assert [r["impact_level"] for r in p["top_kpis"]["lenses"][lens]] == [r["impact_level"] for r in d["rankings"][lens]]
        assert [r["measure"]["estimate"] for r in p["top_kpis"]["lenses"][lens]] == pytest.approx([r["measure"]["estimate"] for r in d["rankings"][lens]])
    h = p["assessment"]["health"]
    assert h["label"] == a["health"]["label"] == "Needs Attention" and h["trend"] == a["health"]["trend"]
    assert [i["id"] for i in p["assessment"]["insights"]] == [i["id"] for i in a["insights"]]
    assert [x["status"] for x in p["assessment"]["actions"]] == [x["status"] for x in a["actions"]]


@pytest.mark.needs_data
def test_real_service_over_http_and_cache_reuse(built, tmp_path):
    from src.api.app import VERSIONS
    from src.api.overview import build_overview_payload
    from src.data_pipeline import load_datasets

    def make():
        return OverviewService(build=lambda fp: build_overview_payload(load_datasets(), fp),
                               fingerprint=lambda: dataset_fingerprint(Path(DATA_DIR), VERSIONS), cache_path=tmp_path / "o.json")
    s1 = make()
    with TestClient(create_app(s1, cors_origins=[])) as c:
        assert s1.wait(120)
        r = c.get("/api/overview")
        assert r.status_code == 200 and r.json()["kpis"][0]["value_text"] == "R$ 13.54M"
    assert s1.computed == 1
    s2 = make()
    with TestClient(create_app(s2, cors_origins=[])) as c:
        assert s2.wait(60) and s2.computed == 0                                   # served from the disk cache
        assert c.get("/api/overview").json() == r.json()

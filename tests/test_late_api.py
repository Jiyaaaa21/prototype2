"""
Late-delivery API layer: sentences, rows and per-order answers are checked against the engine's own numbers on
planted data, then over HTTP, then (real data) against a hand count.
"""
import dataclasses
import math
import threading
import warnings

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from src.api import late as A
from src.api.app import create_app
from src.api.dynamic import BadInput
from src.api.schemas import Late, LateCheckRequest, LateCheckResult
from src.api.service import NotReady, OverviewService
from src.predict import late as L
from tests.test_late import planted

warnings.filterwarnings("ignore", category=DeprecationWarning)
WINDOW = ("2017-01", "2017-10")


def world(**kw):
    t = planted(**kw)
    k = np.arange(len(t)) % 5
    items = pd.DataFrame({"order_id": t["order_id"], "seller_id": [f"seller{i}abcdefgh" for i in k]})
    sellers = pd.DataFrame({"seller_id": [f"seller{i}abcdefgh" for i in range(5)], "seller_state": ["SP", "RJ", "MG", "SP", "RJ"]})
    return t, items, sellers


@pytest.fixture(scope="module")
def w():
    t, items, sellers = world()
    res = L.evaluate(t)
    return t, items, sellers, res, A.compute_rankings(t, items, sellers)


def payload(w, res=None):
    t, items, sellers, r, rk = w
    return A.build_late_payload(res or r, rk, WINDOW)


def req(**o):
    return LateCheckRequest(**{"seller_state": "SP", "customer_state": "BA", "category": "bed", "promised_days": 10, **o})


# ------------------------------------------------------------------------------------------------------- the payload
def test_payload_meets_the_contract_and_repeats_the_engines_numbers(w):
    r = w[3]
    p = payload(w)
    Late.model_validate(p)
    te = r.periods["test"]
    assert p["status"] == "validated" and p["evidence_model"] == "Model-based estimate" and p["evidence_observed"] == "Empirically validated"
    assert [(b["label"], b["orders"], b["late"]) for b in p["bands"]] == [(b.label, b.orders, b.late) for b in r.bands]
    assert [b["rate_text"] for b in p["bands"]] == [f"{b.rate * 100:.1f}%" for b in r.bands]
    assert p["scores"]["model"] == f"{r.auc_model * 100:.0f}%" and p["scores"]["baseline"] == f"{r.auc_baseline * 100:.0f}%"
    assert [x["orders"] for x in p["periods"]] == [r.periods[k][2] for k in ("train", "calibrate", "test")]
    assert f"{te[2]:,} orders" in p["how"] and f"{round(te[3] * te[2]):,} of them late" in p["how"]
    hi, lo = r.bands[-1], r.bands[0]
    assert f"{hi.rate * 100:.1f}% against {lo.rate * 100:.1f}% for the lowest-risk group" in p["headline"][0]
    assert f"about {hi.rate / lo.rate:.0f}× as likely" in p["headline"][0]
    assert f"riskier {r.auc_model * 100:.0f}% of the time" in p["headline"][1]
    assert p["definition"].startswith("Late means delivered more than 3 days after the date promised")


def test_the_gain_is_stated_in_points_from_the_engines_interval(w):
    r = w[3]
    assert A._points(0.14382, 0.19104) == "between 14 and 19 points better"
    assert payload(w)["scores"]["gain"] == A._points(*r.auc_gain)


def test_the_probability_note_follows_the_reliability_flag(w):
    r = w[3]
    on = payload(w, dataclasses.replace(r, probabilities_reliable=True))
    off = payload(w, dataclasses.replace(r, probabilities_reliable=False))
    assert "held up" in on["probability_note"] and on["calculator"]["shows_probability"] is True
    assert "does not give an exact chance" in off["probability_note"] and off["calculator"]["shows_probability"] is False
    tr, te = r.periods["train"][3], r.periods["test"][3]
    assert f"{tr * 100:.1f}%" in off["probability_note"] and f"{te * 100:.1f}%" in off["probability_note"]


def test_calculator_choices_come_from_the_model(w):
    r = w[3]
    c = payload(w)["calculator"]
    assert [x["value"] for x in c["seller_states"]] == r.model.sellers == ["MG", "RJ", "SP"]
    assert [x["value"] for x in c["customer_states"]] == r.model.customers
    assert [x["value"] for x in c["categories"]] == r.model.all_categories
    assert c["min_days"] == math.ceil(r.model.min_days) and c["max_days"] == math.floor(r.model.max_days)
    assert c["min_days"] <= c["default_days"] <= c["max_days"]
    assert "of all orders from" in c["typical_text"]


@pytest.mark.parametrize("make", [lambda: planted(months=5), lambda: planted(signal_train=False, signal_test=False)])
def test_without_a_validated_model_nothing_predictive_is_shown(w, make):
    t, items, sellers, _, rk = w
    res = L.evaluate(make())
    assert res.status != "validated"
    p = A.build_late_payload(res, rk, WINDOW)
    Late.model_validate(p)
    assert p["status"] == res.status and p["bands"] == [] and p["calculator"] is None and p["scores"] is None
    assert p["headline"][0] == f"No late-delivery risk is shown. {res.reason}"
    assert len(p["rankings"]) == 3 and p["probability_note"] is None and p["caveats"] == []


def test_caveats_use_the_data_ends_and_the_real_counts(w):
    r = w[3]
    text = " ".join(payload(w)["caveats"])
    te = r.periods["test"]
    assert f"{round(te[3] * te[2]):,} of {te[2]:,} orders" in text and "Oct 2017" in text and "weather" in text


# -------------------------------------------------------------------------------------------------------- rankings
def test_rankings_are_observed_rates_with_short_seller_ids_and_honest_recent_text():
    rows = []
    for m, n, late in (("2018-05", 100, 40), ("2018-08", 5, 5)):
        for i in range(n):
            rows.append((f"o{m}{i}", pd.Period(m), i < late, 10.0, "SP", "BA", "bed_bath"))
    t = pd.DataFrame(rows, columns=["order_id", "month", "late", "promised_days", "seller_state", "customer_state", "category"])
    items = pd.DataFrame({"order_id": t["order_id"], "seller_id": "abcdefghijklmnop"})
    sellers = pd.DataFrame({"seller_id": ["abcdefghijklmnop"], "seller_state": ["SP"]})
    rk = A.compute_rankings(t, items, sellers)
    rows = {r["id"]: r["rows"] for r in A._rankings(rk)}
    assert len(rows["routes"]) == 1 and rows["routes"][0]["label"] == "SP → BA"
    assert (rows["routes"][0]["orders"], rows["routes"][0]["late"], rows["routes"][0]["rate_text"]) == (105, 45, "42.9%")
    assert rows["routes"][0]["rate"] == pytest.approx(45 / 105)                                   # the number behind the text, for drawing
    assert rows["sellers"][0]["label"] == "abcdefgh…" and rows["sellers"][0]["detail"] == "SP"
    assert rows["categories"][0]["label"] == "bed bath"
    assert rows["routes"][0]["recent_text"] == "too few orders"                      # only 5 orders in the latest three months
    assert rows["routes"][0]["range_text"].startswith("between ") and " and " in rows["routes"][0]["range_text"]


def test_rankings_say_they_are_not_predictions(w):
    for r in payload(w)["rankings"]:
        assert "not predictions" in r["caption"] and "lower end of the range" in r["caption"]


# ------------------------------------------------------------------------------------------------------- one order
def test_check_places_the_order_in_the_band_its_score_falls_in(w):
    r = w[3]
    for days in (6, 10, 20, 28):
        out = A.check_order(r, req(promised_days=days))
        row = pd.DataFrame({"promised_days": [days], "seller_state": ["SP"], "customer_state": ["BA"], "category": ["bed"]})
        idx = int(L.band_of(r.model.score(row), r.cuts)[0])
        b = r.bands[idx]
        LateCheckResult.model_validate(out)
        assert out["band"] == b.label and out["band_index"] == idx
        assert f"Among {b.orders:,} orders in that group" in out["observed"] and f"{b.rate * 100:.1f}% were late" in out["observed"]
    assert A.check_order(r, req(promised_days=6))["band_index"] > A.check_order(r, req(promised_days=28))["band_index"]


def test_reasons_are_sorted_by_size_and_use_the_odds_wording(w):
    r = w[3]
    out = A.check_order(r, req(promised_days=6))
    assert [x["group"].split(" (")[0] for x in out["reasons"]][0] == "Promised delivery time"       # the planted signal
    first = out["reasons"][0]
    c = r.model.contributions(pd.DataFrame({"promised_days": [6], "seller_state": ["SP"], "customer_state": ["BA"], "category": ["bed"]}))
    mult = math.exp(c["Promised delivery time"])
    assert first["effect"] == "raises"
    assert (f"to about {mult:.1f} times those of an average order" in first["text"]) if mult >= 2 else (f"by about {(mult - 1) * 100:.0f}% compared" in first["text"])
    low = A.check_order(r, req(promised_days=28))["reasons"][0]
    assert low["effect"] == "lowers" and "lowers the odds of a late delivery by about" in low["text"]
    assert len(out["reasons"]) == 3 and out["reasons"][0]["group"] == "Promised delivery time (6 days)"


def test_a_small_push_is_called_little_effect_and_a_big_one_is_not(w, monkeypatch):
    r = w[3]
    monkeypatch.setattr(A, "LITTLE", 100.0)
    out = A.check_order(r, req())
    assert {x["effect"] for x in out["reasons"]} == {"little"} and all("has little effect compared with an average order." in x["text"] for x in out["reasons"])
    monkeypatch.setattr(A, "LITTLE", 0.0)
    assert "little" not in {x["effect"] for x in A.check_order(r, req())["reasons"]}


def test_probability_only_when_the_model_proved_reliable(w):
    r = w[3]
    off = A.check_order(dataclasses.replace(r, probabilities_reliable=False), req())
    on = A.check_order(dataclasses.replace(r, probabilities_reliable=True), req())
    assert off["probability"] is None
    row = pd.DataFrame({"promised_days": [10], "seller_state": ["SP"], "customer_state": ["BA"], "category": ["bed"]})
    p = 1 / (1 + math.exp(-(float(r.model.score(row)[0]) + r.shift)))
    assert on["probability"] == f"Estimated chance of arriving late: about {p * 100:.1f}%."


@pytest.mark.parametrize("bad, text", [({"seller_state": "XX"}, "Unknown seller state"), ({"customer_state": "ZZ"}, "Unknown customer state"),
                                       ({"category": "nope"}, "Unknown product category"),
                                       ({"promised_days": 1}, "must be between"), ({"promised_days": 400}, "must be between"),
                                       ({"promised_days": float("nan")}, "must be between")])
def test_check_rejects_values_the_model_never_saw(w, bad, text):
    with pytest.raises(BadInput, match=text):
        A.check_order(w[3], req(**bad))


def test_check_refuses_when_there_is_no_validated_model(w):
    noise = L.evaluate(planted(signal_train=False, signal_test=False))
    with pytest.raises(BadInput, match="no validated"):
        A.check_order(noise, req())


def test_a_small_category_is_said_to_be_grouped_with_the_others():
    t = planted()
    t["category"] = [f"c{i % 30:02d}" for i in range(len(t))]
    res = L.evaluate(t)
    rare = [c for c in res.model.all_categories if c not in res.model.categories][0]
    common = res.model.categories[0]
    assert A.check_order(res, req(category=rare))["notes"] == ["This category has too few orders of its own, so the model treats it like all the other smaller categories."]
    assert A.check_order(res, req(category=common))["notes"] == []


def test_request_rejects_unknown_fields():
    with pytest.raises(ValidationError):
        LateCheckRequest.model_validate({"seller_state": "SP", "customer_state": "BA", "category": "bed", "promised_days": 5, "extra": 1})


# ------------------------------------------------------------------------------------------------- service and HTTP
def loader_for(world_):
    return lambda: (world_[0], world_[1], world_[2])


def test_service_prepares_in_the_background_and_reports_failure():
    gate = threading.Event()
    wd = world()
    svc = A.LateService(lambda: (gate.wait(5), wd)[1])
    svc.start()
    with pytest.raises(NotReady) as e:
        svc.late()
    assert e.value.state == "preparing"
    gate.set(); assert svc.wait(10)
    assert svc.status()["state"] == "ready" and Late.model_validate(svc.late())

    def boom():
        raise ValueError("no sellers table")
    bad = A.LateService(boom); bad.start(); assert bad.wait(5)
    assert bad.status() == {"state": "failed", "detail": "ValueError: no sellers table"}
    with pytest.raises(NotReady):
        bad.check(req())


def fake_overview():
    return OverviewService(lambda fp: {"meta": {"generated_at": "x"}}, lambda: "fp", None)


def test_http_lifecycle_check_and_errors():
    wd = world()
    svc = A.LateService(loader_for(wd))
    with TestClient(create_app(fake_overview(), cors_origins=[], late_service=svc)) as c:
        assert svc.wait(15)
        r = c.get("/api/predictive/late")
        assert r.status_code == 200 and r.json()["status"] == "validated"
        ok = c.post("/api/predictive/late-check", json={"seller_state": "SP", "customer_state": "BA", "category": "bed", "promised_days": 8})
        assert ok.status_code == 200 and ok.json()["band"] in {b["label"] for b in r.json()["bands"]}
        assert c.post("/api/predictive/late-check", json={"seller_state": "XX", "customer_state": "BA", "category": "bed", "promised_days": 8}).status_code == 422
        assert c.post("/api/predictive/late-check", json={"seller_state": "SP", "customer_state": "BA", "category": "bed", "promised_days": 8, "x": 1}).status_code == 422
        assert c.post("/api/predictive/late-check", json={"seller_state": "SP"}).status_code == 422


def test_http_preparing_failed_and_unconfigured():
    gate = threading.Event()
    wd = world()
    svc = A.LateService(lambda: (gate.wait(5), wd)[1])
    with TestClient(create_app(fake_overview(), cors_origins=[], late_service=svc)) as c:
        r = c.get("/api/predictive/late")
        assert r.status_code == 503 and r.json()["state"] == "preparing"
        assert c.post("/api/predictive/late-check", json=req().model_dump()).status_code == 503
        gate.set(); svc.wait(10)

    def boom():
        raise ValueError("x")
    bad = A.LateService(boom)
    with TestClient(create_app(fake_overview(), cors_origins=[], late_service=bad)) as c:
        bad.wait(5)
        r = c.get("/api/predictive/late")
        assert r.status_code == 500 and r.json()["detail"] == "ValueError: x" and "Traceback" not in r.text
    with TestClient(create_app(fake_overview(), cors_origins=[])) as c:
        assert c.get("/api/predictive/late").status_code == 500 and "not configured" in c.get("/api/predictive/late").json()["detail"]


# --------------------------------------------------------------------------------------------------------- real data
@pytest.fixture(scope="module")
def real():
    t, items, sellers = A.default_loader()
    res = L.evaluate(t)
    return t, items, sellers, res, A.compute_rankings(t, items, sellers)


@pytest.mark.needs_data
def test_real_payload_meets_contract_and_ranking_counts_equal_a_hand_count(real):
    t, items, sellers, res, rk = real
    p = A.build_late_payload(res, rk, ("2017-01", "2018-08"))
    Late.model_validate(p)
    top = p["rankings"][0]["rows"][0]
    a, b = top["label"].split(" → ")
    g = t[(t["seller_state"] == a) & (t["customer_state"] == b)]
    assert (top["orders"], top["late"]) == (len(g), int(g["late"].sum()))
    seller = p["rankings"][1]["rows"][0]
    sid = [s for s in items["seller_id"].unique() if s.startswith(seller["label"][:-1])][0]
    pair = items[items["seller_id"] == sid][["order_id"]].drop_duplicates().merge(t[["order_id", "late"]], on="order_id")
    assert (seller["orders"], seller["late"]) == (len(pair), int(pair["late"].sum()))
    assert p["status"] == "validated" and [x["label"] for x in p["bands"]] == ["Lowest", "Lower", "Higher", "Highest"]


@pytest.mark.needs_data
def test_real_check_for_a_known_bad_route_is_in_a_higher_band_than_a_known_good_one(real):
    res = real[3]
    bad = A.check_order(res, req(seller_state="SP", customer_state="AL", category="bed_bath_table", promised_days=14))
    good = A.check_order(res, req(seller_state="SP", customer_state="SP", category="bed_bath_table", promised_days=14))
    assert bad["band_index"] > good["band_index"]


def test_promised_days_limits_are_inclusive(w):
    m = w[3].model
    lo, hi = math.ceil(m.min_days), math.floor(m.max_days)
    A.check_order(w[3], req(promised_days=lo)); A.check_order(w[3], req(promised_days=hi))
    for bad in (lo - 1, hi + 1):
        with pytest.raises(BadInput):
            A.check_order(w[3], req(promised_days=bad))


def ranking_world(group_sizes: dict, recent: dict):
    """Each route has `size` delivered orders, `recent[route]` of them in the latest three months; half are late."""
    rows = []
    for (a, b), n in group_sizes.items():
        k = recent.get((a, b), 0)
        for i in range(n):
            rows.append((f"{a}{b}{i}", pd.Period("2018-08" if i < k else "2018-01"), i % 2 == 0, 10.0, a, b, "bed"))
    t = pd.DataFrame(rows, columns=["order_id", "month", "late", "promised_days", "seller_state", "customer_state", "category"])
    return t, pd.DataFrame({"order_id": t["order_id"], "seller_id": "s"}), pd.DataFrame({"seller_id": ["s"], "seller_state": ["SP"]})


def test_minimum_orders_and_recent_threshold_are_exact():
    t, items, sellers = ranking_world({("SP", "BA"): 100, ("MG", "PR"): 99, ("RJ", "ES"): 100, ("PE", "CE"): 100},
                                      {("SP", "BA"): 10, ("RJ", "ES"): 9})
    rows = {r["label"]: r for r in A._rankings(A.compute_rankings(t, items, sellers))[0]["rows"]}
    assert set(rows) == {"SP → BA", "RJ → ES", "PE → CE"}                      # 99 orders is below the minimum, 100 is enough
    assert rows["SP → BA"]["recent_text"] == "50.0% of 10 orders"              # exactly 10 recent orders are shown
    assert rows["RJ → ES"]["recent_text"] == "too few orders"                  # 9 are not
    assert rows["PE → CE"]["recent_text"] == "too few orders"


def test_a_big_push_is_said_as_times_and_a_modest_one_as_a_percentage(w, monkeypatch):
    r = w[3]
    row = lambda d: pd.DataFrame({"promised_days": [d], "seller_state": ["SP"], "customer_state": ["BA"], "category": ["bed"]})
    fake = lambda value: (lambda self, df: {"Route": 0.0, "Product category": 0.0, "Promised delivery time": value})
    for value, expected in ((math.log(3.0), "raises the odds of a late delivery to about 3.0 times those of an average order."),
                            (math.log(1.4), "raises the odds of a late delivery by about 40% compared with an average order."),
                            (math.log(2.2), "to about 2.2 times those of an average order."),
                            (math.log(1.99), "raises the odds of a late delivery by about 99% compared with an average order."),
                            (math.log(0.75), "lowers the odds of a late delivery by about 25% compared with an average order.")):
        monkeypatch.setattr(type(r.model), "contributions", fake(value))
        text = [x["text"] for x in A.check_order(r, req())["reasons"] if x["group"].startswith("Promised")][0]
        assert text.endswith(expected), (value, text)

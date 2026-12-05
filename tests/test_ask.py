"""
Ask Your Business Twin. The matcher is tested with hand-made wording; the answers are checked against the real page fixtures,
sentence by sentence, so nothing in an answer can be something the pages do not hold.
"""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from src.api import ask as A
from src.api.app import create_app
from src.api.schemas import AskAnswer, AskCatalog, AskRequest
from src.api.service import NotReady, OverviewService

TEST = Path(__file__).resolve().parent.parent / "web" / "src" / "test"


def fx(name):
    return json.loads((TEST / f"{name}.fixture.json").read_text(encoding="utf-8"))


@pytest.fixture
def svc():
    return A.AskService({k: (lambda k=k: fx(k)) for k in ["overview", "performance", "components", "predictive", "late", "actions", "pricing"]})


# ---- the matcher ----------------------------------------------------------------------------------------------------
def test_phrases_must_appear_in_order_and_next_to_each_other_and_weights_add_up():
    qw = A.words("Please RAISE my prices now")
    assert A.score(qw, {"raise prices": 6}) == 0                      # "my" sits between the two words
    assert A.score(qw, {"raise my prices": 6, "prices": 2, "lower prices": 9}) == 8
    assert A.score(A.words("price rises"), {"price rise": 5}) == 5    # plural endings are ignored
    assert A.score(A.words("price rise"), {"price rise": 5, "price rises": 7, "prices rise": 3}) == 7   # same wording after stemming counts once
    assert A.score(A.words("his"), {"hi": 5}) == 0                    # words of three letters or fewer are left alone
    assert [A.stem(w) for w in ("is", "sales", "late", "class", "orders", "gas")] == ["is", "sale", "late", "class", "order", "gas"]


def test_every_question_finds_itself_and_ids_are_unique_and_have_a_source():
    ids = [q[0] for q in A.Q]
    assert len(ids) == len(set(ids)) == 22
    for qid, _g, text, page, *_ in A.Q:
        assert A.match(text) == (qid, []), text
        assert qid in A.SOURCE_OF and page in A.PAGES


PARAPHRASES = {
    "How are we doing?": "health", "why did my sales drop last quarter": "sales", "what's my GMV": "gmv", "how many orders did we get": "orders",
    "average order value please": "aov", "are customers cancelling a lot": "cancellation_rate", "what percent arrive on time": "on_time_rate",
    "are my customers happy": "satisfaction", "how do I grow sales": "drivers", "what makes customers leave bad reviews": "satisfaction_drivers",
    "what should I focus on": "actions", "which categories sell best": "categories", "what is wrong with my business": "issues",
    "do we know our profit margin": "not_measured", "forecast for next month": "orders_next", "can you predict late orders": "late_risk",
    "which sellers are late the most": "late_where", "what pricing strategy works": "pricing", "should I increase prices": "price_up",
    "should I offer a promotion": "discount", "is free shipping a good idea": "delivery_charge", "what if I do everything at once": "combined",
}


@pytest.mark.parametrize("text,expected", PARAPHRASES.items())
def test_everyday_wording_goes_to_the_right_question(text, expected):
    got, close = A.match(text)
    assert got == expected, (text, A.rank(text)[:3])


def test_wording_that_matches_nothing_gets_a_polite_list_not_a_guess():
    for text in ["what is the weather like", "asdf qwer", "tell me a joke", "who is the president"]:
        assert A.match(text) == (None, [])
    assert [s for s in A._suggest([])] == [{"id": i, "text": A.BY_ID[i][2]} for i in A.STARTERS]


def test_a_close_call_is_not_guessed(monkeypatch):
    monkeypatch.setattr(A, "Q", [("a", "g", "A?", "overview", {"alpha": 4}, None), ("b", "g", "B?", "overview", {"beta": 4}, None),
                                 ("c", "g", "C?", "overview", {"gamma": 3}, None)])
    assert A.match("alpha beta") == (None, ["a", "b"])               # tie
    assert A.match("alpha") == ("a", [])                             # lead of 4 over 0
    monkeypatch.setattr(A, "MIN_SCORE", 5)
    assert A.match("alpha") == (None, ["a"])                         # below the minimum score
    monkeypatch.setattr(A, "MIN_SCORE", 3); monkeypatch.setattr(A, "MIN_MARGIN", 2)
    monkeypatch.setattr(A, "Q", [("a", "g", "A?", "overview", {"alpha": 4, "x": 1}, None), ("b", "g", "B?", "overview", {"beta": 4}, None)])
    assert A.match("alpha x beta") == (None, ["a", "b"])             # 5 v 4: lead of 1 is under the margin of 2
    assert A.match("alpha x") == ("a", [])                           # exactly 5 v 0


def test_close_questions_are_capped_and_ordered_by_score(monkeypatch):
    qs = [(f"q{i}", "g", f"Q{i}?", "overview", {f"w{i}": 1}, None) for i in range(6)]
    monkeypatch.setattr(A, "Q", qs)
    assert A.match("w0 w1 w2 w3 w4 w5")[1] == ["q0", "q1", "q2", "q3"]


# ---- the answers come from the pages, sentence by sentence ----------------------------------------------------------------
def test_key_number_answers_are_the_pages_own_sentences(svc):
    for qid, key in [("gmv", "gmv"), ("orders", "orders"), ("aov", "aov"), ("cancellation_rate", "cancellation_rate"),
                     ("on_time_rate", "on_time_rate"), ("satisfaction", "satisfaction")]:
        k = next(k for k in fx("overview")["kpis"] if k["key"] == key)
        out = svc.ask(None, qid)
        assert out["answer"] == [f"{k['name']}: {k['value_text']}.", k["plain"], f"Limit: {k['limitation']}"]
        assert out["evidence"] == k["evidence"] and out["source_path"] == "/" and out["source_label"] == "Overview"
        assert out["status"] == "answered" and out["question_id"] == qid and out["suggestions"] == [] and out["note"] is None


def test_health_sales_drivers_and_actions_answers(svc):
    o = fx("overview"); h = o["assessment"]["health"]
    out = svc.ask(None, "health")
    assert out["answer"][0] == f"The twin's overall status is {h['label']} ({h['trend']})." and out["answer"][1:1 + len(h["triggers"])] == h["triggers"]
    ins = next(i for i in o["assessment"]["insights"] if i["id"] == "sales_and_orders_deteriorating")
    assert svc.ask(None, "sales")["answer"] == [ins["happened"], ins["matters"]]
    assert svc.ask(None, "drivers")["answer"] == [o["top_kpis"]["headline"][0]]
    assert svc.ask(None, "satisfaction_drivers")["answer"] == o["top_kpis"]["headline"][1:3]
    acts = svc.ask(None, "actions")["answer"]
    assert len(acts) == len(o["assessment"]["actions"]) and acts[0] == f"{o['assessment']['actions'][0]['title']} ({o['assessment']['actions'][0]['status']}). {o['assessment']['actions'][0]['reason']}"


def test_categories_components_and_forward_looking_answers(svc):
    c = fx("performance")["sales_customers"]["category"]; t = c["top"][:3]
    out = svc.ask(None, "categories")
    name = lambda x: x["category"].replace("_", " ")
    assert out["answer"][0] == (f"The largest categories are {name(t[0])} ({t[0]['share'] * 100:.1f}% of sales), {name(t[1])} ({t[1]['share'] * 100:.1f}% of sales) "
                                f"and {name(t[2])} ({t[2]['share'] * 100:.1f}% of sales).")
    assert out["answer"][-2:] == [c["summary"], f"Limit: {c['limitation']}"] and out["source_path"] == "/performance"
    comps = fx("components")
    issues = svc.ask(None, "issues")["answer"]
    assert len(issues) == sum(len(x["issues"]) for x in comps["components"]) and issues[0].startswith("Customer Management: Sales depend on first-time customers.")
    nm = svc.ask(None, "not_measured")["answer"]
    assert nm[-1] == comps["note"] and len(nm) == 1 + sum(len(x["not_measured"]) for x in comps["components"])
    p = fx("predictive")["orders"]
    out = svc.ask(None, "orders_next")
    assert out["answer"] == p["headline"] + p["caveats"][:1] and out["evidence"] == "Model-based estimate" and out["source_path"] == "/predictive"
    l = fx("late")
    assert svc.ask(None, "late_risk")["answer"] == l["headline"] + [l["probability_note"]]
    a = svc.ask(None, "late_where")
    assert a["answer"] == fx("actions")["headline"] and a["source_path"] == "/optimization" and a["evidence"] == "Empirically validated"


def test_pricing_answers_carry_the_assumption_label_and_every_reference(svc):
    d = fx("pricing")
    assert svc.ask(None, "pricing")["answer"] == d["headline"]
    for qid, iid in [("price_up", "price_up_10"), ("discount", "promo_15"), ("delivery_charge", "freight_half"), ("combined", "combined")]:
        i = next(i for i in d["ideas"] if i["id"] == iid)
        out = svc.ask(None, qid)
        assert out["evidence"] == "Assumption-based simulation" and out["answer"][0] == f"{i['label']}: if you {i['changes']}." and out["answer"][1] == i["verdict_text"]
        refs = out["answer"][2:2 + len(i["references"])]
        assert refs == [f"If customers react like {r['reference']}: commission kept {r['commission']}, orders {r['orders']}, sellers receive {r['sellers']}." for r in i["references"]]
        assert out["answer"][2 + len(refs)] == f"Break-even reaction: {i['break_even_text']}. {i['break_even_sentence']}"
        assert out["answer"][3 + len(refs):] == i["notes"]


def test_causal_wording_adds_the_note_only_when_the_question_is_typed(svc):
    typed = svc.ask("Why did sales drop?", None)
    assert typed["question_id"] == "sales" and typed["note"] == A.CAUSAL_NOTE and typed["asked"] == "Why did sales drop?"
    for plain in ["how are sales", "sales drop"]:
        assert svc.ask(plain, None)["note"] is None
    assert svc.ask(None, "sales")["note"] is None and svc.ask(None, "sales")["asked"] == "How are my sales and orders doing?"
    assert svc.ask("what is the reason for my sales decline", None)["note"] == A.CAUSAL_NOTE
    assert svc.ask("the cause of falling sales", None)["note"] == A.CAUSAL_NOTE and svc.ask("because sales", None)["note"] == A.CAUSAL_NOTE


def test_causal_words_in_every_form_and_not_inside_other_words(svc):
    for t in ["what caused the drop in sales", "sales fell, what are the reasons", "what is causing my sales to fall", "sales fell due to what"]:
        assert svc.ask(t, None)["note"] == A.CAUSAL_NOTE, t
    assert svc.ask("sales and the causeway", None)["note"] is None


def test_answers_cope_with_short_or_empty_page_content():
    o = fx("overview")
    o["top_kpis"]["headline"] = o["top_kpis"]["headline"][:2]
    o["assessment"]["health"]["context"] = "Context sentence."
    c = fx("performance"); c["sales_customers"]["category"]["top"] = c["sales_customers"]["category"]["top"][:1]
    comps = fx("components")
    for x in comps["components"]:
        x["issues"] = []
    s = A.AskService({"overview": lambda: o, "performance": lambda: c, "components": lambda: comps})
    assert s.ask(None, "satisfaction_drivers")["answer"] == [o["top_kpis"]["headline"][1]]          # only one sentence exists
    assert s.ask(None, "health")["answer"][-1] == "Context sentence."
    first = c["sales_customers"]["category"]["top"][0]
    assert s.ask(None, "categories")["answer"][0] == f"The largest category is {first['category'].replace('_', ' ')} ({first['share'] * 100:.1f}% of sales)."
    c["sales_customers"]["category"]["top"] = []
    assert s.ask(None, "categories")["answer"][0] == c["sales_customers"]["category"]["summary"]
    assert s.ask(None, "issues")["answer"] == ["No issues were found for any business component."]


def test_not_sure_answer_and_errors(svc):
    out = svc.ask("  tell me a joke ", None)
    assert out["status"] == "not_sure" and out["asked"] == "tell me a joke" and out["answer"] == [] and out["evidence"] is None and out["question_id"] is None
    assert [s["id"] for s in out["suggestions"]] == A.STARTERS and out["note"]
    close = svc.ask("how many orders should i expect", None)
    assert close["status"] in ("answered", "not_sure")
    with pytest.raises(KeyError):
        svc.ask(None, "nope")
    with pytest.raises(NotReady) as e:
        A.AskService({}).ask(None, "gmv")
    assert e.value.state == "failed" and "overview service is not configured" in e.value.detail
    only_overview = A.AskService({"overview": lambda: fx("overview")})
    assert only_overview.ask(None, "gmv")["status"] == "answered"
    with pytest.raises(NotReady):
        only_overview.ask(None, "price_up")


def test_a_page_is_fetched_once_per_question(monkeypatch):
    calls = []
    s = A.AskService({"overview": lambda: calls.append(1) or fx("overview")})
    s.ask(None, "health"); assert calls == [1]


def test_catalog_lists_each_question_once_in_groups():
    c = A.catalog(); AskCatalog.model_validate(c)
    flat = [q["id"] for g in c["groups"] for q in g["questions"]]
    assert flat == [q[0] for q in A.Q] or sorted(flat) == sorted(q[0] for q in A.Q)
    assert len(flat) == len(set(flat)) == len(A.Q) and [g["title"] for g in c["groups"]][0] == "How the business is doing"
    assert c["limits"] == A.LIMITS and c["intro"] == A.INTRO
    from src.api.plain import EXPLAIN
    assert c["explain"] == {k: EXPLAIN[k] for k in ("Empirically validated", "Model-based estimate", "Assumption-based simulation", "Insufficient evidence")}
    used = {q["evidence"] for q in (A.AskService({k: (lambda k=k: fx(k)) for k in ["overview", "performance", "components", "predictive", "late", "actions", "pricing"]}).ask(None, i[0]) for i in A.Q)}
    assert used <= set(c["explain"])                                # every label an answer can carry is explained


def test_request_needs_exactly_one_of_question_or_id():
    AskRequest(question="hi"); AskRequest(question_id="gmv")
    for bad in ({}, {"question": "a", "question_id": "gmv"}, {"question": ""}, {"question": "   "}, {"question": "x" * 301}, {"question_id": ""}, {"question": "a", "z": 1}):
        with pytest.raises(ValidationError):
            AskRequest(**bad)
    AskRequest(question="x" * 300)


def overview_stub():
    return OverviewService(lambda fp: {"meta": {"generated_at": "x"}}, lambda: "fp", None)


def test_http_catalog_answers_and_errors(svc):
    with TestClient(create_app(overview_stub(), cors_origins=[], ask_service=svc)) as cl:
        assert cl.get("/api/ask").json() == A.catalog()
        ok = cl.post("/api/ask", json={"question": "Why did sales drop?"}); assert ok.status_code == 200 and AskAnswer.model_validate(ok.json()).question_id == "sales"
        assert cl.post("/api/ask", json={"question_id": "gmv"}).json()["question_id"] == "gmv"
        assert cl.post("/api/ask", json={"question": "tell me a joke"}).json()["status"] == "not_sure"
        assert cl.post("/api/ask", json={"question_id": "nope"}).status_code == 404
        for body in ({}, {"question": ""}, {"question": "a", "question_id": "gmv"}):
            assert cl.post("/api/ask", json=body).status_code == 422


def test_http_is_503_while_a_page_is_preparing():
    def preparing():
        raise NotReady("preparing")
    with TestClient(create_app(overview_stub(), cors_origins=[], ask_service=A.AskService({"overview": preparing}))) as cl:
        assert cl.post("/api/ask", json={"question_id": "gmv"}).status_code == 503


def test_default_app_wires_the_services_it_has():
    with TestClient(create_app(overview_stub(), cors_origins=[])) as cl:
        assert cl.get("/api/ask").status_code == 200
        r = cl.post("/api/ask", json={"question_id": "price_up"})
        assert r.status_code == 500 and "not configured" in r.json()["detail"]

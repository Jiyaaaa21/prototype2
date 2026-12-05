"""
Ask Your Business Twin. The owner types a question; it is matched to one of a fixed list of questions, and the answer is put
together only from sentences and figures the other pages already show (nothing is calculated or written here that those pages
do not hold). If no question matches clearly, the page says so and offers the closest questions instead of guessing.
"""
from __future__ import annotations

import re
from typing import Callable

from src.api.plain import EXPLAIN
from src.api.schemas import AskAnswer, AskCatalog
from src.api.service import NotReady

ASK_VERSION = "ask-1.0"
MIN_SCORE = 3          # a question needs at least this much matching wording
MIN_MARGIN = 1         # ...and must lead the next question by at least this much
SUGGEST = 4            # how many close questions to offer when nothing matches clearly
CAUSAL = {"why", "cause", "causes", "caused", "causing", "because", "reason", "reasons", "due"}
CAUSAL_NOTE = "These figures show what moved together in past data. They do not prove what caused it."

PAGES = {
    "overview": ("Overview", "/"), "performance": ("Business Performance", "/performance"),
    "components": ("Business Components", "/components"), "predictive": ("Predictive Insights", "/predictive"),
    "optimization": ("Optimization", "/optimization"),
}


def stem(word: str) -> str:
    """Drop a plural 's' so 'prices' and 'price' match (words ending in 'ss' and very short words are left alone)."""
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def words(text: str) -> list[str]:
    return [stem(w) for w in re.findall(r"[a-z0-9]+", text.lower())]


def score(question_words: list[str], phrases: dict[str, int]) -> int:
    """Sum the weights of the phrases found, in order and next to each other, in the question.
    Phrases that read the same after plural endings are dropped are counted once (the larger weight)."""
    unique: dict[tuple[str, ...], int] = {}
    for phrase, weight in phrases.items():
        key = tuple(words(phrase))
        unique[key] = max(weight, unique.get(key, 0))
    n = len(question_words)
    return sum(w for p, w in unique.items() if any(tuple(question_words[i:i + len(p)]) == p for i in range(n - len(p) + 1)))


# ---- answer builders: each takes the payloads it needs and returns (sentences, evidence) ----------------------------------
def _kpi(key: str):
    def build(src):
        k = next(k for k in src("overview")["kpis"] if k["key"] == key)
        return [f"{k['name']}: {k['value_text']}.", k["plain"], f"Limit: {k['limitation']}"], k["evidence"]
    return build


def _health(src):
    h = src("overview")["assessment"]["health"]
    out = [f"The twin's overall status is {h['label']} ({h['trend']})."] + h["triggers"]
    if h.get("context"):
        out.append(h["context"])
    return out, "Empirically validated"


def _insight(iid: str, with_matters: bool = True):
    def build(src):
        i = next(i for i in src("overview")["assessment"]["insights"] if i["id"] == iid)
        return [i["happened"]] + ([i["matters"]] if with_matters else []), i["evidence"]
    return build


def _top_headline(*idx: int):
    def build(src):
        h = src("overview")["top_kpis"]["headline"]
        return [h[i] for i in idx if i < len(h)], "Empirically validated"
    return build


def _actions(src):
    acts = src("overview")["assessment"]["actions"]
    return [f"{a['title']} ({a['status']}). {a['reason']}" for a in acts], "Empirically validated"


def _categories(src):
    c = src("performance")["sales_customers"]["category"]
    top = [f"{t['category'].replace('_', ' ')} ({t['share'] * 100:.1f}% of sales)" for t in c["top"][:3]]
    lead = f"The largest categories are {', '.join(top[:-1])} and {top[-1]}." if len(top) > 1 else (f"The largest category is {top[0]}." if top else "")
    return [s for s in (lead, c["summary"], f"Limit: {c['limitation']}") if s], "Empirically validated"


def _issues(src):
    out = [f"{c['name']}: {i['title']}. {i['happened']}" for c in src("components")["components"] for i in c["issues"]]
    return out or ["No issues were found for any business component."], "Empirically validated"


def _not_measured(src):
    d = src("components")
    out = [f"{c['name']}: {n['name']} ({n['availability']}). {n['limitation']}" for c in d["components"] for n in c["not_measured"]]
    return out + [d["note"]], "Empirically validated"


def _orders_next(src):
    o = src("predictive")["orders"]
    return o["headline"] + o["caveats"][:1], o["evidence"]


def _late_risk(src):
    d = src("late")
    return d["headline"] + ([d["probability_note"]] if d.get("probability_note") else []), d["evidence_model"]


def _late_where(src):
    d = src("actions")
    return d["headline"], d["evidence_observed"]


def _pricing_overview(src):
    d = src("pricing")
    return d["headline"], d["evidence"]


def _idea(iid: str):
    def build(src):
        d = src("pricing")
        i = next(i for i in d["ideas"] if i["id"] == iid)
        out = [f"{i['label']}: if you {i['changes']}.", i["verdict_text"]]
        out += [f"If customers react like {r['reference']}: commission kept {r['commission']}, orders {r['orders']}, sellers receive {r['sellers']}." for r in i["references"]]
        out += [f"Break-even reaction: {i['break_even_text']}. {i['break_even_sentence']}"] + i["notes"]
        return out, d["evidence"]
    return build


# id, group, canonical question, page, matching phrases (weight), answer builder, sources it needs
Q = [
    ("health", "How the business is doing", "How is my business doing overall?", "overview",
     {"how is my business": 4, "business doing": 4, "overall": 3, "health": 3, "status": 2, "how am i doing": 4, "how are we doing": 4, "performing": 3, "performance": 2}, _health),
    ("sales", "How the business is doing", "How are my sales and orders doing?", "overview",
     {"sales": 3, "revenue": 3, "sales drop": 2, "sales decline": 2, "sales down": 2, "sales fall": 2, "orders drop": 3, "orders decline": 3, "orders down": 3, "orders fall": 3, "sales and orders": 3}, _insight("sales_and_orders_deteriorating")),
    ("gmv", "Key numbers", "What are my total sales (GMV)?", "overview", {"gmv": 5, "total sales": 5, "how much did we sell": 5, "how much sales": 4, "sales value": 4, "sales total": 4}, _kpi("gmv")),
    ("orders", "Key numbers", "How many orders do I have?", "overview", {"how many orders": 5, "number of orders": 5, "order count": 4, "total orders": 5, "orders do i have": 5}, _kpi("orders")),
    ("aov", "Key numbers", "What is my average order value?", "overview", {"average order value": 6, "aov": 5, "typical order": 4, "average order": 4, "spend per order": 4, "order value": 4, "basket": 3}, _kpi("aov")),
    ("cancellation_rate", "Key numbers", "What is my cancellation rate?", "overview", {"cancellation": 5, "cancelling": 5, "cancel": 4, "canceled": 4, "cancelled": 4}, _kpi("cancellation_rate")),
    ("on_time_rate", "Key numbers", "What share of deliveries arrive on time?", "overview", {"on time": 5, "on-time": 5, "ontime": 5, "arrive on time": 5, "delivered on time": 5, "delivery rate": 3, "punctual": 4}, _kpi("on_time_rate")),
    ("satisfaction", "Key numbers", "How satisfied are my customers?", "overview", {"satisfied": 5, "satisfaction": 5, "review score": 5, "reviews": 3, "ratings": 3, "how happy": 4, "customer happiness": 4, "happy": 3}, _kpi("satisfaction")),
    ("drivers", "What moves the numbers", "What drives my sales?", "overview", {"drives my sales": 6, "drive sales": 5, "drives sales": 5, "what moves sales": 5, "sales driver": 5, "grow sales": 4, "increase sales": 4, "boost sales": 4, "what affects sales": 5, "sales growth": 4}, _top_headline(0)),
    ("satisfaction_drivers", "What moves the numbers", "What affects customer satisfaction?", "overview", {"affects satisfaction": 6, "affect satisfaction": 6, "affects customer satisfaction": 6, "improve satisfaction": 5, "improve reviews": 5, "bad reviews": 5, "low review": 5, "review score drivers": 5, "unhappy customers": 5, "repeat purchase": 4, "repeat customers": 4, "customers come back": 4, "loyalty": 4}, _top_headline(1, 2)),
    ("actions", "What to do", "What should I do next?", "overview", {"what should i do": 6, "what do i do": 5, "next step": 4, "recommend": 4, "recommendation": 4, "focus on": 5, "priorities": 4, "priority": 3, "action": 3, "advice": 4, "what to do": 5}, _actions),
    ("categories", "Products and sellers", "Which product categories sell the most?", "performance", {"categories": 5, "category": 5, "best selling": 5, "best seller": 4, "top products": 5, "which products": 5, "product mix": 4, "what sells": 5, "top selling": 5}, _categories),
    ("issues", "Business areas", "Which parts of the business have problems?", "components", {"problems": 5, "problem": 4, "issues": 5, "issue": 4, "what is wrong": 6, "weak": 3, "wrong": 3, "concerns": 4, "worries": 4, "areas": 2, "components": 3}, _issues),
    ("not_measured", "Business areas", "What can't the twin measure?", "components", {"measure": 4, "cannot measure": 6, "can't measure": 6, "not measured": 6, "unavailable": 4, "missing data": 5, "what data": 3, "limits": 3, "limitation": 3, "blind spot": 5, "not available": 4, "profit": 4, "margin": 4, "churn": 4, "marketing spend": 5, "acquisition cost": 5, "lifetime value": 5}, _not_measured),
    ("orders_next", "Looking ahead", "How many orders should I expect next month?", "predictive", {"next month": 8, "forecast": 8, "expect": 3, "outlook": 5, "predict orders": 5, "coming month": 5, "future orders": 5, "prediction": 3, "projected": 4, "projection": 4, "upcoming": 3}, _orders_next),
    ("late_risk", "Looking ahead", "Can the twin predict which orders will be late?", "predictive", {"predict late": 6, "late risk": 6, "risk of late": 6, "will be late": 5, "likely to be late": 6, "chance of late": 6, "probability of late": 6, "late prediction": 6, "late delivery prediction": 6, "which orders late": 5, "which orders will be late": 6}, _late_risk),
    ("late_where", "What to do", "Where should I act on late deliveries?", "optimization", {"late": 3, "late deliveries": 5, "delays": 4, "delayed": 4, "delay": 3, "slow delivery": 5, "lateness": 4, "which sellers": 4, "which routes": 4, "worst sellers": 5, "worst routes": 5, "act on late": 6, "fix late": 5, "reduce late": 5}, _late_where),
    ("pricing", "Pricing ideas", "Which pricing ideas are worth testing?", "optimization", {"pricing": 5, "pricing ideas": 6, "price ideas": 6, "which pricing": 6, "pricing strategy": 5, "price strategy": 5, "pricing options": 5}, _pricing_overview),
    ("price_up", "Pricing ideas", "Should I raise prices?", "optimization", {"raise prices": 6, "raise price": 6, "increase prices": 6, "increase price": 6, "price increase": 6, "higher prices": 5, "charge more": 5, "price up": 5, "price rise": 6, "raise my prices": 6}, _idea("price_up_10")),
    ("discount", "Pricing ideas", "Should I run a discount?", "optimization", {"discount": 6, "promo": 5, "promotion": 5, "sale price": 4, "coupon": 5, "lower prices": 5, "cut prices": 5, "reduce prices": 5, "price cut": 5, "price drop": 5}, _idea("promo_15")),
    ("delivery_charge", "Pricing ideas", "Should I cut delivery charges?", "optimization", {"delivery charge": 6, "delivery charges": 6, "shipping": 5, "freight": 5, "free shipping": 6, "shipping cost": 5, "shipping fee": 5, "delivery fee": 6, "delivery cost": 5}, _idea("freight_half")),
    ("combined", "Pricing ideas", "What if I change price, discount and delivery charge together?", "optimization", {"together": 8, "combined": 8, "combination": 8, "several": 5, "several changes": 5, "at once": 8, "all three": 4, "mix of": 3, "price and discount": 5, "multiple changes": 5}, _idea("combined")),
]
NEEDS = {"overview": {"health", "sales", "gmv", "orders", "aov", "cancellation_rate", "on_time_rate", "satisfaction", "drivers", "satisfaction_drivers", "actions"},
         "performance": {"categories"}, "components": {"issues", "not_measured"}, "predictive": {"orders_next"}, "late": {"late_risk"},
         "actions": {"late_where"}, "pricing": {"pricing", "price_up", "discount", "delivery_charge", "combined"}}
SOURCE_OF = {qid: s for s, ids in NEEDS.items() for qid in ids}
BY_ID = {q[0]: q for q in Q}

LIMITS = ["Answers are taken from calculations the other pages already show; nothing new is estimated here.",
          "If your question is not matched clearly, the twin says so and shows the closest questions instead of guessing.",
          "The twin shows what moved together in past data. It does not prove causes, and it does not make decisions for you."]
INTRO = ("Ask a question about your business in plain words, or pick one below. Every answer comes from the twin's own validated "
         "calculations, shows how strong its evidence is, and points to the page that holds the details.")


def catalog() -> dict:
    groups: dict[str, list[dict]] = {}
    for qid, group, text, *_ in Q:
        groups.setdefault(group, []).append({"id": qid, "text": text})
    return AskCatalog.model_validate({"intro": INTRO, "groups": [{"title": g, "questions": qs} for g, qs in groups.items()], "limits": LIMITS,
                                  "explain": {k: EXPLAIN[k] for k in EVIDENCE_LABELS}}).model_dump()


def rank(text: str) -> list[tuple[int, str]]:
    qw = words(text)
    scored = sorted(((score(qw, q[4]), q[0]) for q in Q), key=lambda t: (-t[0], [x[0] for x in Q].index(t[1])))
    return scored


def match(text: str) -> tuple[str | None, list[str]]:
    """The one clearly best question, or None with the closest few."""
    ranked = rank(text)
    (s1, id1), (s2, _id2) = ranked[0], ranked[1]
    if s1 >= MIN_SCORE and s1 - s2 >= MIN_MARGIN:
        return id1, []
    return None, [i for s, i in ranked if s > 0][:SUGGEST]


EVIDENCE_LABELS = ["Empirically validated", "Model-based estimate", "Assumption-based simulation", "Insufficient evidence"]
STARTERS = ["health", "orders_next", "actions", "price_up"]


def _suggest(ids: list[str]) -> list[dict]:
    return [{"id": i, "text": BY_ID[i][2]} for i in (ids or STARTERS)]


class AskService:
    """`sources` maps a source name (overview, performance, ...) to a function returning that page's payload."""

    def __init__(self, sources: dict[str, Callable[[], dict]]) -> None:
        self._sources = sources

    def catalog(self) -> dict:
        return catalog()

    def _source(self, name: str) -> dict:
        fn = self._sources.get(name)
        if fn is None:
            raise NotReady("failed", f"The {name} service is not configured.")
        return fn()

    def ask(self, text: str | None, question_id: str | None) -> dict:
        asked = (text or "").strip()
        if question_id is not None:
            if question_id not in BY_ID:
                raise KeyError(f"Unknown question: {question_id}")
            qid, close = question_id, []
        else:
            qid, close = match(asked)
        if qid is None:
            return AskAnswer.model_validate({
                "status": "not_sure", "asked": asked, "question_id": None, "question": None, "answer": [], "evidence": None,
                "source_label": None, "source_path": None, "note": "The twin has no validated answer to that as worded. Try one of these.",
                "suggestions": _suggest(close)}).model_dump()
        _, _g, canonical, page, _p, build = BY_ID[qid]
        cache: dict[str, dict] = {}

        def src(name: str) -> dict:
            if name not in cache:
                cache[name] = self._source(name)
            return cache[name]
        answer, evidence = build(src)
        label, path = PAGES[page]
        causal = bool(CAUSAL & set(re.findall(r"[a-z]+", asked.lower())))
        return AskAnswer.model_validate({
            "status": "answered", "asked": asked or canonical, "question_id": qid, "question": canonical, "answer": answer, "evidence": evidence,
            "source_label": label, "source_path": path, "note": CAUSAL_NOTE if causal else None, "suggestions": []}).model_dump()

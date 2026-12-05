"""
Tests for src/analysis (drivers, dependency graph, ranking).

Synthetic tests use constructed data with answers worked out by hand.
Real-data tests compare against independent SQLite / SciPy / NumPy calculations.
"""
import json
import sqlite3

import numpy as np
import pandas as pd
import pytest

from config.settings import DATA_DIR
from src.analysis import drivers as dr
from src.analysis.dependency import NODES, DependencyGraph, Edge, build_edges
from src.analysis.ranking import NO_EFFECT, _level, analyse, rank_top_kpis

Z = 1.959964


# ------------------------------------------------------------ synthetic data
from tests.helpers import MONTHS8, World


# ------------------------------------------------------------- decomposition
def test_decomposition_orders_only():
    w, c = World(), 0
    for m, n in zip(MONTHS8, [10, 12, 9, 15, 11, 14, 13, 16]):
        for _ in range(n):
            c += 1; w.order(m, cust=f"u{c}")
    d = dr.gmv_decomposition(w.frame(), ("2017-01", "2017-08"), n_boot=50)
    assert d["factors"]["orders"]["share"] == pytest.approx(1.0, abs=1e-9)
    assert d["factors"]["completion"]["share"] == pytest.approx(0.0, abs=1e-9)
    assert d["factors"]["aov"]["share"] == pytest.approx(0.0, abs=1e-9)


def test_decomposition_order_value_only():
    w, c = World(), 0
    for m, p in zip(MONTHS8, [100, 120, 90, 150, 110, 140, 130, 160]):
        for _ in range(10):
            c += 1; w.order(m, cust=f"u{c}", price=p)
    d = dr.gmv_decomposition(w.frame(), ("2017-01", "2017-08"), n_boot=50)
    assert d["factors"]["aov"]["share"] == pytest.approx(1.0, abs=1e-9)
    assert d["factors"]["orders"]["share"] == pytest.approx(0.0, abs=1e-9)


def test_decomposition_shares_sum_to_one_and_cancellations_lower_completion():
    rng = np.random.default_rng(3)
    w, c = World(), 0
    for m in MONTHS8:
        for i in range(int(rng.integers(20, 40))):
            c += 1
            w.order(m, cust=f"u{c}", price=float(rng.integers(50, 200)),
                    status="canceled" if rng.random() < 0.15 else "delivered")
    d = dr.gmv_decomposition(w.frame(), ("2017-01", "2017-08"), n_boot=50)
    s = sum(v["share"] for v in d["factors"].values())
    assert s == pytest.approx(1.0, abs=1e-9)
    assert 0.80 < d["facts"]["completion"] < 0.90          # about 15% canceled
    assert d["facts"]["gmv"] > d["facts"]["net_gmv"]
    assert d["facts"]["canceled_unavailable_gmv_share"] == pytest.approx(1 - d["facts"]["net_gmv"] / d["facts"]["gmv"])


def test_orders_without_items_lower_completion_but_not_order_value():
    w, c = World(), 0
    for m, extra in zip(MONTHS8, [0, 1, 0, 1, 0, 1, 0, 1]):
        for i in range(10):
            c += 1
            w.order(m, cust=f"u{c}", price=None if i < 2 + extra else 100.0, freight=0.0)   # 2-3 orders per month have no items
    d = dr.gmv_decomposition(w.frame(), ("2017-01", "2017-08"), n_boot=50)
    # 4 months with 2 empty orders + 4 months with 3 empty orders = 20 empty of 80, so 60 of 80 orders have items
    assert d["facts"]["completion"] == pytest.approx(60 / 80)
    assert d["facts"]["aov"] == pytest.approx(100.0)                   # empty orders do not dilute order value


def test_decomposition_split_uses_history_before_the_window():
    w, c = World(), 0
    for _ in range(20):                       # January: 20 first-time customers (outside the window)
        c += 1; w.order("2017-01", cust=f"u{c}")
    new_per_month = [5, 8, 6, 9, 7, 10, 4]    # Feb..Aug; repeat orders are a constant 3 per month
    n = 100
    for m, k in zip(MONTHS8[1:], new_per_month):
        for _ in range(k):
            n += 1; w.order(m, cust=f"new{n}")
        for j in range(3):
            w.order(m, cust=f"u{j + 1}")      # repeat buyers from January
    d = dr.gmv_decomposition(w.frame(), ("2017-02", "2017-08"), n_boot=50)
    assert d["orders_split"]["new"]["share"] == pytest.approx(1.0, abs=1e-9)
    assert d["orders_split"]["repeat"]["share"] == pytest.approx(0.0, abs=1e-9)
    assert d["facts"]["repeat_order_share"] == pytest.approx(21 / (sum(new_per_month) + 21))


def test_decomposition_requires_enough_months():
    w = World()
    for m in MONTHS8[:3]:
        w.order(m, cust=m)
    with pytest.raises(ValueError):
        dr.gmv_decomposition(w.frame(), ("2017-01", "2017-03"), n_boot=10)


# ---------------------------------------------------------------- regression
def test_ols_robust_matches_closed_form_for_one_regressor():
    rng = np.random.default_rng(5)
    x = rng.normal(size=200); y = 2 + 0.5 * x + rng.normal(size=200) * (1 + np.abs(x))
    beta, se, r2 = dr.ols_robust(np.column_stack([np.ones(200), x]), y)
    xc = x - x.mean(); sxx = (xc ** 2).sum()
    b1 = (xc * (y - y.mean())).sum() / sxx
    e = y - y.mean() - b1 * xc
    se1 = np.sqrt(200 / 198 * (xc ** 2 * e ** 2).sum() / sxx ** 2)       # HC1, one regressor + intercept
    assert beta[1] == pytest.approx(b1, rel=1e-10) and se[1] == pytest.approx(se1, rel=1e-10)
    assert r2 == pytest.approx(np.corrcoef(x, y)[0, 1] ** 2, rel=1e-10)


def test_delay_buckets_and_boundaries_by_hand():
    w, c = World(), 0
    # delay in days relative to the estimate (a boundary value belongs to the lower bucket)
    for delay, score in [(-2, 5), (0, 4), (1, 3), (3, 3), (3.5, 2), (7, 2), (8, 1), (20, 1)]:
        c += 1
        w.order("2017-03", cust=f"u{c}", est="2017-03-20", delivered=pd.Timestamp("2017-03-20") + pd.Timedelta(days=delay),
                score=score, price=50.0 + 17 * c * (1 + c % 3), freight=5.0 + (c * c) % 11, n_items=1 + c % 3)
    s = dr.delivery_to_satisfaction(w.frame(), ("2017-01", "2017-12"))
    b = {x["bucket"]: x for x in s["buckets"]}
    assert [b[k]["n"] for k in ("On time", "1-3 days late", "3-7 days late", "More than 7 days late")] == [2, 2, 2, 2]
    assert [b[k]["mean_score"] for k in ("On time", "1-3 days late", "3-7 days late", "More than 7 days late")] == [4.5, 3.0, 2.0, 1.0]


def test_regression_fails_clearly_when_a_predictor_is_constant():
    X = np.column_stack([np.ones(10), np.arange(10.0), np.ones(10)])      # third column duplicates the intercept
    with pytest.raises(ValueError, match="constant or perfectly collinear"):
        dr.ols_robust(X, np.arange(10.0))


def test_regression_fails_clearly_when_the_outcome_is_constant():
    X = np.column_stack([np.ones(10), np.arange(10.0)])
    with pytest.raises(ValueError, match="outcome does not vary"):
        dr.ols_robust(X, np.full(10, 4.0))


def test_order_split_is_undefined_not_nan_when_monthly_orders_do_not_vary():
    w, c = World(), 0
    for m, p in zip(MONTHS8, [100, 120, 90, 150, 110, 140, 130, 160]):
        for _ in range(10):
            c += 1; w.order(m, cust=f"u{c}", price=p)
    d = dr.gmv_decomposition(w.frame(), ("2017-01", "2017-08"), n_boot=50)
    assert d["orders_split"] is None
    json.dumps(d)                                                      # no NaN leaks into the output


def test_orders_missing_an_estimate_date_never_count_as_on_time():
    w = World()
    w.order("2017-03", cust="no-estimate", est=None, delivered="+5d", score=5)      # cannot be judged late or on time
    for c in range(1, 9):                                         # 8 judgeable orders: 3 late (c = 2, 5, 7), 5 on time
        w.order("2017-03", cust=f"u{c}", est="2017-03-20",
                delivered=f"2017-03-{23 + c}" if c in (2, 5, 7) else f"2017-03-{10 + c}", score=1 if c in (2, 5, 7) else 4 + c % 2,
                price=60.0 + 13 * c * (1 + c % 3), freight=4.0 + (c * c) % 7, n_items=1 + c % 3)
    s = dr.delivery_to_satisfaction(w.frame(), ("2017-01", "2017-12"))
    assert s["n"] == 8
    assert s["buckets"][0]["n"] == 5 and sum(x["n"] for x in s["buckets"]) == 8   # the no-estimate order is in no bucket


# ------------------------------------------------------------- repeat purchase
def repeat_world(late_repeat=10, ontime_repeat=20):
    w = World()
    def customer(tag, first_delivered, score, repeats, status="delivered", first_ts="2017-03-01"):
        w.order(first_ts, cust=tag, status=status, est="2017-03-10" if first_ts == "2017-03-01" else "+10d",
                delivered=first_delivered, score=score)
        if repeats == "within":
            w.order("2017-04-15", cust=tag, est=None, delivered=None)
        elif repeats == "after":
            w.order("2017-10-15", cust=tag, est=None, delivered=None)     # 228 days later: not a repeat
    for i in range(100):                      # late first delivery, score 1
        customer(f"L{i}", "2017-03-15", 1, "within" if i < late_repeat else ("after" if i < late_repeat + 10 else None))
    for i in range(100):                      # on-time first delivery, score 5
        customer(f"T{i}", "2017-03-08", 5, "within" if i < ontime_repeat else ("after" if i < ontime_repeat + 10 else None))
    customer("tooLate", "2017-09-10", 1, "within", first_ts="2017-09-01")   # follow-up not fully observed
    customer("notDelivered", None, None, "within", status="canceled")        # first order never delivered
    return w


def test_repeat_gaps_by_hand():
    r = dr.repeat_purchase_gaps(repeat_world().frame(), ("2017-01", "2017-12"))
    assert r["cohort_size"] == 200
    v = r["late_vs_on_time"]
    assert (v["n_a"], v["n_b"]) == (100, 100) and v["rate_a"] == 0.10 and v["rate_b"] == 0.20
    se = np.sqrt(0.1 * 0.9 / 100 + 0.2 * 0.8 / 100)
    assert v["diff"] == pytest.approx(-0.10) and v["ci"] == pytest.approx([-0.10 - Z * se, -0.10 + Z * se], abs=1e-5)
    assert v["distinguishable"] is True
    assert r["low_vs_high_score"]["diff"] == pytest.approx(-0.10)      # same groups: score 1 vs 5


def test_group_comparison_fails_clearly_when_a_comparison_group_is_empty():
    w = World()
    w.order("2017-03-01", cust="only", est="2017-03-10", delivered="2017-03-08", score=5)       # on time: no late group to compare
    with pytest.raises(ValueError, match="Not enough customers"):
        dr.repeat_purchase_gaps(w.frame(), ("2017-01", "2017-12"))
    assert len(dr.repeat_cohort(w.frame(), ("2017-01", "2017-12"))) == 1                         # the cohort itself is still available


def test_repeat_gap_inside_noise_is_not_distinguishable():
    r = dr.repeat_purchase_gaps(repeat_world(10, 12).frame(), ("2017-01", "2017-12"))
    v = r["late_vs_on_time"]
    assert v["diff"] == pytest.approx(-0.02) and v["distinguishable"] is False and v["ci"][0] < 0 < v["ci"][1]


# ---------------------------------------------------------------- sellers
def test_seller_link_perfect_rank_relationship_and_minimum_orders():
    w, c = World(), 0
    for k in range(7):                         # seller k: k late orders out of 6
        for j in range(6):
            c += 1
            late = j < k
            w.order("2017-05", cust=f"u{c}", seller=f"s{k}", est="2017-05-20",
                    delivered="2017-05-25" if late else "2017-05-15", score=1 if late else 5)
    for j in range(2):                         # a seller with only 2 orders is excluded
        c += 1; w.order("2017-05", cust=f"u{c}", seller="tiny", est="2017-05-20", delivered="2017-05-15", score=5)
    r = dr.seller_delivery_link(w.frame(), w.items_df(), ("2017-01", "2017-12"), min_orders=6, n_boot=100)
    assert r["n_sellers"] == 7 and r["spearman"] == pytest.approx(-1.0) and r["distinguishable"] is True


# --------------------------------------------------------------- dependency
def test_indirect_path_rated_by_weakest_link():
    edges = [Edge("late_days", "satisfaction", "association", -1, "Model-based estimate", ""),
             Edge("satisfaction", "repeat_purchase", "association_ns", 0, "Model-based estimate", ""),
             Edge("repeat_purchase", "net_gmv", "identity", 1, "Empirically validated", ""),
             Edge("orders", "net_gmv", "identity", 1, "Empirically validated", ""),
             Edge("price", "orders", "untestable", 0, "Insufficient evidence", "")]
    paths = {" > ".join(p["chain"]): p for p in DependencyGraph(edges).indirect_paths()}
    chain = paths["late_days > satisfaction > repeat_purchase > net_gmv"]
    assert chain["supported"] is False and chain["weakest_link"] == "satisfaction -> repeat_purchase"
    assert paths["orders > net_gmv"]["supported"] is True
    assert paths["price > orders > net_gmv"]["supported"] is False and paths["price > orders > net_gmv"]["weakest_kind"] == "untestable"


def test_graph_neighbours_and_matrix_labels():
    g = DependencyGraph([Edge("late_days", "satisfaction", "association", -1, "e", ""),
                         Edge("price", "orders", "untestable", 0, "e", "")])
    assert g.neighbours("satisfaction") == ["late_days"]
    m = g.matrix()
    assert m.loc["late_days", "satisfaction"] == "association (-)" and m.loc["price", "orders"] == "not testable"


def test_impact_level_rules():
    assert _level(0.6, 0.5, 0.7, 0.5, 0.1) == "High"
    assert _level(0.2, 0.1, 0.3, 0.5, 0.1) == "Medium"
    assert _level(0.05, 0.01, 0.09, 0.5, 0.1) == "Low"
    assert _level(-0.6, -0.7, -0.5, 0.5, 0.1) == "High"
    assert _level(0.05, -0.01, 0.09, 0.5, 0.1) == NO_EFFECT


# ----------------------------------------------------------------- real data
@pytest.fixture(scope="module")
def real():
    rd = lambda f, **kw: pd.read_csv(DATA_DIR / f, **kw)
    orders, items = rd("olist_orders_dataset.csv"), rd("olist_order_items_dataset.csv")
    reviews, customers = rd("olist_order_reviews_dataset.csv"), rd("olist_customers_dataset.csv")
    frame = dr.build_order_frame(orders, items, reviews, customers)
    results = dr.compute_effects(frame, items, n_boot=200)
    con = sqlite3.connect(":memory:")
    for name, df in (("orders", orders), ("items", items), ("reviews", reviews), ("customers", customers)):
        df.to_sql(name, con, index=False)
    con.execute("""CREATE TABLE ranked AS
                   SELECT o.order_id, c.customer_unique_id u, o.order_purchase_timestamp t, o.order_status st,
                          o.order_delivered_customer_date d, o.order_estimated_delivery_date e,
                          ROW_NUMBER() OVER (PARTITION BY c.customer_unique_id
                                             ORDER BY o.order_purchase_timestamp, o.order_id) rn
                   FROM orders o JOIN customers c USING(customer_id)""")
    con.execute("CREATE INDEX ix_ranked ON ranked(u, rn)")
    con.execute("CREATE TABLE item_agg AS SELECT order_id, SUM(price) p, SUM(freight_value) fr, COUNT(*) n "
                "FROM items GROUP BY order_id")
    con.execute("CREATE TABLE review_agg AS SELECT order_id, AVG(review_score) s FROM reviews GROUP BY order_id")
    con.execute("CREATE TABLE order_seller AS SELECT DISTINCT order_id, seller_id FROM items")
    for ddl in ("CREATE INDEX ix_ia ON item_agg(order_id)", "CREATE INDEX ix_ra ON review_agg(order_id)",
                "CREATE INDEX ix_os ON order_seller(order_id)", "CREATE INDEX ix_o ON orders(order_id)"):
        con.execute(ddl)
    return {"frame": frame, "items": items, "results": results, "con": con}


WIN = "substr(o.order_purchase_timestamp,1,7) BETWEEN '2017-01' AND '2018-08'"
SEC = lambda col: f"CAST(strftime('%s', {col}) AS INTEGER)"


@pytest.mark.needs_data
def test_real_buckets_and_regression_match_independent_sql(real):
    q = f"""SELECT {SEC('o.order_delivered_customer_date')} - {SEC('o.order_estimated_delivery_date')} AS dsec,
                   {SEC('o.order_delivered_customer_date')} - {SEC('o.order_purchase_timestamp')} AS tsec,
                   it.p, it.fr, it.n, rv.s
            FROM orders o JOIN item_agg it USING(order_id) JOIN review_agg rv USING(order_id)
            WHERE o.order_status='delivered' AND o.order_delivered_customer_date IS NOT NULL
              AND o.order_estimated_delivery_date IS NOT NULL AND it.p > 0 AND {WIN}"""
    s = pd.read_sql(q, real["con"])
    sat = real["results"]["satisfaction"]
    assert sat["n"] == len(s)
    cuts = [("On time", s.dsec <= 0), ("1-3 days late", (s.dsec > 0) & (s.dsec <= 3 * 86400)),
            ("3-7 days late", (s.dsec > 3 * 86400) & (s.dsec <= 7 * 86400)), ("More than 7 days late", s.dsec > 7 * 86400)]
    for b, (label, mask) in zip(sat["buckets"], cuts):
        assert b["bucket"] == label and b["n"] == int(mask.sum())
        assert b["mean_score"] == pytest.approx(s.loc[mask, "s"].mean(), abs=1e-9)
    X = np.column_stack([np.ones(len(s)), np.clip(s.dsec / 86400, 0, None), s.tsec / 86400,
                         (s.fr / s.p).clip(upper=2.0), np.log1p(s.p), s.n])
    beta = np.linalg.lstsq(X, s.s.to_numpy(float), rcond=None)[0]
    for o, b in zip(sat["ols"], beta[1:]):
        assert o["coef"] == pytest.approx(b, abs=1e-8), o["name"]


@pytest.mark.needs_data
def test_real_repeat_gaps_match_independent_sql(real):
    q = f"""SELECT f.order_id, {SEC('f.d')} - {SEC('f.e')} AS dsec, rv.s AS s,
                   (n.t IS NOT NULL AND {SEC('n.t')} - {SEC('f.t')} <= 180*86400) AS rep
            FROM ranked f LEFT JOIN ranked n ON n.u = f.u AND n.rn = 2
                 LEFT JOIN review_agg rv ON rv.order_id = f.order_id
            WHERE f.rn = 1 AND f.st='delivered' AND f.d IS NOT NULL AND f.e IS NOT NULL
              AND f.t >= '2017-01-01' AND f.t <= '2018-03-04 23:59:59'"""
    s = pd.read_sql(q, real["con"])
    r = real["results"]["repeat"]
    assert r["cohort_size"] == len(s) and r["overall_repeat_rate"] == pytest.approx(s.rep.mean(), abs=1e-12)
    late = s.dsec > 0
    v = r["late_vs_on_time"]
    assert (v["n_a"], v["n_b"]) == (int(late.sum()), int((~late).sum()))
    assert v["rate_a"] == pytest.approx(s.loc[late, "rep"].mean()) and v["rate_b"] == pytest.approx(s.loc[~late, "rep"].mean())
    lo, hi = s[s.s <= 2], s[s.s >= 4]
    v = r["low_vs_high_score"]
    assert (v["n_a"], v["n_b"]) == (len(lo), len(hi)) and v["diff"] == pytest.approx(lo.rep.mean() - hi.rep.mean())


@pytest.mark.needs_data
def test_real_seller_link_matches_scipy(real):
    from scipy.stats import spearmanr
    q = f"""SELECT pr.seller_id, ({SEC('o.order_delivered_customer_date')} - {SEC('o.order_estimated_delivery_date')} > 0) AS late, rv.s
            FROM order_seller pr JOIN orders o USING(order_id) JOIN review_agg rv USING(order_id)
            WHERE o.order_status='delivered' AND o.order_delivered_customer_date IS NOT NULL
              AND o.order_estimated_delivery_date IS NOT NULL AND {WIN}"""
    m = pd.read_sql(q, real["con"])
    g = m.groupby("seller_id").agg(n=("late", "size"), late=("late", "mean"), s=("s", "mean"))
    g = g[g.n >= 30]
    sel = real["results"]["seller"]
    assert sel["n_sellers"] == len(g)
    assert sel["spearman"] == pytest.approx(spearmanr(g.late, g.s)[0], abs=1e-9)
    assert sel["distinguishable"] and sel["ci"][1] < 0


@pytest.mark.needs_data
def test_real_decomposition_matches_independent_sql(real):
    q = f"""SELECT substr(r.t,1,7) m, COUNT(*) orders, SUM(r.rn = 1) new,
                   SUM(CASE WHEN r.st NOT IN ('canceled','unavailable') AND it.p IS NOT NULL THEN 1 ELSE 0 END) kept,
                   SUM(CASE WHEN r.st NOT IN ('canceled','unavailable') THEN COALESCE(it.p,0) ELSE 0 END) net
            FROM ranked r LEFT JOIN item_agg it USING(order_id)
            WHERE substr(r.t,1,7) BETWEEN '2017-01' AND '2018-08' GROUP BY m ORDER BY m"""
    g = pd.read_sql(q, real["con"])
    L = lambda s: np.log(s).diff().dropna().reset_index(drop=True)
    d_tot, d_ord = L(g.net), L(g.orders)
    d_comp, d_aov = L(g.kept / g.orders), L(g.net / g.kept)
    share = lambda part, tot: np.cov(part, tot, ddof=1)[0, 1] / np.var(tot, ddof=1)
    f = real["results"]["decomposition"]["factors"]
    assert f["orders"]["share"] == pytest.approx(share(d_ord, d_tot), abs=1e-9)
    assert f["completion"]["share"] == pytest.approx(share(d_comp, d_tot), abs=1e-9)
    assert f["aov"]["share"] == pytest.approx(share(d_aov, d_tot), abs=1e-9)
    assert sum(v["share"] for v in f.values()) == pytest.approx(1.0, abs=1e-9)
    new, rep = g.new.diff().dropna(), (g.orders - g.new).diff().dropna()
    sp = real["results"]["decomposition"]["orders_split"]
    assert sp["new"]["share"] == pytest.approx(share(new, g.orders.diff().dropna()), abs=1e-9)
    assert real["results"]["decomposition"]["facts"]["orders"] == int(g.orders.sum())


@pytest.mark.needs_data
def test_real_ranking_obeys_rules_and_labels(real):
    graph = DependencyGraph(build_edges(real["results"]))
    rk = rank_top_kpis(real["results"], graph)
    assert len(rk["overall"]) == 5 and len(rk["satisfaction"]) == 5
    assert [r.rank for r in rk["overall"]] == [1, 2, 3, 4, 5]
    shares = [abs(r.measure["estimate"]) for r in rk["overall"][:3]]
    assert shares == sorted(shares, reverse=True)                              # group 1 ordered by contribution
    assert {r.key for r in rk["overall"][:3]} == {"orders", "aov", "completion"}
    assert {r.key for r in rk["overall"][3:]} == {"on_time_rate", "satisfaction"}   # statistical links rank below exact ones
    std = [abs(r.measure["estimate"]) for r in rk["satisfaction"]]
    assert std == sorted(std, reverse=True)
    for r in rk["overall"] + rk["satisfaction"]:
        lo, hi = r.measure["ci"]
        assert (r.impact_level == NO_EFFECT) == (lo <= 0 <= hi), r.name       # label follows the interval
        if r.impact_level == NO_EFFECT:
            assert r.direction == "No measurable direction"
        assert r.evidence in ("Empirically validated", "Model-based estimate")
        assert r.explanation and r.recommended_action and r.affected_components
    assert set(rk["deferred"]) == {"predictive_importance", "sensitivity_to_decisions"}


@pytest.mark.needs_data
def test_real_dependency_graph_classifies_every_edge(real):
    edges = build_edges(real["results"])
    by = {(e.cause, e.effect): e for e in edges}
    assert by[("orders", "net_gmv")].kind == "identity"
    assert by[("late_days", "satisfaction")].kind == "association" and by[("late_days", "satisfaction")].sign == -1
    assert by[("satisfaction", "repeat_purchase")].kind == "association_ns" and by[("satisfaction", "repeat_purchase")].sign == 0
    assert by[("price", "orders")].kind == "untestable" and by[("price", "orders")].evidence == "Insufficient evidence"
    assert all(e.evidence and e.summary for e in edges) and {e.cause for e in edges} | {e.effect for e in edges} <= set(NODES)
    g = DependencyGraph(edges)
    unsupported = [p for p in g.indirect_paths() if "repeat_purchase" in p["chain"] and p["chain"][0] in ("late_days", "satisfaction")]
    assert unsupported and not any(p["supported"] for p in unsupported)       # the delivery -> repeat -> sales chain is not supported
    assert g.component_matrix().to_numpy().sum() > 0


@pytest.mark.needs_data
def test_real_output_is_json_reproducible_and_inputs_untouched(real):
    a = analyse(real["frame"], real["items"], n_boot=100)
    json.dumps(a)
    b = analyse(real["frame"], real["items"], n_boot=100)
    assert a["rankings"] == b["rankings"] and a["effects"] == b["effects"]          # fixed seed -> identical
    c = analyse(real["frame"], real["items"], n_boot=150)
    for x, y in zip(a["effects"], c["effects"]):
        assert x["estimate"] == pytest.approx(y["estimate"], abs=1e-12)            # point estimates do not depend on resampling

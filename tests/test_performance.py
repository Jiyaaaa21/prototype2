"""
Performance KPI tests. The synthetic business below is small enough to verify by hand:
every expected value is worked out in the comments. Real-data checks use independent SQL.
"""
import json

import pandas as pd
import pytest

from src.kpi.performance import PerformanceEngine
from tests.helpers import World

WINDOW = ("2017-01", "2017-12")


def scenario(extra=True):
    w = World()
    w.register_product("pa", "cat_a")        # translated to "Cat A"
    w.register_product("pb", "cat_b")        # no translation: keeps its original name
    w.register_product("pn", None)           # no category at all
    #        placed       customer  status        price freight product seller est           delivered     pay
    w.order("2017-03-05", cust="A", price=100, freight=10, product="pa", seller="S1", est="2017-03-20", delivered="2017-03-15",
            pay=[("credit_card", 3, 110.0)])                                        # 10 days, 5 days early
    w.order("2017-04-05", cust="A", price=200, freight=20, product="pb", seller="S2", est="2017-04-20", delivered="2017-04-25",
            pay=[("boleto", 1, 220.0)])                                             # A's repeat order; 20 days, 5 days late
    w.order("2017-03-06", cust="B", status="canceled", price=50, freight=8, product="pa", seller="S1", est="2017-03-20",
            delivered=None, pay=[("voucher", 1, 55.0)])
    w.order("2017-04-07", cust="C", price=300, freight=30, product="pn", seller="S2", est="2017-04-20", delivered="2017-04-12",
            pay=[("credit_card", 5, 330.0)])                                        # 5 days, 8 days early
    w.order("2017-03-08", cust="D", status="shipped", price=150, freight=15, product="pa", seller="S1", est="2017-03-25",
            delivered=None, pay=[("credit_card", 1, 165.0)])
    if extra:                                                                        # outside the window: must change nothing
        w.order("2016-12-10", cust="E", price=1000, freight=100, product="pa", seller="S3", est="2016-12-20", delivered="2016-12-18",
                pay=[("credit_card", 1, 1100.0)])
        w.order("2018-01-10", cust="F", price=5000, freight=500, product="pb", seller="S3", est="2018-01-20", delivered="2018-01-15",
                pay=[("boleto", 1, 5500.0)])
    return w


def engine(w=None, **kw):
    w = w or scenario()
    translation = pd.DataFrame({"product_category_name": ["cat_a"], "product_category_name_english": ["Cat A"]})
    return PerformanceEngine(w.orders_df(), w.items_df(), w.reviews_df(), w.customers_df(), w.products_df(), translation,
                             w.payments_df(), window=kw.pop("window", WINDOW), min_seller_orders=kw.pop("min_seller_orders", 1), **kw)


@pytest.fixture(scope="module")
def out():
    return engine().compute()


# --------------------------------------------------------- sales and customers
def test_customer_level_figures(out):
    c = out["customers"]
    assert (c["count"], c["orders"]) == (4, 5)                                   # A, B, C, D; outside-window customers E and F excluded
    assert c["buying_customers"] == 3                                            # B's only order was canceled, so B is not a buying customer
    assert c["gmv"] == 800 and c["net_gmv"] == 750                               # canceled o3 (50) removed; the shipped order stays
    assert c["sales_per_customer"] == pytest.approx(750 / 3)                     # per buying customer
    assert c["orders_per_customer"] == pytest.approx(5 / 4)


def test_repeat_purchase_uses_a_cohort_with_a_full_follow_up(out):
    r = out["sales_customers"]["repeat_180"]
    # first orders that were delivered: A (repeated in 31 days) and C (did not). B (canceled) and D (shipped) are not in the cohort
    assert r["cohort_size"] == 2 and r["rate"] == pytest.approx(0.5) and r["follow_up_days"] == 180


def test_category_contribution_translation_fallback_and_uncategorised(out):
    c = out["sales_customers"]["category"]
    assert [(x["category"], x["gmv"], x["orders"]) for x in c["top"]] == [("Cat A", 300.0, 3), ("cat_b", 200.0, 1)]
    assert [x["share"] for x in c["top"]] == pytest.approx([300 / 800, 200 / 800])
    assert c["uncategorised_share"] == pytest.approx(300 / 800) and c["named_categories"] == 2
    assert c["top5_share"] == pytest.approx(500 / 800) and c["other_share"] == 0 and c["total_gmv"] == 800
    assert all(x["category"] != "Uncategorised" for x in c["top"])               # kept out of the named ranking


def test_seller_concentration(out):
    s = out["sales_customers"]["sellers"]
    assert s["count"] == 2 and s["top_fraction_sellers"] == 1                    # ceil(10% of 2 sellers) = 1
    assert s["top_fraction_share"] == pytest.approx(500 / 800) and s["largest_share"] == pytest.approx(500 / 800)
    assert [(x["seller_id"], x["gmv"], x["orders"]) for x in s["top"]] == [("S2", 500.0, 2), ("S1", 300.0, 3)]


def test_monthly_sales_and_first_time_versus_repeat(out):
    m = {r["month"]: r for r in out["sales_customers"]["monthly"]}
    assert sorted(m) == ["2016-12", "2017-03", "2017-04", "2018-01"]               # the charts cover every month, inside the window or not
    assert (m["2016-12"]["orders"], m["2016-12"]["gmv"], m["2016-12"]["net_gmv"], m["2016-12"]["aov"]) == (1, 1000.0, 1000.0, 1000.0)
    assert all(r["sparse"] for r in m.values())                                    # every month here has fewer than 100 orders
    assert (m["2018-01"]["orders"], m["2018-01"]["gmv"], m["2018-01"]["first_time_orders"], m["2018-01"]["repeat_orders"]) == (1, 5000.0, 1, 0)
    assert (m["2017-03"]["orders"], m["2017-03"]["gmv"], m["2017-03"]["net_gmv"]) == (3, 300.0, 250.0)
    assert m["2017-03"]["aov"] == pytest.approx(250 / 2)                          # o1 and o5 are kept; canceled o3 is not
    assert (m["2017-03"]["first_time_orders"], m["2017-03"]["repeat_orders"]) == (3, 0)
    assert (m["2017-04"]["first_time_orders"], m["2017-04"]["repeat_orders"]) == (1, 1)   # A's second order is a repeat
    assert m["2017-04"]["aov"] == pytest.approx(250.0)


# ------------------------------------------------------- orders and operations
def test_status_mix(out):
    s = out["orders_operations"]["status"]
    assert s["totals"] == {"delivered": 3, "canceled": 1, "unavailable": 0, "in_progress": 1, "other": 0}
    m = {r["month"]: r for r in s["monthly"]}
    assert (m["2017-03"]["delivered"], m["2017-03"]["canceled"], m["2017-03"]["in_progress"]) == (1, 1, 1)
    assert m["2017-04"]["delivered"] == 2 and m["2017-04"]["canceled"] == 0


def test_delivery_time_and_lateness(out):
    d = out["orders_operations"]["delivery"]
    assert d["n"] == 3                                                            # delivery days 10, 20, 5
    assert d["mean_days"] == pytest.approx(35 / 3) and d["median_days"] == 10 and d["p90_days"] == pytest.approx(18.0)
    assert d["late_share"] == pytest.approx(1 / 3) and d["late_3d_share"] == pytest.approx(1 / 3)
    assert [(b["label"], b["orders"]) for b in d["buckets"]] == [("On time", 2), ("1-3 days late", 0), ("3-7 days late", 1), ("More than 7 days late", 0)]
    assert sum(b["share"] for b in d["buckets"]) == pytest.approx(1.0)
    m = {r["month"]: r for r in d["monthly"]}
    assert (m["2017-03"]["mean_days"], m["2017-03"]["late_share"]) == (10.0, 0.0)
    assert (m["2017-04"]["mean_days"], m["2017-04"]["median_days"]) == (12.5, 12.5)
    assert m["2017-04"]["p90_days"] == pytest.approx(18.5) and m["2017-04"]["late_3d_share"] == pytest.approx(0.5)


def test_freight_ratio_uses_kept_orders_only(out):
    # kept orders: freight 10+20+30+15 = 75 on item value 750. Counting the canceled order too would give 83/800.
    assert out["orders_operations"]["freight_ratio"] == pytest.approx(75 / 750)
    assert out["orders_operations"]["freight_ratio"] != pytest.approx(83 / 800)


def test_seller_late_rate_distribution(out):
    s = out["orders_operations"]["sellers"]
    assert s["eligible"] == 2 and s["late_days"] == 3.0
    assert s["median_late_rate"] == pytest.approx(0.25) and s["p90_late_rate"] == pytest.approx(0.45)   # S1: 0 of 1, S2: 1 of 2
    assert {b["label"]: b["sellers"] for b in s["bins"]} == {"Under 2%": 1, "2% to 5%": 0, "5% to 10%": 0, "10% to 20%": 0, "20% or more": 1}


def test_seller_minimum_orders_filters_small_sellers():
    s = engine(min_seller_orders=2).compute()["orders_operations"]["sellers"]
    assert s["eligible"] == 1 and s["median_late_rate"] == pytest.approx(0.5)     # only S2 has 2 delivered orders


def test_payment_mix(out):
    p = out["orders_operations"]["payments"]
    assert [(m["type"], m["value"], m["payments"]) for m in p["methods"]] == [("credit_card", 605.0, 3), ("boleto", 220.0, 1), ("voucher", 55.0, 1)]
    assert [m["share"] for m in p["methods"]] == pytest.approx([605 / 880, 220 / 880, 55 / 880])
    assert p["total_value"] == 880 and p["orders_with_payment"] == 5 and p["avg_card_installments"] == pytest.approx(3.0)


def test_top_seller_group_rounds_up():
    w = World()
    for i in range(11):                                   # 11 sellers: 10% of 11 is 1.1, so the top group is 2 sellers
        w.order("2017-03-05", cust=f"c{i}", price=100.0 + i, seller=f"S{i}", est="2017-03-20", delivered="2017-03-10")
    s = engine(w).compute()["sales_customers"]["sellers"]
    assert s["count"] == 11 and s["top_fraction_sellers"] == 2
    assert s["top_fraction_share"] == pytest.approx((110 + 109) / sum(100 + i for i in range(11)))


# ----------------------------------------------------------------------- edges
def test_outside_window_orders_change_every_figure_except_the_monthly_charts():
    def without_charts(o):
        o = json.loads(json.dumps(o))
        o["sales_customers"].pop("monthly"); o["orders_operations"]["status"].pop("monthly"); o["orders_operations"]["delivery"].pop("monthly")
        return o
    a, b = engine(scenario(extra=False)).compute(), engine(scenario(extra=True)).compute()
    assert without_charts(a) == without_charts(b)                                  # totals, rates and rankings stay on the window
    assert [r["month"] for r in a["sales_customers"]["monthly"]] == ["2017-03", "2017-04"]
    assert [r["month"] for r in b["sales_customers"]["monthly"]] == ["2016-12", "2017-03", "2017-04", "2018-01"]
    assert [r["month"] for r in b["orders_operations"]["status"]["monthly"]] == ["2016-12", "2017-03", "2017-04", "2018-01"]
    assert [r["month"] for r in b["orders_operations"]["delivery"]["monthly"]] == ["2016-12", "2017-03", "2017-04", "2018-01"]


def test_no_orders_in_the_window_is_an_error():
    with pytest.raises(ValueError, match="No orders were placed"):
        engine(window=("2015-01", "2015-12")).compute()


def test_empty_cohort_gives_no_repeat_rate_not_nan():
    r = engine(window=("2017-03", "2017-04")).compute()["sales_customers"]["repeat_180"]   # window ends too soon for any full follow-up
    assert r["cohort_size"] == 0 and r["rate"] is None


def test_output_is_strict_json_and_inputs_untouched():
    w = scenario()
    before = [d.copy(deep=True) for d in (w.orders_df(), w.items_df(), w.payments_df())]
    out = engine(w).compute()
    json.dumps(out, allow_nan=False)
    for a, b in zip((w.orders_df(), w.items_df(), w.payments_df()), before):
        pd.testing.assert_frame_equal(a, b)


# ---------------------------------------------------------------- real data
import sqlite3  # noqa: E402

import numpy as np  # noqa: E402

from config.settings import DATA_DIR  # noqa: E402

WIN = "substr(o.order_purchase_timestamp,1,7) BETWEEN '2017-01' AND '2018-08'"
SEC = lambda col: f"CAST(strftime('%s', {col}) AS INTEGER)"


@pytest.fixture(scope="module")
def real():
    from src.data_pipeline import load_datasets
    d = load_datasets()
    result = PerformanceEngine(d["orders"], d["items"], d["reviews"], d["customers"], d["products"], d["translation"], d["payments"]).compute()
    con = sqlite3.connect(":memory:")
    rd = lambda f, cols: pd.read_csv(DATA_DIR / f, usecols=cols)
    tables = {
        "orders": d["orders"][["order_id", "customer_id", "order_status", "order_purchase_timestamp", "order_delivered_customer_date",
                               "order_estimated_delivery_date"]],
        "items": d["items"][["order_id", "product_id", "seller_id", "price", "freight_value"]],
        "customers": d["customers"][["customer_id", "customer_unique_id"]],
        "products": d["products"][["product_id", "product_category_name"]],
        "translation": d["translation"], "payments": d["payments"],
    }
    for name, df in tables.items():
        df.to_sql(name, con, index=False)
    con.execute("""CREATE TABLE ranked AS
                   SELECT o.order_id, c.customer_unique_id u, o.order_purchase_timestamp t, o.order_status st,
                          o.order_delivered_customer_date d, o.order_estimated_delivery_date e,
                          ROW_NUMBER() OVER (PARTITION BY c.customer_unique_id ORDER BY o.order_purchase_timestamp, o.order_id) rn
                   FROM orders o JOIN customers c USING(customer_id)""")
    con.execute("""CREATE TABLE win AS SELECT o.order_id, o.order_status st, substr(o.order_purchase_timestamp,1,7) m, c.customer_unique_id u
                   FROM orders o JOIN customers c USING(customer_id) WHERE """ + WIN)
    con.execute("""CREATE TABLE every AS SELECT o.order_id, o.order_status st, substr(o.order_purchase_timestamp,1,7) m
                   FROM orders o JOIN customers c USING(customer_id)""")
    con.execute("""CREATE TABLE delivered_all AS
                   SELECT o.order_id, substr(o.order_purchase_timestamp,1,7) m,
                          ({s_d} - {s_p}) / 86400.0 AS days, ({s_d} - {s_e}) AS dsec
                   FROM orders o WHERE o.order_status='delivered' AND o.order_delivered_customer_date IS NOT NULL
                     AND o.order_estimated_delivery_date IS NOT NULL""".format(
        s_d=SEC("o.order_delivered_customer_date"), s_p=SEC("o.order_purchase_timestamp"), s_e=SEC("o.order_estimated_delivery_date")))
    con.execute("""CREATE TABLE item_agg AS SELECT order_id, SUM(price) p, SUM(freight_value) fr FROM items GROUP BY order_id""")
    con.execute("""CREATE TABLE delivered AS
                   SELECT o.order_id, substr(o.order_purchase_timestamp,1,7) m,
                          ({s_d} - {s_p}) / 86400.0 AS days, ({s_d} - {s_e}) AS dsec
                   FROM orders o WHERE o.order_status='delivered' AND o.order_delivered_customer_date IS NOT NULL
                     AND o.order_estimated_delivery_date IS NOT NULL AND {w}""".format(
        s_d=SEC("o.order_delivered_customer_date"), s_p=SEC("o.order_purchase_timestamp"), s_e=SEC("o.order_estimated_delivery_date"), w=WIN))
    for ddl in ("CREATE INDEX i1 ON ranked(u, rn)", "CREATE INDEX i2 ON win(order_id)", "CREATE INDEX i3 ON item_agg(order_id)",
                "CREATE INDEX i4 ON items(order_id)", "CREATE INDEX i5 ON products(product_id)",
                "CREATE INDEX i6 ON translation(product_category_name)", "CREATE INDEX i7 ON delivered(order_id)",
                "CREATE INDEX i8 ON payments(order_id)"):
        con.execute(ddl)
    return {"out": result, "con": con}


@pytest.mark.needs_data
def test_real_customers_and_net_sales(real):
    con, c = real["con"], real["out"]["customers"]
    q = lambda s: con.execute(s).fetchone()[0]
    n = q("SELECT COUNT(DISTINCT u) FROM win")
    gmv = q("SELECT SUM(i.price) FROM items i JOIN win USING(order_id)")
    net = q("SELECT SUM(i.price) FROM items i JOIN win USING(order_id) WHERE st NOT IN ('canceled','unavailable')")
    orders = q("SELECT COUNT(*) FROM win")
    assert (c["count"], c["orders"]) == (n, orders) and orders == 99092
    assert c["gmv"] == pytest.approx(gmv) and c["net_gmv"] == pytest.approx(net)
    buying = q("SELECT COUNT(DISTINCT w.u) FROM win w JOIN item_agg a USING(order_id) WHERE w.st NOT IN ('canceled','unavailable')")
    assert c["buying_customers"] == buying
    assert c["sales_per_customer"] == pytest.approx(net / buying) and c["orders_per_customer"] == pytest.approx(orders / n)


@pytest.mark.needs_data
def test_real_repeat_purchase_matches_independent_sql(real):
    sql = """SELECT (n.t IS NOT NULL AND CAST(strftime('%s', n.t) AS INTEGER) - CAST(strftime('%s', f.t) AS INTEGER) <= 180*86400) AS rep
             FROM ranked f LEFT JOIN ranked n ON n.u = f.u AND n.rn = 2
             WHERE f.rn = 1 AND f.st='delivered' AND f.d IS NOT NULL AND f.e IS NOT NULL
               AND f.t >= '2017-01-01' AND f.t <= '2018-03-04 23:59:59'"""
    rep = pd.read_sql(sql, real["con"])["rep"]
    r = real["out"]["sales_customers"]["repeat_180"]
    assert r["cohort_size"] == len(rep) and r["rate"] == pytest.approx(rep.mean(), abs=1e-12)


@pytest.mark.needs_data
def test_real_categories_match_independent_sql(real):
    df = pd.read_sql("""SELECT COALESCE(t.product_category_name_english, p.product_category_name, 'Uncategorised') AS cat,
                               SUM(i.price) gmv, COUNT(DISTINCT i.order_id) orders
                        FROM items i JOIN win USING(order_id) LEFT JOIN products p ON p.product_id = i.product_id
                             LEFT JOIN translation t ON t.product_category_name = p.product_category_name
                        GROUP BY cat""", real["con"]).sort_values("gmv", ascending=False)
    total = df.gmv.sum()
    named = df[df.cat != "Uncategorised"]
    got = real["out"]["sales_customers"]["category"]
    assert [x["category"] for x in got["top"]] == list(named.head(10).cat)
    assert [x["gmv"] for x in got["top"]] == pytest.approx(list(named.head(10).gmv))
    assert [x["orders"] for x in got["top"]] == list(named.head(10).orders)
    assert got["top5_share"] == pytest.approx(named.head(5).gmv.sum() / total) and got["named_categories"] == len(named)
    assert got["other_share"] == pytest.approx(named.gmv.iloc[10:].sum() / total)
    assert got["uncategorised_share"] == pytest.approx(df[df.cat == "Uncategorised"].gmv.sum() / total)
    assert sum(x["share"] for x in got["top"]) + got["other_share"] + got["uncategorised_share"] == pytest.approx(1.0)


@pytest.mark.needs_data
def test_real_sellers_match_independent_sql(real):
    df = pd.read_sql("""SELECT i.seller_id, SUM(i.price) gmv, COUNT(DISTINCT i.order_id) orders FROM items i JOIN win USING(order_id)
                        GROUP BY i.seller_id ORDER BY gmv DESC""", real["con"])
    total = df.gmv.sum()
    k = int(np.ceil(0.10 * len(df)))
    got = real["out"]["sales_customers"]["sellers"]
    assert got["count"] == len(df) and got["top_fraction_sellers"] == k
    assert got["top_fraction_share"] == pytest.approx(df.gmv.head(k).sum() / total) and got["largest_share"] == pytest.approx(df.gmv.iloc[0] / total)
    assert [x["seller_id"] for x in got["top"]] == list(df.seller_id.head(10)) and [x["orders"] for x in got["top"]] == list(df.orders.head(10))


@pytest.mark.needs_data
def test_real_monthly_sales_and_status_match_independent_sql(real):
    con = real["con"]
    df = pd.read_sql("""SELECT w.m, COUNT(*) orders, COALESCE(SUM(a.p),0) gmv,
                               SUM(CASE WHEN w.st NOT IN ('canceled','unavailable') THEN COALESCE(a.p,0) ELSE 0 END) net,
                               SUM(CASE WHEN w.st NOT IN ('canceled','unavailable') AND a.p IS NOT NULL THEN 1 ELSE 0 END) kept,
                               SUM(r.rn = 1) first_time,
                               SUM(w.st='delivered') delivered, SUM(w.st='canceled') canceled, SUM(w.st='unavailable') unavailable,
                               SUM(w.st IN ('shipped','invoiced','processing','created','approved')) in_progress
                        FROM every w LEFT JOIN item_agg a USING(order_id) JOIN ranked r ON r.order_id = w.order_id
                        GROUP BY w.m ORDER BY w.m""", con)
    out = real["out"]
    mo = out["sales_customers"]["monthly"]
    assert [m["month"] for m in mo] == list(df.m) and len(mo) == 25 and df.orders.sum() == 99441      # every record, Sep 2016 to Oct 2018
    assert [m["month"] for m in mo if m["sparse"]] == ["2016-09", "2016-12", "2018-09", "2018-10"]   # fewer than 100 orders; Oct 2016 (324) is not
    assert [m["orders"] for m in mo] == list(df.orders) and [m["gmv"] for m in mo] == pytest.approx(list(df.gmv))
    assert [m["net_gmv"] for m in mo] == pytest.approx(list(df.net))
    has = df.kept > 0                                                                 # Oct 2018 has no kept order, so no order value
    assert [m["aov"] for m in mo if m["aov"] is not None] == pytest.approx(list((df.net / df.kept)[has])) and sum(m["aov"] is None for m in mo) == int((~has).sum()) == 1
    assert [m["first_time_orders"] for m in mo] == list(df.first_time)
    assert [m["repeat_orders"] for m in mo] == list(df.orders - df.first_time)
    st = out["orders_operations"]["status"]
    assert [r["delivered"] for r in st["monthly"]] == list(df.delivered) and [r["canceled"] for r in st["monthly"]] == list(df.canceled)
    assert [r["in_progress"] for r in st["monthly"]] == list(df.in_progress)
    inside = df[(df.m >= "2017-01") & (df.m <= "2018-08")]                          # the totals stay on the reliable window
    assert st["totals"]["delivered"] == int(inside.delivered.sum()) and st["totals"]["unavailable"] == int(inside.unavailable.sum())
    assert sum(st["totals"].values()) == int(inside.orders.sum()) == 99092


@pytest.mark.needs_data
def test_real_delivery_and_freight_match_independent_sql(real):
    con = real["con"]
    d = pd.read_sql("SELECT m, days, dsec FROM delivered", con)
    got = real["out"]["orders_operations"]["delivery"]
    assert got["n"] == len(d)
    assert got["mean_days"] == pytest.approx(d.days.mean()) and got["median_days"] == pytest.approx(d.days.median())
    assert got["p90_days"] == pytest.approx(np.percentile(d.days, 90))
    assert got["late_share"] == pytest.approx((d.dsec > 0).mean()) and got["late_3d_share"] == pytest.approx((d.dsec > 3 * 86400).mean())
    cuts = [d.dsec <= 0, (d.dsec > 0) & (d.dsec <= 3 * 86400), (d.dsec > 3 * 86400) & (d.dsec <= 7 * 86400), d.dsec > 7 * 86400]
    assert [b["orders"] for b in got["buckets"]] == [int(c.sum()) for c in cuts]
    d = pd.read_sql("SELECT m, days, dsec FROM delivered_all", con)                 # the monthly chart covers every month
    g = d.groupby("m")
    assert [r["sparse"] for r in got["monthly"]] == list(g.size() < 100)             # thin months are flagged so a chart can say so
    assert [r["mean_days"] for r in got["monthly"]] == pytest.approx(list(g.days.mean()))
    assert [r["median_days"] for r in got["monthly"]] == pytest.approx(list(g.days.median()))
    assert [r["p90_days"] for r in got["monthly"]] == pytest.approx(list(g.days.quantile(0.9)))
    assert [r["late_3d_share"] for r in got["monthly"]] == pytest.approx(list((d.dsec > 3 * 86400).groupby(d.m).mean()))
    fr = con.execute("""SELECT SUM(a.fr) * 1.0 / SUM(a.p) FROM win w JOIN item_agg a USING(order_id) WHERE w.st NOT IN ('canceled','unavailable')""").fetchone()[0]
    assert real["out"]["orders_operations"]["freight_ratio"] == pytest.approx(fr)


@pytest.mark.needs_data
def test_real_seller_lateness_and_payments_match_independent_sql(real):
    con = real["con"]
    con.execute("CREATE TEMP TABLE IF NOT EXISTS os AS SELECT DISTINCT order_id, seller_id FROM items")
    s = pd.read_sql("""SELECT os.seller_id, COUNT(*) n, SUM(d.dsec > 3*86400) late FROM os JOIN delivered d USING(order_id)
                       GROUP BY os.seller_id""", con)
    s = s[s.n >= 30]
    rate = s.late / s.n
    got = real["out"]["orders_operations"]["sellers"]
    assert got["eligible"] == len(s) and got["median_late_rate"] == pytest.approx(rate.median()) and got["p90_late_rate"] == pytest.approx(rate.quantile(0.9))
    edges = [(0, .02), (.02, .05), (.05, .10), (.10, .20), (.20, 9)]
    assert [b["sellers"] for b in got["bins"]] == [int(((rate >= lo) & (rate < hi)).sum()) for lo, hi in edges]
    assert sum(b["sellers"] for b in got["bins"]) == got["eligible"]
    p = pd.read_sql("""SELECT p.payment_type t, SUM(p.payment_value) v, COUNT(*) n FROM payments p JOIN win USING(order_id)
                       GROUP BY p.payment_type ORDER BY v DESC""", con)
    pay = real["out"]["orders_operations"]["payments"]
    assert [m["type"] for m in pay["methods"]] == list(p.t) and [m["value"] for m in pay["methods"]] == pytest.approx(list(p.v))
    assert [m["share"] for m in pay["methods"]] == pytest.approx(list(p.v / p.v.sum())) and [m["payments"] for m in pay["methods"]] == list(p.n)
    card = con.execute("SELECT AVG(p.payment_installments) FROM payments p JOIN win USING(order_id) WHERE p.payment_type='credit_card'").fetchone()[0]
    assert pay["avg_card_installments"] == pytest.approx(card)
    assert pay["orders_with_payment"] == con.execute("SELECT COUNT(DISTINCT p.order_id) FROM payments p JOIN win USING(order_id)").fetchone()[0]


@pytest.mark.needs_data
def test_real_output_is_strict_json(real):
    json.dumps(real["out"], allow_nan=False)

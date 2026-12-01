"""
KPI engine tests.

Synthetic data: every expected value is worked out by hand in the comments.
Real data: expected values come from an independent SQLite calculation, not
from the engine's own code path.
"""
import json
import sqlite3

import pandas as pd
import pytest

from config.settings import DATA_DIR
from src.kpi import KPIEngine

WINDOW = ("2017-01", "2017-06")   # comparison: Apr-Jun (current) vs Jan-Mar (previous)

# id, status, purchased, delivered, estimated, item prices, review scores
ORDERS = [
    ("o1", "delivered", "2017-01-05", "2017-01-10", "2017-01-15", [100], [5]),
    ("o2", "canceled", "2017-01-06", None, "2017-01-20", [50], []),
    ("o3", "delivered", "2017-02-01", "2017-02-20", "2017-02-10", [200], [3]),        # late
    ("o4", "delivered", "2017-02-02", "2017-02-05", "2017-02-10", [60, 40], [4, 2]),  # score mean 3
    ("o5", "unavailable", "2017-03-03", None, "2017-03-20", [], []),                  # no items
    ("o6", "delivered", "2017-03-04", "2017-03-08", "2017-03-10", [300], [5]),
    ("o7", "delivered", "2017-04-01", "2017-04-04", "2017-04-10", [400], [4]),
    ("o8", "delivered", "2017-04-02", "2017-04-08", "2017-04-10", [100], []),         # no review
    ("o9", "delivered", "2017-05-03", "2017-05-06", "2017-05-10", [500], [5]),
    ("o10", "canceled", "2017-05-04", None, "2017-05-20", [100], []),
    ("o11", "delivered", "2017-06-01", "2017-06-05", "2017-06-10", [600], [5]),
    ("o12", "shipped", "2017-06-02", None, "2017-06-20", [200], []),                  # in progress
    ("o13", "delivered", "2016-12-10", "2016-12-15", "2016-12-20", [1000], [1]),      # before window
    ("o14", "delivered", "2017-07-02", "2017-07-04", "2017-07-10", [5000], [1]),      # after window
]


def frames():
    orders = pd.DataFrame([{"order_id": i, "order_status": s, "order_purchase_timestamp": p,
                            "order_delivered_customer_date": d, "order_estimated_delivery_date": e}
                           for i, s, p, d, e, _, _ in ORDERS])
    items = pd.DataFrame([{"order_id": i, "price": x} for i, *_, prices, _ in ORDERS for x in prices])
    reviews = pd.DataFrame([{"order_id": i, "review_score": x} for i, *_, scores in ORDERS for x in scores])
    return orders, items, reviews


def engine(**kw):
    o, i, r = frames()
    kw.setdefault("window", WINDOW)
    kw.setdefault("min_month_orders", 1)
    return KPIEngine(o, i, r, **kw)


# ------------------------------------------------------------ hand-computed
def test_window_values_match_hand_calculation():
    k = engine().compute()
    # 12 orders placed in Jan-Jun 2017 (o13, o14 are outside the window)
    assert k["orders"].value == 12
    # GMV: 100+50+200+100+0+300+400+100+500+100+600+200 = 2650
    assert k["gmv"].value == pytest.approx(2650)
    # Net: minus canceled o2 (50) and o10 (100) -> 2500
    assert k["gmv"].secondary["net_gmv"] == pytest.approx(2500)
    # AOV: 2500 / 9 orders (not canceled/unavailable, with items)
    assert k["aov"].value == pytest.approx(2500 / 9) and k["aov"].sample_size == 9
    # Cancellation: 2 canceled / 12 (the unavailable order is not counted)
    assert k["cancellation_rate"].value == pytest.approx(2 / 12)
    # On time: 8 delivered with dates, only o3 late -> 7/8
    assert k["on_time_rate"].value == pytest.approx(7 / 8) and k["on_time_rate"].sample_size == 8
    # Satisfaction: o1 5, o3 3, o4 mean(4,2)=3, o6 5, o7 4, o9 5, o11 5 -> 30/7
    assert k["satisfaction"].value == pytest.approx(30 / 7) and k["satisfaction"].sample_size == 7


def test_comparison_values_match_hand_calculation():
    k = engine().compute()
    assert k["orders"].comparison.current == 6 and k["orders"].comparison.previous == 6
    assert k["orders"].comparison.change == pytest.approx(0.0)
    # GMV Apr-Jun 1900 vs Jan-Mar 750 -> +153.33%
    assert k["gmv"].comparison.change == pytest.approx(1900 / 750 - 1)
    # AOV: 1800/5 = 360 vs 700/4 = 175
    assert (k["aov"].comparison.current, k["aov"].comparison.previous) == (pytest.approx(360), pytest.approx(175))
    assert k["aov"].comparison.change == pytest.approx(360 / 175 - 1)
    # Rates compare in absolute points: on-time 4/4 vs 3/4 = +0.25; cancellation 1/6 vs 1/6 = 0
    assert k["on_time_rate"].comparison.change_kind == "absolute"
    assert k["on_time_rate"].comparison.change == pytest.approx(0.25)
    assert k["cancellation_rate"].comparison.change == pytest.approx(0.0)
    # Satisfaction: (4+5+5)/3 = 4.6667 vs (5+3+3+5)/4 = 4.0
    assert k["satisfaction"].comparison.change == pytest.approx(14 / 3 - 4)
    assert k["gmv"].comparison.current_period == "2017-04 to 2017-06"
    assert k["gmv"].comparison.previous_period == "2017-01 to 2017-03"


def test_comparison_withheld_when_a_month_is_too_thin():
    k = engine(min_month_orders=3).compute()    # every month has only 2 orders
    c = k["gmv"].comparison
    assert c.valid is False and "fewer than 3" in c.reason and c.change is None
    assert k["gmv"].value == pytest.approx(2650)   # headline value is still reported


def test_comparison_withheld_when_window_too_short():
    c = engine(window=("2017-04", "2017-06")).compute()["orders"].comparison
    assert c.valid is False and "too short" in c.reason


def test_comparison_withheld_when_previous_value_is_zero():
    o, i, r = frames()
    i = i[~i["order_id"].isin(["o1", "o2", "o3", "o4", "o6"])]   # no value in Jan-Mar
    c = KPIEngine(o, i, r, window=WINDOW, min_month_orders=1).compute()["gmv"].comparison
    assert c.valid is False and "zero" in c.reason


# The real data cannot exercise these two edge cases (no unavailable orders with
# items inside the window; no delivery exactly on its estimate), so they are tested here.
def tiny_engine(rows, items, reviews=()):
    orders = pd.DataFrame(rows, columns=["order_id", "order_status", "order_purchase_timestamp",
                                         "order_delivered_customer_date", "order_estimated_delivery_date"])
    it = pd.DataFrame(items, columns=["order_id", "price"])
    rv = pd.DataFrame(list(reviews), columns=["order_id", "review_score"])
    return KPIEngine(orders, it, rv, window=WINDOW, min_month_orders=1).compute()


def test_unavailable_order_with_items_is_excluded_from_net_gmv_and_aov():
    k = tiny_engine(
        [("a", "delivered", "2017-02-01", "2017-02-05", "2017-02-10"),
         ("b", "unavailable", "2017-02-02", None, "2017-02-10")],
        [("a", 100.0), ("b", 50.0)])
    assert k["gmv"].value == pytest.approx(150)                # GMV counts every order placed
    assert k["gmv"].secondary["net_gmv"] == pytest.approx(100)
    assert k["aov"].value == pytest.approx(100) and k["aov"].sample_size == 1
    assert k["cancellation_rate"].value == 0.0                 # unavailable is not "canceled"


def test_delivery_exactly_on_the_estimate_is_on_time():
    k = tiny_engine(
        [("a", "delivered", "2017-02-01", "2017-02-10 00:00:00", "2017-02-10 00:00:00"),
         ("b", "delivered", "2017-02-01", "2017-02-10 00:00:01", "2017-02-10 00:00:00")],
        [("a", 1.0), ("b", 1.0)])
    assert k["on_time_rate"].value == pytest.approx(0.5)       # a on time, b one second late


# ---------------------------------------------------------------- outputs
def test_kpi_metadata_and_direction():
    k = engine().compute()
    assert set(k) == {"gmv", "orders", "aov", "cancellation_rate", "on_time_rate", "satisfaction"}
    assert k["cancellation_rate"].higher_is_better is False
    assert all(v.higher_is_better for key, v in k.items() if key != "cancellation_rate")
    assert all(v.evidence == "Empirically validated" and v.definition and v.limitation for v in k.values())
    assert "not accounting revenue" in k["gmv"].limitation


def test_monthly_series_flags_and_values():
    m = engine().monthly().set_index("month")
    assert bool(m.loc["2016-12", "in_window"]) is False and bool(m.loc["2017-07", "in_window"]) is False
    assert bool(m.loc["2017-01", "in_window"]) is True
    assert m.loc["2017-01", "orders"] == 2 and m.loc["2017-01", "gmv"] == pytest.approx(150)
    assert m.loc["2017-01", "net_gmv"] == pytest.approx(100)
    assert m.loc["2017-03", "aov"] == pytest.approx(300)       # o5 has no items, o6 = 300
    assert m.loc["2017-04", "on_time_rate"] == pytest.approx(1.0)
    # the monthly series reconciles with the window total
    assert m[m["in_window"]]["gmv"].sum() == pytest.approx(2650)


def test_output_is_json_serialisable_and_has_provenance():
    e = engine(provenance={"dataset": "test"})
    d = json.loads(json.dumps(e.to_dict()))
    assert d["formula_version"] and d["window"] == {"start": "2017-01", "end": "2017-06"}
    assert d["provenance"] == {"dataset": "test"} and d["kpis"]["gmv"]["comparison"]["valid"] is True


def test_inputs_are_not_modified():
    o, i, r = frames()
    before = [x.copy(deep=True) for x in (o, i, r)]
    KPIEngine(o, i, r, window=WINDOW, min_month_orders=1).compute()
    for a, b in zip((o, i, r), before):
        pd.testing.assert_frame_equal(a, b)


# ------------------------------------------------ real data, independent SQL
@pytest.fixture(scope="module")
def real():
    rd = lambda f, **kw: pd.read_csv(DATA_DIR / f, **kw)
    orders = rd("olist_orders_dataset.csv")
    items = rd("olist_order_items_dataset.csv", usecols=["order_id", "price"])
    reviews = rd("olist_order_reviews_dataset.csv", usecols=["order_id", "review_score"])
    con = sqlite3.connect(":memory:")
    for name, df in (("orders", orders), ("items", items), ("reviews", reviews)):
        df.to_sql(name, con, index=False)
    return KPIEngine(orders, items, reviews), con


def sql_kpis(con, lo, hi):
    month = f"substr(o.order_purchase_timestamp,1,7) BETWEEN '{lo}' AND '{hi}'"
    q = lambda s: con.execute(s).fetchone()[0]
    net = "o.order_status NOT IN ('canceled','unavailable')"
    net_gmv = q(f"SELECT SUM(i.price) FROM items i JOIN orders o USING(order_id) WHERE {month} AND {net}")
    net_orders = q(f"SELECT COUNT(DISTINCT i.order_id) FROM items i JOIN orders o USING(order_id) WHERE {month} AND {net}")
    return {
        "orders": q(f"SELECT COUNT(*) FROM orders o WHERE {month}"),
        "gmv": q(f"SELECT SUM(i.price) FROM items i JOIN orders o USING(order_id) WHERE {month}"),
        "net_gmv": net_gmv,
        "aov": net_gmv / net_orders,
        "cancellation_rate": q(f"SELECT AVG(o.order_status='canceled') FROM orders o WHERE {month}"),
        "on_time_rate": q("SELECT AVG(o.order_delivered_customer_date <= o.order_estimated_delivery_date) "
                          "FROM orders o WHERE o.order_status='delivered' "
                          "AND o.order_delivered_customer_date IS NOT NULL "
                          f"AND o.order_estimated_delivery_date IS NOT NULL AND {month}"),
        "satisfaction": q("SELECT AVG(s) FROM (SELECT AVG(r.review_score) s FROM orders o "
                          "JOIN reviews r USING(order_id) WHERE o.order_status='delivered' "
                          f"AND {month} GROUP BY o.order_id)"),
    }


@pytest.mark.needs_data
def test_real_window_matches_independent_sql(real):
    engine_, con = real
    k, s = engine_.compute(), sql_kpis(con, "2017-01", "2018-08")
    for key in ("orders", "gmv", "aov", "cancellation_rate", "on_time_rate", "satisfaction"):
        assert k[key].value == pytest.approx(s[key], rel=1e-9), key
    assert k["gmv"].secondary["net_gmv"] == pytest.approx(s["net_gmv"], rel=1e-9)
    # the figures quoted in the P4a proposal
    assert round(k["gmv"].value / 1e6, 2) == 13.54 and round(s["net_gmv"] / 1e6, 2) == 13.45
    assert k["orders"].value == 99092 and round(k["cancellation_rate"].value * 100, 2) == 0.59


@pytest.mark.needs_data
def test_real_comparison_periods_match_independent_sql(real):
    engine_, con = real
    k = engine_.compute()
    cur, prev = sql_kpis(con, "2018-06", "2018-08"), sql_kpis(con, "2018-03", "2018-05")
    for key in ("orders", "gmv", "aov", "cancellation_rate", "on_time_rate", "satisfaction"):
        c = k[key].comparison
        assert c.valid, (key, c.reason)
        assert c.current == pytest.approx(cur[key], rel=1e-9) and c.previous == pytest.approx(prev[key], rel=1e-9)
    assert k["orders"].comparison.current_period == "2018-06 to 2018-08"


@pytest.mark.needs_data
def test_real_monthly_reconciles_with_window_totals(real):
    engine_, _ = real
    m, k = engine_.monthly(), engine_.compute()
    w = m[m["in_window"]]
    assert w["gmv"].sum() == pytest.approx(k["gmv"].value) and w["orders"].sum() == k["orders"].value
    assert len(w) == 20 and not w["sparse"].any()


# ------------------------------------------------------- year-over-year
YOY_WINDOW = ("2017-01", "2018-06")   # current Apr-Jun 2018; previous Jan-Mar 2018; year earlier Apr-Jun 2017


def yoy_frames(skip_may_2017=False):
    rows, items, reviews, n = [], [], [], 0

    def add(month, count, price, late=0):
        nonlocal n
        for i in range(count):
            n += 1
            oid = f"y{n}"
            est = pd.Timestamp(f"{month}-20")
            delivered = est + pd.Timedelta(days=3 if i < late else -2)
            rows.append({"order_id": oid, "order_status": "delivered", "order_purchase_timestamp": f"{month}-05",
                         "order_delivered_customer_date": delivered, "order_estimated_delivery_date": est})
            items.append({"order_id": oid, "price": price})
            reviews.append({"order_id": oid, "review_score": 4})

    for m in ("2017-04", "2017-05", "2017-06"):
        if not (skip_may_2017 and m == "2017-05"):
            add(m, 2, 100.0)                     # year earlier: 6 orders, GMV 600, all on time
    for m in ("2018-01", "2018-02", "2018-03"):
        add(m, 3, 100.0)                         # previous 3 months: 9 orders, GMV 900
    for m, late in (("2018-04", 1), ("2018-05", 1), ("2018-06", 1)):
        add(m, 4, 150.0, late=late)              # current: 12 orders, GMV 1800, 3 of 12 late
    return pd.DataFrame(rows), pd.DataFrame(items), pd.DataFrame(reviews)


def test_year_over_year_matches_hand_calculation():
    o, i, r = yoy_frames()
    k = KPIEngine(o, i, r, window=YOY_WINDOW, min_month_orders=1).compute()
    y = k["orders"].year_over_year
    assert y.valid and y.current_period == "2018-04 to 2018-06" and y.previous_period == "2017-04 to 2017-06"
    assert (y.current, y.previous) == (12, 6) and y.change == pytest.approx(1.0)                  # +100%
    assert k["gmv"].year_over_year.change == pytest.approx(1800 / 600 - 1)                        # +200%
    assert k["orders"].comparison.change == pytest.approx(12 / 9 - 1)                             # previous period is independent
    assert k["gmv"].comparison.change == pytest.approx(1800 / 900 - 1)
    # on-time: current 9 of 12 = 0.75, year earlier 6 of 6 = 1.0 -> -25 points
    oy = k["on_time_rate"].year_over_year
    assert oy.change_kind == "absolute" and oy.change == pytest.approx(-0.25) and oy.current == pytest.approx(0.75)


def test_year_over_year_unavailable_independently_of_previous_period():
    o, i, r = yoy_frames(skip_may_2017=True)                     # May 2017 has no orders
    k = KPIEngine(o, i, r, window=YOY_WINDOW, min_month_orders=1).compute()
    y = k["orders"].year_over_year
    assert y.valid is False and "2017-05" in y.reason and y.change is None
    assert k["orders"].comparison.valid is True                  # the previous-3-months comparison still works


def test_year_over_year_needs_a_long_enough_window():
    y = engine().compute()["orders"].year_over_year               # the standard 6-month test window
    assert y.valid is False and "year earlier" in y.reason


@pytest.mark.needs_data
def test_real_year_over_year_matches_independent_sql(real):
    engine_, con = real
    k = engine_.compute()
    cur, yago = sql_kpis(con, "2018-06", "2018-08"), sql_kpis(con, "2017-06", "2017-08")
    for key in ("orders", "gmv", "aov", "cancellation_rate", "on_time_rate", "satisfaction"):
        y = k[key].year_over_year
        assert y.valid, (key, y.reason)
        assert y.current == pytest.approx(cur[key], rel=1e-9) and y.previous == pytest.approx(yago[key], rel=1e-9)
    assert k["gmv"].year_over_year.previous_period == "2017-06 to 2017-08"
    assert round(k["gmv"].year_over_year.change * 100, 1) == 73.8 and round(k["on_time_rate"].year_over_year.change * 100, 1) == -2.0

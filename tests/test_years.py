"""
Year-on-year view tests. Synthetic data, every expected value worked out by hand below.

Window 2017-01 to 2018-03. Months present in both years: Jan, Feb, Mar (Apr to Dec 2017 have no 2018 partner).
id, status, purchased, delivered, estimated, item prices, review scores

2017 Jan: a1 delivered 100 (score 4, on time)    a2 canceled 100
2017 Feb: b1 delivered 200 (score 5, on time)
2017 Mar: c1 delivered 300 (score 3, late)
2017 Apr: d1 delivered 1000                      (no 2018 partner, so never compared)
2018 Jan: e1 delivered 400 (score 5, on time)
2018 Feb: f1 delivered 200 (score 4, on time)    f2 delivered 100 (score 2, late)
2018 Mar: g1 delivered 600 (score 5, on time)
2018 Apr: h1 delivered 5000                      (after the window)
"""
import pandas as pd
import pytest

from src.api.overview import span_text, years_payload
from src.kpi import KPIEngine

WINDOW = ("2017-01", "2018-03")
ORDERS = [
    ("a1", "delivered", "2017-01-05", "2017-01-10", "2017-01-15", [100], [4]),
    ("a2", "canceled", "2017-01-06", None, "2017-01-20", [100], []),
    ("b1", "delivered", "2017-02-01", "2017-02-05", "2017-02-10", [200], [5]),
    ("c1", "delivered", "2017-03-01", "2017-03-20", "2017-03-10", [300], [3]),
    ("d1", "delivered", "2017-04-01", "2017-04-04", "2017-04-10", [1000], [5]),
    ("e1", "delivered", "2018-01-05", "2018-01-08", "2018-01-15", [400], [5]),
    ("f1", "delivered", "2018-02-01", "2018-02-04", "2018-02-10", [200], [4]),
    ("f2", "delivered", "2018-02-02", "2018-02-20", "2018-02-10", [100], [2]),
    ("g1", "delivered", "2018-03-01", "2018-03-04", "2018-03-10", [600], [5]),
    ("h1", "delivered", "2018-04-01", "2018-04-04", "2018-04-10", [5000], [1]),
]


def engine(extra=(), **kw):
    rows = [*ORDERS, *extra]
    orders = pd.DataFrame([{"order_id": i, "order_status": s, "order_purchase_timestamp": p,
                            "order_delivered_customer_date": d, "order_estimated_delivery_date": e}
                           for i, s, p, d, e, _, _ in rows])
    items = pd.DataFrame([{"order_id": i, "price": x} for i, *_, prices, _ in rows for x in prices])
    reviews = pd.DataFrame([{"order_id": i, "review_score": x} for i, *_, scores in rows for x in scores])
    kw.setdefault("window", WINDOW)
    kw.setdefault("min_month_orders", 1)
    return KPIEngine(orders, items, reviews, **kw)


def test_only_months_in_both_years_are_compared():
    v = engine().years_view()
    assert (v["early"], v["late"]) == (2017, 2018)
    assert v["months"] == [1, 2, 3]          # Apr 2017 has no 2018 partner inside the window


def test_matched_values_match_hand_calculation():
    early, late = engine().years_view()["matched"]
    # 2017 Jan to Mar: 4 orders; GMV 100+100+200+300 = 700; 1 canceled; net 600 over 3 orders; on time 2 of 3; scores 4,5,3
    assert early["orders"] == 4 and early["gmv"] == pytest.approx(700)
    assert early["cancellation_rate"] == pytest.approx(0.25) and early["aov"] == pytest.approx(200)
    assert early["on_time_rate"] == pytest.approx(2 / 3) and early["satisfaction"] == pytest.approx(4.0)
    # 2018 Jan to Mar: 4 orders; GMV 400+200+100+600 = 1300; none canceled; AOV 325; on time 3 of 4; scores 5,4,2,5
    assert late["orders"] == 4 and late["gmv"] == pytest.approx(1300)
    assert late["cancellation_rate"] == pytest.approx(0) and late["aov"] == pytest.approx(325)
    assert late["on_time_rate"] == pytest.approx(0.75) and late["satisfaction"] == pytest.approx(4.0)


def test_months_and_quarters():
    v = engine().years_view()
    jan, feb, mar = v["by_month"]
    assert jan[0] == 1 and jan[1]["gmv"] == pytest.approx(200) and jan[2]["gmv"] == pytest.approx(400)    # 100+100 against 400
    assert feb[1]["gmv"] == pytest.approx(200) and feb[2]["gmv"] == pytest.approx(300)                    # 200 against 200+100
    assert mar[1]["gmv"] == pytest.approx(300) and mar[2]["gmv"] == pytest.approx(600)
    assert [q[0] for q in v["by_quarter"]] == [1]                                                        # Q2 has no matched months
    assert v["by_quarter"][0][1]["gmv"] == pytest.approx(700) and v["by_quarter"][0][2]["gmv"] == pytest.approx(1300)


def test_a_quarter_needs_all_three_of_its_months():
    # with two orders needed in a month, only Jan (2 + 2 once e2 is added) and Feb (2 + 2 once b2 is added) qualify; Mar is too thin
    extra = [("e2", "delivered", "2018-01-06", "2018-01-09", "2018-01-15", [50], [5]),
             ("b2", "delivered", "2017-02-03", "2017-02-06", "2017-02-10", [70], [5])]
    v = engine(extra, min_month_orders=2).years_view()
    assert v["months"] == [1, 2] and v["by_quarter"] == []
    # Jan and Feb together: 2017 = 100+100+200+70 = 470; 2018 = 400+50+200+100 = 750
    assert v["matched"][0]["gmv"] == pytest.approx(470) and v["matched"][1]["gmv"] == pytest.approx(750)


def test_a_month_too_thin_in_either_year_is_left_out():
    assert engine(min_month_orders=2).years_view() is None       # Jan 2018, Feb 2017 and Mar in both years each have one order


def test_calendar_year_totals_cover_every_month_that_has_orders():
    by_year = engine().years_view()["by_year"]
    assert by_year[2017][0] == [1, 2, 3, 4] and by_year[2017][1]["gmv"] == pytest.approx(1700)           # 700 + 1000
    assert by_year[2018][0] == [1, 2, 3, 4] and by_year[2018][1]["gmv"] == pytest.approx(6300)           # 1300 + Apr 5000, after the window


def test_an_earlier_year_is_kept_in_the_totals_but_never_set_against_a_later_one():
    extra = [("z1", "delivered", "2016-10-03", "2016-10-09", "2016-10-12", [50], [5]),
             ("z2", "delivered", "2016-12-03", "2016-12-09", "2016-12-12", [70], [4])]
    v = engine(extra=extra).years_view()
    assert sorted(v["by_year"]) == [2016, 2017, 2018] and v["by_year"][2016][0] == [10, 12]              # Nov 2016 has no orders
    assert v["by_year"][2016][1]["gmv"] == pytest.approx(120) and v["by_year"][2016][1]["orders"] == 2
    assert (v["early"], v["late"], v["months"]) == (2017, 2018, [1, 2, 3])                               # the comparison is unchanged
    e = engine(extra=extra)
    assert [t["label"] for t in years_payload(e, e.compute())["totals"]] == ["2016 (Oct, Dec)", "2017 (Jan to Apr)", "2018 (Jan to Apr)"]


def test_no_view_when_the_window_does_not_reach_a_second_year():
    assert engine(window=("2017-01", "2017-06")).years_view() is None


def test_payload_changes_status_and_wording():
    e = engine()
    y = years_payload(e, e.compute())
    assert y["basis"] == "Jan to Mar" and y["evidence"] == "Empirically validated"
    g = y["kpis"]["gmv"]
    assert (g["period"], g["previous_period"]) == ("2018", "2017")
    assert g["change"] == pytest.approx(600 / 700) and g["change_text"] == "+85.7%" and g["status"] == "improving"
    assert y["kpis"]["orders"]["status"] == "stable" and y["kpis"]["satisfaction"]["status"] == "stable"
    assert y["kpis"]["cancellation_rate"]["change_text"] == "-25.0 points" and y["kpis"]["cancellation_rate"]["direction"] == "good"
    assert y["kpis"]["on_time_rate"]["change_text"] == "+8.3 points"
    assert [t["label"] for t in y["totals"]] == ["2017 (Jan to Apr)", "2018 (Jan to Apr)"]
    assert y["totals"][0]["values"]["gmv"]["value"] == pytest.approx(1700)
    assert [r["label"] for r in y["months"]] == ["Jan", "Feb", "Mar"] and [r["label"] for r in y["quarters"]] == ["Q1"]
    jan = y["months"][0]["cells"]["gmv"]
    assert (jan["period"], jan["previous_period"], jan["change_text"]) == ("Jan 2018", "Jan 2017", "+100.0%")
    assert y["quarters"][0]["cells"]["gmv"]["period"] == "Q1 2018"


def test_verdict_groups_by_how_each_measure_moved():
    e = engine()
    v = years_payload(e, e.compute())["verdict"]
    assert [x["tone"] for x in v] == ["good", "flat"]
    assert v[0]["text"] == "Better: Total sales (GMV) +85.7%, Average order value +62.5%, Cancellation rate -25.0 points, On-time delivery +8.3 points."
    assert v[1]["text"] == "About the same: Orders, Customer satisfaction."


def test_no_payload_without_a_second_year():
    e = engine(window=("2017-01", "2017-06"))
    assert years_payload(e, e.compute()) is None


@pytest.mark.parametrize("months,text", [([1, 2, 3, 4], "Jan to Apr"), ([1, 2, 4], "Jan, Feb, Apr"), ([5], "May"), ([11, 12], "Nov to Dec")])
def test_month_spans(months, text):
    assert span_text(months) == text


def swapped_engine():
    """The same orders with the two years exchanged, so the later year is now the weaker one."""
    swap = lambda d: d if d is None else {"2017": "2018", "2018": "2017"}[d[:4]] + d[4:]
    rows = [(i, s, swap(p), swap(d), swap(e), pr, sc) for i, s, p, d, e, pr, sc in ORDERS]
    orders = pd.DataFrame([{"order_id": i, "order_status": s, "order_purchase_timestamp": p,
                            "order_delivered_customer_date": d, "order_estimated_delivery_date": e} for i, s, p, d, e, _, _ in rows])
    items = pd.DataFrame([{"order_id": i, "price": x} for i, *_, prices, _ in rows for x in prices])
    reviews = pd.DataFrame([{"order_id": i, "review_score": x} for i, *_, scores in rows for x in scores])
    return KPIEngine(orders, items, reviews, window=WINDOW, min_month_orders=1)


def test_a_weaker_year_is_reported_as_weaker():
    e = swapped_engine()
    y = years_payload(e, e.compute())
    # now 2017 holds the 1300 and 2018 the 700: sales -600/1300; AOV 200 against 325; cancellations 0 -> 25%; on time 0.75 -> 2/3
    assert [v["tone"] for v in y["verdict"]] == ["bad", "flat"]
    assert y["verdict"][0]["text"] == "Weaker: Total sales (GMV) -46.2%, Average order value -38.5%, Cancellation rate +25.0 points, On-time delivery -8.3 points."
    assert y["verdict"][1]["text"] == "About the same: Orders, Customer satisfaction."
    assert y["kpis"]["cancellation_rate"]["direction"] == "bad"


def test_a_measure_with_no_data_in_a_year_is_left_out_of_the_summary():
    e = engine()
    e._base["score"] = float("nan")                      # nobody reviewed anything: satisfaction cannot be compared
    y = years_payload(e, e.compute())
    assert y["kpis"]["satisfaction"]["valid"] is False and y["kpis"]["satisfaction"]["status"] == "unavailable"
    assert all("Customer satisfaction" not in v["text"] for v in y["verdict"])
    assert y["verdict"][-1]["text"] == "About the same: Orders."

"""
Tests for src/assessment: health rules, insights, actions and the late-delivery summary.

Rules are tested at their boundaries with synthetic KPI results. Real-data tests
check the assembled assessment and the late-delivery figures against independent SQL.
"""
import json
import re
import sqlite3

import pandas as pd
import pytest

from config.settings import DATA_DIR
from src.assessment.lateness import lateness_summary
from src.assessment.narrative import ACTION_ORDER, assess, build_actions, build_insights
from src.assessment.rules import (AT_RISK_SALES_DROP, KPI_ORDER, THRESHOLDS, assess_health, kpi_status)
from src.kpi.engine import Comparison, KPIResult
from tests.helpers import World

CUR, PREV = "2018-06 to 2018-08", "2018-03 to 2018-05"

SPEC = {  # key: (name, unit, higher_is_better, value, previous value)
    "gmv": ("Total sales (GMV)", "BRL", True, 1_000_000.0, 1_000_000.0),
    "orders": ("Orders", "count", True, 10_000, 10_000),
    "aov": ("Average order value", "BRL", True, 100.0, 100.0),
    "cancellation_rate": ("Cancellation rate", "ratio", False, 0.01, 0.01),
    "on_time_rate": ("On-time delivery", "ratio", True, 0.9, 0.9),
    "satisfaction": ("Customer satisfaction", "score", True, 4.2, 4.2),
}


def comparison(key, change, previous_period=PREV):
    kind = THRESHOLDS[key][0]
    if change is None:
        return Comparison(valid=False, reason="Comparison unavailable in test", current_period=CUR,
                          previous_period=previous_period, change_kind=kind)
    name, unit, hib, value, prev = SPEC[key]
    return Comparison(valid=True, reason=None, current_period=CUR, previous_period=previous_period,
                      current=value, previous=prev, change=change, change_kind=kind)


def make_kpis(**changes):
    """changes: key=(change against previous period, change against last year); None = unavailable."""
    out = {}
    for key in KPI_ORDER:
        name, unit, hib, value, _ = SPEC[key]
        q, y = changes.get(key, (0.0, 0.0))
        out[key] = KPIResult(key=key, name=name, value=value, unit=unit, higher_is_better=hib, evidence="Empirically validated",
                             definition="", limitation="", sample_size=1, window={"start": "2017-01", "end": "2018-08"},
                             comparison=comparison(key, q), year_over_year=comparison(key, y, "2017-06 to 2017-08"))
    return out


def drivers_stub(distinguishable=False, aov_ci=(-0.1, 0.1)):
    gap = {"rate_a": 0.0313, "rate_b": 0.0314, "diff": -0.0001, "ci": [-0.0044, 0.0041], "n_a": 7000, "n_b": 42000,
           "distinguishable": distinguishable}
    return {
        "details": {
            "decomposition": {"factors": {"orders": {"share": 1.06}}, "orders_split": {"new": {"share": 0.98}},
                              "facts": {"repeat_order_share": 0.034, "repeat_gmv_share": 0.03, "canceled_unavailable_gmv_share": 0.007}},
            "satisfaction": {"buckets": [{"bucket": "On time", "mean_score": 4.3}, {"bucket": "3-7 days late", "mean_score": 2.3},
                                         {"bucket": "More than 7 days late", "mean_score": 1.7}]},
            "repeat": {"follow_up_days": 180, "low_vs_high_score": gap}},
        "effects": [{"id": "decomp_aov", "ci_low": aov_ci[0], "ci_high": aov_ci[1]}],
    }


def lateness_stub(cur_share=0.024, prev_share=0.0818):
    return {"late_days": 3.0,
            "current": {"period": CUR, "delivered": 18603, "late": 447, "share": cur_share},
            "previous": {"period": PREV, "delivered": 20550, "late": 1680, "share": prev_share},
            "sellers": {"window": ["2017-01", "2018-08"], "eligible": 625, "min_orders": 30, "top_n": 10,
                        "late_orders_in_window": 5162, "share_of_late_orders": 0.025, "top": []}}


# ----------------------------------------------------------- KPI status
@pytest.mark.parametrize("key,change,expected", [
    ("gmv", 0.05, "stable"), ("gmv", 0.0501, "improving"), ("gmv", -0.0501, "declining"), ("gmv", -0.05, "stable"),
    ("cancellation_rate", 0.0025, "stable"), ("cancellation_rate", 0.0026, "declining"), ("cancellation_rate", -0.0026, "improving"),
    ("on_time_rate", 0.01, "stable"), ("on_time_rate", -0.0101, "declining"), ("on_time_rate", 0.0101, "improving"),
    ("satisfaction", 0.10, "stable"), ("satisfaction", 0.1001, "improving"), ("satisfaction", -0.1001, "declining"),
])
def test_status_boundaries_and_polarity(key, change, expected):
    k = make_kpis()[key]
    assert kpi_status(k, comparison(key, change))["status"] == expected


def test_status_multiple_of_threshold_and_unavailable():
    k = make_kpis()["gmv"]
    assert kpi_status(k, comparison("gmv", -0.10))["multiple"] == pytest.approx(2.0)
    s = kpi_status(k, comparison("gmv", None))
    assert s["status"] == "unavailable" and s["multiple"] is None and s["reason"]


def test_status_refuses_a_comparison_of_the_wrong_kind():
    k = make_kpis()["on_time_rate"]
    bad = comparison("gmv", 0.1)                                 # relative comparison offered to an absolute KPI
    with pytest.raises(AssertionError):
        kpi_status(k, bad)


# ----------------------------------------------------------------- health
def test_all_stable_is_performing_well():
    h = assess_health(make_kpis())
    assert h["label"] == "Performing Well" and h["trend"] == "Stable"
    assert h["main_positive"] is None and h["main_concern"] is None


def test_any_declining_kpi_needs_attention_but_not_at_risk():
    h = assess_health(make_kpis(cancellation_rate=(0.0030, 0.0)))
    assert h["label"] == "Needs Attention" and "Cancellation rate" in h["triggers"][0]


def test_at_risk_boundary_for_sales_drop():
    assert assess_health(make_kpis(gmv=(AT_RISK_SALES_DROP, 0.5)))["label"] == "At Risk"           # exactly -20%
    h = assess_health(make_kpis(gmv=(-0.199, 0.5)))
    assert h["label"] == "Needs Attention" and h["trend"] == "Declining"


def test_below_last_year_is_at_risk_even_when_sales_grew_this_quarter():
    h = assess_health(make_kpis(gmv=(0.30, -0.001)))
    assert h["label"] == "At Risk" and "same months last year" in h["triggers"][0]
    assert assess_health(make_kpis(gmv=(0.30, 0.0)))["label"] != "At Risk"                          # level with last year is not below it


def test_year_over_year_watchlist_is_only_delivery_and_satisfaction():
    assert assess_health(make_kpis(on_time_rate=(0.0, -0.02)))["label"] == "Needs Attention"
    assert assess_health(make_kpis(satisfaction=(0.0, -0.2)))["label"] == "Needs Attention"
    assert assess_health(make_kpis(cancellation_rate=(0.0, 0.01)))["label"] == "Performing Well"   # worse than last year, not on the watchlist
    assert assess_health(make_kpis(orders=(0.0, -0.3)))["label"] == "Performing Well"


def test_not_assessed_when_no_sales_comparison_exists():
    h = assess_health(make_kpis(gmv=(None, None)))
    assert h["label"] == "Not assessed" and h["trend"] == "Not available" and h["context"] is None
    h2 = assess_health(make_kpis(gmv=(None, 0.4)))               # only last year available: still assessed
    assert h2["label"] == "Performing Well" and h2["trend"] == "Not available" and "last year" in h2["context"]


def test_main_positive_and_concern_use_the_largest_multiple_of_threshold():
    h = assess_health(make_kpis(gmv=(-0.10, 0.0), orders=(-0.06, 0.0), on_time_rate=(0.03, 0.0), satisfaction=(0.15, 0.0)))
    assert h["main_concern"]["kpi"] == "gmv" and h["main_concern"]["multiple_of_threshold"] == pytest.approx(2.0)
    assert h["main_positive"]["kpi"] == "on_time_rate" and h["main_positive"]["change_text"] == "+3.0 points"      # 3x beats 1.5x
    tie = assess_health(make_kpis(gmv=(-0.10, 0.0), orders=(-0.10, 0.0)))
    assert tie["main_concern"]["kpi"] == "gmv"                                                                  # ties go to the fixed KPI order


def test_concern_falls_back_to_last_year_when_nothing_declines_this_quarter():
    h = assess_health(make_kpis(on_time_rate=(0.0, -0.03)))
    assert h["main_concern"]["kpi"] == "on_time_rate" and "last year" in h["main_concern"]["against"]


# ---------------------------------------------------------------- insights
def kinds(**changes):
    k = make_kpis(**changes)
    return {i["kpi"]: i["kind"] for i in build_insights(k, assess_health(k), drivers_stub(), lateness_stub())
            if i["kind"] != "structural"}


def test_insight_classification_rules():
    got = kinds(gmv=(-0.1, 0.5), aov=(0.0, 0.0), on_time_rate=(0.06, -0.02), satisfaction=(0.2, 0.1),
                cancellation_rate=(0.0, 0.01), orders=(0.0, -0.2))
    assert got["gmv"] == "deteriorating"
    assert got["on_time_rate"] == "attention"                 # better than last quarter but below last year
    assert got["satisfaction"] == "improving"
    assert "aov" not in got                                   # stable against both: no insight
    # same triggers as the health label: only on-time, satisfaction and sales are watched against last year
    assert "orders" not in got and "cancellation_rate" not in got


def test_insights_agree_with_the_health_label():
    for changes, label in (({"orders": (0.0, -0.3)}, "Performing Well"), ({"cancellation_rate": (0.0, 0.01)}, "Performing Well"),
                           ({"on_time_rate": (0.0, -0.02)}, "Needs Attention"), ({"gmv": (0.0, -0.001)}, "At Risk")):
        k = make_kpis(**changes)
        h = assess_health(k)
        flagged = [i for i in build_insights(k, h, drivers_stub(), None) if i["kind"] != "structural"]
        assert h["label"] == label and bool(flagged) == (label != "Performing Well"), changes


def test_insights_are_ordered_by_group_then_size_and_structural_is_last():
    k = make_kpis(gmv=(-0.06, 0.0), cancellation_rate=(0.01, 0.0), on_time_rate=(0.05, -0.02), satisfaction=(0.3, 0.0))
    ins = build_insights(k, assess_health(k), drivers_stub(), lateness_stub())
    assert [i["kind"] for i in ins] == ["deteriorating", "deteriorating", "attention", "improving", "structural"]
    assert [i["kpi"] for i in ins[:2]] == ["cancellation_rate", "gmv"]       # 4x its threshold beats 1.2x
    assert ins[-1]["id"] == "first_time_dependence"


def test_sales_and_orders_are_merged_only_when_they_share_a_kind():
    k = make_kpis(gmv=(-0.1, 0.0), orders=(-0.1, 0.0))
    ins = build_insights(k, assess_health(k), drivers_stub(), lateness_stub())
    assert [i["title"] for i in ins if i["kpi"] == "gmv"] == ["Sales and orders"] and not any(i["kpi"] == "orders" and i["kind"] != "structural" for i in ins)
    k = make_kpis(gmv=(-0.1, 0.0), orders=(0.1, 0.0))
    titles = [i["title"] for i in build_insights(k, assess_health(k), drivers_stub(), lateness_stub())]
    assert "Sales and orders" not in titles and "Orders" in titles


def test_insight_text_carries_computed_numbers_and_follows_the_inputs():
    k = make_kpis(on_time_rate=(0.063, -0.02))
    text = lambda **kw: [i for i in build_insights(k, assess_health(k), drivers_stub(**kw), lateness_stub()) if i["kpi"] == "on_time_rate"][0]
    i = text()
    assert "+6.3 points" in i["happened"] and "-2.0 points" in i["happened"] and "2.4%" in i["happened"] and "8.2%" in i["happened"]
    assert "2.3 out of 5" in i["matters"] and "1.7" in i["matters"] and "4.3" in i["matters"]
    none = [x for x in build_insights(k, assess_health(k), drivers_stub(), None) if x["kpi"] == "on_time_rate"][0]
    assert "days late were" not in none["happened"]                              # no lateness numbers without lateness data
    k2 = make_kpis(satisfaction=(0.2, 0.0))
    sat = lambda d: [x for x in build_insights(k2, assess_health(k2), d, None) if x["kpi"] == "satisfaction"][0]["matters"]
    assert "did not predict repeat purchase" in sat(drivers_stub(False))
    assert "less often" in sat(drivers_stub(True))                               # branch follows the evidence


# ----------------------------------------------------------------- actions
def actions(changes=None, d=None, late="default"):
    k = make_kpis(**(changes or {}))
    lt = lateness_stub() if late == "default" else late
    return {a["id"]: a for a in build_actions(k, assess_health(k), d or drivers_stub(), lt)}


def test_action_triggers():
    base = actions()
    assert set(base) == {"late_deliveries", "satisfaction_as_sales_lever", "price_and_discounts"}     # orders not declining
    assert "order_volume" in actions({"orders": (-0.1, 0.5)})
    assert "satisfaction_as_sales_lever" not in actions(d=drivers_stub(distinguishable=True))
    assert "late_deliveries" not in actions(late=None) and "late_deliveries" not in actions(late=lateness_stub(cur_share=0.0))
    assert "price_and_discounts" in actions(late=None, d=drivers_stub(True))                         # always present


def test_action_statuses_and_wording_follow_the_evidence():
    a = actions({"orders": (-0.1, 0.5)})
    assert a["late_deliveries"]["status"] == "Recommended with conditions" and a["late_deliveries"]["conditions"]
    assert a["order_volume"]["status"] == "Inconclusive due to insufficient evidence"
    assert a["satisfaction_as_sales_lever"]["status"] == "Not recommended"
    assert a["price_and_discounts"]["status"] == "Requires further testing"
    assert "Hold the delivery improvement" in a["late_deliveries"]["title"]                            # lateness fell
    worse = actions(late=lateness_stub(cur_share=0.09, prev_share=0.05))["late_deliveries"]
    assert "Investigate why late deliveries are not falling" in worse["title"]
    assert "only 2.5%" in a["late_deliveries"]["reason"] and "spread widely" in a["late_deliveries"]["reason"]


def test_actions_are_ordered_by_status_with_consecutive_priorities():
    k = make_kpis(orders=(-0.1, 0.5))
    acts = build_actions(k, assess_health(k), drivers_stub(), lateness_stub())
    assert [a["status"] for a in acts] == sorted((a["status"] for a in acts), key=ACTION_ORDER.index)
    assert [a["priority"] for a in acts] == list(range(1, len(acts) + 1))
    assert acts[0]["id"] == "late_deliveries" and acts[-1]["id"] == "satisfaction_as_sales_lever"


def test_benefits_that_cannot_be_quantified_contain_no_numbers():
    a = actions({"orders": (-0.1, 0.5)})
    for key in ("order_volume", "price_and_discounts"):
        assert not re.search(r"\d", a[key]["benefit"]), a[key]["benefit"]       # never an invented figure
    assert a["satisfaction_as_sales_lever"]["benefit"] == "No sales benefit was measured."
    assert "No effect on sales was measured" in a["late_deliveries"]["benefit"]


# ------------------------------------------------------- late-delivery summary
def lateness_world():
    w, n = World(), 0
    def add(month, seller, delay_days):
        nonlocal n
        n += 1
        w.order(month, cust=f"u{n}", seller=seller, est=f"{month}-20", delivered=pd.Timestamp(f"{month}-20") + pd.Timedelta(days=delay_days), score=4)
    # previous period (Mar-May 2018): 10 orders, 5 more than 3 days late (all from seller A)
    for i in range(5): add("2018-04", "A", 5)
    for i in range(5): add("2018-04", "B", -1)
    # current period (Jun-Aug 2018): 11 orders: 2 more than 3 days late (seller A), 2 exactly or under 3 days late, 7 on time
    for i in range(2): add("2018-07", "A", 5)
    add("2018-07", "A", 2)
    add("2018-07", "B", 3)                           # exactly 3 days late: not "more than 3 days"
    for i in range(7): add("2018-07", "B", -1)
    return w


def test_lateness_summary_by_hand():
    w = lateness_world()
    s = lateness_summary(w.frame(), w.items_df(), CUR, PREV, window=("2017-01", "2018-08"), min_orders=5, top_n=1)
    assert (s["previous"]["delivered"], s["previous"]["late"], s["previous"]["share"]) == (10, 5, 0.5)
    assert (s["current"]["delivered"], s["current"]["late"], s["current"]["share"]) == (11, 2, pytest.approx(2 / 11))   # 2 and exactly 3 days late do not count
    sel = s["sellers"]
    assert sel["eligible"] == 2 and sel["top_n"] == 1 and sel["top"][0]["seller_id"] == "A"
    assert sel["top"][0]["orders"] == 8 and sel["top"][0]["late"] == 7 and sel["top"][0]["late_rate"] == pytest.approx(7 / 8)
    assert sel["late_orders_in_window"] == 7 and sel["share_of_late_orders"] == pytest.approx(1.0)


def test_lateness_ranking_breaks_ties_by_volume_then_id():
    w, n = World(), 0
    for seller, orders in (("S1", 6), ("S2", 8), ("S3", 8)):          # all have a 50% late rate; S2/S3 have more orders
        for i in range(orders):
            n += 1
            w.order("2018-07", cust=f"u{n}", seller=seller, est="2018-07-20",
                    delivered="2018-07-26" if i < orders // 2 else "2018-07-18", score=4)
    s = lateness_summary(w.frame(), w.items_df(), CUR, PREV, window=("2017-01", "2018-08"), min_orders=5, top_n=3)
    assert [r["seller_id"] for r in s["sellers"]["top"]] == ["S2", "S3", "S1"]


# ---------------------------------------------------------------- real data
@pytest.fixture(scope="module")
def real():
    from src.analysis.drivers import build_order_frame
    from src.analysis.ranking import analyse
    from src.kpi import KPIEngine
    rd = lambda f, **kw: pd.read_csv(DATA_DIR / f, **kw)
    orders, items = rd("olist_orders_dataset.csv"), rd("olist_order_items_dataset.csv")
    reviews, customers = rd("olist_order_reviews_dataset.csv"), rd("olist_customers_dataset.csv")
    kpis = KPIEngine(orders, items, reviews).compute()
    frame = build_order_frame(orders, items, reviews, customers)
    drivers = analyse(frame, items, n_boot=200)
    lt = lateness_summary(frame, items, kpis["gmv"].comparison.current_period, kpis["gmv"].comparison.previous_period)
    con = sqlite3.connect(":memory:")
    orders.to_sql("orders", con, index=False)
    items[["order_id", "seller_id"]].drop_duplicates().to_sql("order_seller", con, index=False)
    con.execute("CREATE INDEX ix_os ON order_seller(order_id)"); con.execute("CREATE INDEX ix_o ON orders(order_id)")
    return {"kpis": kpis, "drivers": drivers, "lateness": lt, "con": con, "assessment": assess(kpis, drivers, lt)}


SEC = lambda c: f"CAST(strftime('%s', {c}) AS INTEGER)"


@pytest.mark.needs_data
def test_real_lateness_matches_independent_sql(real):
    con = real["con"]
    base = (f"FROM orders o WHERE o.order_status='delivered' AND o.order_delivered_customer_date IS NOT NULL "
            f"AND o.order_estimated_delivery_date IS NOT NULL")
    late = f"{SEC('o.order_delivered_customer_date')} - {SEC('o.order_estimated_delivery_date')} > 3*86400"
    for key, (a, b) in (("current", ("2018-06", "2018-08")), ("previous", ("2018-03", "2018-05"))):
        n, k = con.execute(f"SELECT COUNT(*), SUM({late}) {base} AND substr(o.order_purchase_timestamp,1,7) BETWEEN '{a}' AND '{b}'").fetchone()
        got = real["lateness"][key]
        assert (got["delivered"], got["late"]) == (n, k) and got["share"] == pytest.approx(k / n)
    win = "substr(o.order_purchase_timestamp,1,7) BETWEEN '2017-01' AND '2018-08'"
    rows = con.execute(f"""SELECT s.seller_id, COUNT(*) n, SUM({late}) late
                           {base.replace('FROM orders o', 'FROM orders o JOIN order_seller s ON s.order_id = o.order_id')} AND {win}
                           GROUP BY s.seller_id""").fetchall()
    sel = pd.DataFrame(rows, columns=["seller_id", "n", "late"]).assign(rate=lambda d: d.late / d.n)
    top = sel[sel.n >= 30].sort_values(["rate", "n", "seller_id"], ascending=[False, False, True]).head(10)
    got = real["lateness"]["sellers"]
    assert got["eligible"] == int((sel.n >= 30).sum()) and [r["seller_id"] for r in got["top"]] == list(top.seller_id)
    top_orders = con.execute(f"""SELECT COUNT(DISTINCT o.order_id) {base.replace('FROM orders o', 'FROM orders o JOIN order_seller s ON s.order_id = o.order_id')}
                                 AND {win} AND {late} AND s.seller_id IN ({','.join('?' * len(top))})""", list(top.seller_id)).fetchone()[0]
    all_orders = con.execute(f"""SELECT COUNT(DISTINCT o.order_id) {base} AND {win} AND {late}""").fetchone()[0]
    assert got["late_orders_in_window"] == all_orders and got["share_of_late_orders"] == pytest.approx(top_orders / all_orders)
    assert got["share_of_late_orders"] < 0.05                  # late orders are widespread, not concentrated in a few sellers


@pytest.mark.needs_data
def test_real_assessment_matches_the_engine_and_the_agreed_rules(real):
    a, k = real["assessment"], real["kpis"]
    h = a["health"]
    assert h["label"] == "Needs Attention" and h["trend"] == "Declining"
    assert h["main_concern"]["kpi"] == "gmv" and h["main_positive"]["kpi"] == "on_time_rate"
    assert h["main_concern"]["change"] == pytest.approx(k["gmv"].comparison.change)
    assert "+73.8%" in h["context"]
    assert [i["kind"] for i in a["insights"]] == ["deteriorating", "deteriorating", "attention", "improving", "structural"]
    assert a["insights"][0]["title"] == "Sales and orders" and "-12.1%" in a["insights"][0]["happened"] and "-9.8%" in a["insights"][0]["happened"]
    assert [x["status"] for x in a["actions"]] == ["Recommended with conditions", "Requires further testing",
                                                    "Inconclusive due to insufficient evidence", "Not recommended"]
    json.dumps(a)


@pytest.mark.needs_data
def test_real_assessment_is_deterministic_and_does_not_change_its_inputs(real):
    again = assess(real["kpis"], real["drivers"], real["lateness"])
    assert again == real["assessment"]



@pytest.mark.needs_data
def test_real_insights_carry_a_one_line_summary_from_their_own_numbers(real):
    by = {i["id"]: i for i in real["assessment"]["insights"]}
    assert by["sales_and_orders_deteriorating"]["summary"] == "Total sales (GMV) -12.1% against the previous 3 months · Orders -9.8%"
    assert by["cancellation_rate_deteriorating"]["summary"] == "Cancellation rate +0.4 points against the previous 3 months"
    assert by["first_time_dependence"]["summary"] == "Repeat customers place 3.4% of orders"
    for i in real["assessment"]["insights"]:
        assert i["summary"] and "\n" not in i["summary"] and len(i["summary"]) < 100 and i["summary"] != i["happened"]

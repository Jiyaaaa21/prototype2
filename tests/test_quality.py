"""Product and seller quality: split, complaint reasons, hotspots and the fix lever."""
import numpy as np
import pandas as pd
import pytest

from src.analysis import quality as qa

M = ["2018-01", "2018-02"]


def _frame():
    rows = []
    # 'bad' seller: 60 on-time orders, 30 low. 20 'ok' sellers: 60 on-time orders each, 3 low. 100 late orders, 50 low.
    def add(seller, n, low, late=False, comment=None):
        for i in range(n):
            rows.append({"order_id": f"{seller}{late}{i}", "month": M[i % 2], "late": late, "score": 1.0 if i < low else 5.0,
                         "low": i < low, "comment": comment if i < low else None, "seller_id": seller,
                         "seller_state": "SP", "category": "bed_bath_table" if seller == "bad" else "stationery"})
    add("bad", 60, 30, comment="Produto com defeito, veio quebrado")
    for k in range(20):
        add(f"ok{k:02d}", 60, 3, comment="Não recebi o produto")
    add("late", 100, 50, late=True)
    return pd.DataFrame(rows)


def test_split_counts_low_reviews_by_delivery():
    s = qa.split(_frame(), M)
    assert s["low_on_time"] == 90 and s["low_late"] == 50
    assert s["share_on_time"] == pytest.approx(90 / 140)
    assert s["issue_rate"] == pytest.approx(90 / 1260)


def test_reasons_use_accent_free_keywords_and_count_the_rest():
    r = qa.reasons(_frame(), M)
    got = {x["key"]: x["orders"] for x in r["reasons"]}
    assert got["defect"] == 30 and got["not_received"] == 60 and got["wrong_item"] == 0
    assert r["with_comment"] == 90 and r["other"] == 0 and r["no_comment"] == 0
    assert r["reasons"][0]["key"] == "not_received"                       # largest first


def test_hotspots_flag_only_the_clearly_worse_seller_and_category():
    h = qa.hotspots(_frame(), M)
    s = h["seller_id"]
    assert s["flagged"] == 1 and s["rows"][0]["id"] == "bad" and s["rows"][0]["name"] == "Seller bad (SP)"
    base = 90 / 1260
    assert s["rows"][0]["excess"] == pytest.approx(30 - 60 * base)
    assert s["low_share"] == pytest.approx(30 / 90)
    assert h["category"]["flagged"] == 0                                   # 60 orders: under the category minimum
    assert qa._label_category("bed_bath_table") == "Bed bath table"


def test_fix_removes_a_share_of_the_excess_and_lifts_stars():
    q = _frame()
    none, half = qa.fix_sellers(q, M, 0.0), qa.fix_sellers(q, M, 0.5)
    assert none.stars_shift == 0 and none.issue_rate_new == pytest.approx(none.issue_rate_base)
    excess = 30 - 60 * 90 / 1260
    assert half.removed == pytest.approx(0.5 * excess)
    assert half.issue_rate_new == pytest.approx((90 - 0.5 * excess) / 1260)
    assert half.stars_shift == pytest.approx(0.5 * excess * (5 - 1) / 1360)
    assert half.sellers == 1


def test_no_flagged_sellers_means_no_effect():
    q = _frame()
    q = q[q["seller_id"] != "bad"]
    f = qa.fix_sellers(q, M, 1.0)
    assert f.sellers == 0 and f.stars_shift == 0


@pytest.mark.needs_data
def test_real_data_most_low_reviews_come_from_on_time_orders():
    from src.data_pipeline import load_datasets
    from src.twin import feed
    q = qa.quality_frame(feed.known_at(load_datasets(), "2018-08"))
    months = [str(p) for p in pd.period_range("2018-03", "2018-08", freq="M")]
    s = qa.split(q, months)
    assert s["share_on_time"] > 0.5 and s["late_low_rate"] > 4 * s["issue_rate"]
    h = qa.hotspots(q, months)
    assert h["seller_id"]["flagged"] >= 5 and h["seller_id"]["low_share"] > 2 * h["seller_id"]["order_share"]
    f = qa.fix_sellers(q, months, 1.0)
    assert 0 < f.stars_shift < 0.1

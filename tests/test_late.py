"""
Late-delivery risk engine. Hand-built tables with known answers first; then planted-signal tables to check that the
tests on unseen months pass real signal, refuse noise and refuse a signal that stops holding; then (real data) a
cross-check against the late share the rest of the twin reports.
"""
import math

import numpy as np
import pandas as pd
import pytest

from src.predict import late as L

P = pd.Period


# ------------------------------------------------------------------------------------------------ build_table inputs
def ts(s): return pd.Timestamp(s)


def orders(rows):
    return pd.DataFrame(rows, columns=["order_id", "customer_id", "order_purchase_timestamp", "order_delivered_customer_date",
                                       "order_estimated_delivery_date", "order_status"])


def small():
    o = orders([
        ("a", "c1", "2017-03-01 00:00:00", "2017-03-14 00:00:00", "2017-03-11 00:00:00", "delivered"),        # 3.0 days after promise: not late
        ("b", "c2", "2017-03-02 00:00:00", "2017-03-14 00:01:00", "2017-03-11 00:00:00", "delivered"),  # a minute over 3 days: late
        ("c", "c1", "2017-03-03 00:00:00", None, "2017-03-12 00:00:00", "delivered"),                # no delivery date
        ("d", "c1", "2017-03-04 00:00:00", "2017-03-09 00:00:00", "2017-03-12 00:00:00", "canceled"),         # not delivered
        ("e", "c1", "2016-12-30 00:00:00", "2017-01-09 00:00:00", "2017-01-12 00:00:00", "delivered"),        # placed before the window
        ("f", "c1", "2017-03-05 00:00:00", "2017-03-10 00:00:00", "2017-03-20 00:00:00", "delivered"),        # seller unknown
        ("g", "c3", "2017-04-01 00:00:00", "2017-04-10 00:00:00", "2017-04-11 00:00:00", "delivered"),
    ])
    items = pd.DataFrame({"order_id": ["a", "a", "b", "g", "g", "e", "d", "c"], "order_item_id": [2, 1, 1, 1, 2, 1, 1, 1],
                          "seller_id": ["s2", "s1", "s2", "s1", "s2", "s1", "s1", "s1"],     # a lists item 2 first, g lists item 1 first
                          "product_id": ["p2", "p1", "p2", "p3", "p2", "p1", "p1", "p1"]})
    products = pd.DataFrame({"product_id": ["p1", "p2", "p3"], "product_category_name": ["cama", "raw_only", None]})
    sellers = pd.DataFrame({"seller_id": ["s1", "s2"], "seller_state": ["SP", "RJ"]})
    customers = pd.DataFrame({"customer_id": ["c1", "c2", "c3"], "customer_state": ["MG", "BA", "SP"]})
    translation = pd.DataFrame({"product_category_name": ["cama"], "product_category_name_english": ["bed"]})
    return o, items, products, sellers, customers, translation


def test_table_keeps_only_delivered_orders_in_the_window_and_applies_the_late_rule():
    t = L.build_table(*small(), window=("2017-01", "2018-08")).set_index("order_id")
    assert sorted(t.index) == ["a", "b", "g"]                       # c: no date, d: canceled, e: before window... f: seller unknown
    assert not t.loc["a", "late"] and t.loc["b", "late"]            # exactly 3 days is not late; 3 days and a minute is
    assert t.loc["a", "promised_days"] == 10.0                      # 11 Mar minus 1 Mar
    assert t.loc["g", "promised_days"] == 10.0


def test_table_uses_the_first_item_for_seller_and_category_and_translates_names():
    t = L.build_table(*small(), window=("2017-01", "2018-08")).set_index("order_id")
    assert (t.loc["a", "seller_state"], t.loc["a", "category"]) == ("SP", "bed")            # item 1 is p1 from s1, not item 2
    assert (t.loc["b", "seller_state"], t.loc["b", "category"]) == ("RJ", "raw_only")       # untranslated: its own name is kept
    assert (t.loc["g", "seller_state"], t.loc["g", "category"], t.loc["g", "customer_state"]) == ("SP", "uncategorised", "SP")
    assert t.loc["a", "month"] == P("2017-03") and t.loc["g", "month"] == P("2017-04")


def test_table_window_edges_are_inclusive():
    t = L.build_table(*small(), window=("2017-03", "2017-03"))
    assert sorted(t["order_id"]) == ["a", "b"]


def test_outcome_never_leaks_into_the_facts_used():
    o, *rest = small()
    base = L.build_table(o, *rest, window=("2017-01", "2018-08")).set_index("order_id")
    o2 = o.copy(); o2.loc[o2.order_id == "a", "order_delivered_customer_date"] = "2017-04-20 00:00:00"   # now very late
    alt = L.build_table(o2, *rest, window=("2017-01", "2018-08")).set_index("order_id")
    assert alt.loc["a", "late"] and not base.loc["a", "late"]
    facts = ["promised_days", "seller_state", "customer_state", "category", "month"]
    pd.testing.assert_frame_equal(base[facts], alt[facts])
    t = L.build_table(o, *rest, window=("2017-01", "2018-08"))
    m = L.LateModel(pd.concat([t] * 300, ignore_index=True).assign(late=lambda d: np.arange(len(d)) % 7 == 0))
    assert all(n == "days" or n == "same" or n[:2] in ("s:", "c:", "k:") for n in m.names)


# ------------------------------------------------------------------------------------------------------------ split
def months_table(n_months, per_month=10):
    ms = [str(P("2017-01") + i) for i in range(n_months)]
    return pd.DataFrame({"month": [P(m) for m in ms for _ in range(per_month)], "late": False})


def test_split_is_time_ordered_with_the_agreed_sizes():
    tr, cal, te = L.split(months_table(12))
    assert (tr["month"].max(), cal["month"].min(), cal["month"].max(), te["month"].min(), te["month"].max()) == (
        P("2017-07"), P("2017-08"), P("2017-09"), P("2017-10"), P("2017-12"))
    assert len(tr) + len(cal) + len(te) == 120 and tr["month"].nunique() == 7 and cal["month"].nunique() == 2 and te["month"].nunique() == 3


def test_split_needs_at_least_one_training_month():
    L.split(months_table(6))
    with pytest.raises(ValueError):
        L.split(months_table(5))


# ------------------------------------------------------------------------------------------------------------ baseline
def test_route_baseline_uses_route_rates_and_falls_back_for_rare_routes():
    rows = [("SP", "RJ", i < 5) for i in range(20)] + [("SP", "BA", i < 1) for i in range(10)] + [("MG", "BA", False)] * 20
    df = pd.DataFrame(rows, columns=["seller_state", "customer_state", "late"])
    b = L.RouteBaseline(df, min_route=20)
    assert b.overall == pytest.approx(6 / 50)
    q = pd.DataFrame({"seller_state": ["SP", "SP", "MG", "XX"], "customer_state": ["RJ", "BA", "BA", "YY"]})
    assert list(b.predict(q)) == pytest.approx([0.25, 6 / 50, 0.0, 6 / 50])       # SP>BA has only 10 orders: falls back


# ------------------------------------------------------------------------------------------------------------- stats
def test_wilson_interval_hand_values():
    lo, hi = L.wilson(5, 10)
    assert (lo, hi) == pytest.approx((0.2366, 0.7634), abs=1e-3)
    lo, hi = L.wilson(0, 10)
    assert lo == 0.0 and hi == pytest.approx(0.2775, abs=1e-3)
    lo, hi = L.wilson(50, 100)
    assert (lo, hi) == pytest.approx((0.4038, 0.5962), abs=1e-3)
    assert all(math.isnan(v) for v in L.wilson(0, 0))


def test_wilson_narrows_with_more_orders_at_the_same_rate():
    a, b = L.wilson(10, 100), L.wilson(100, 1000)
    assert (b[1] - b[0]) < (a[1] - a[0]) and a[0] < b[0] < 0.1 < b[1] < a[1]


def test_auc_hand_values_and_ties():
    assert L.auc([1, 0, 1, 0], [0.9, 0.1, 0.4, 0.5]) == 0.75           # late 0.9 beats both; late 0.4 beats 0.1 only
    assert L.auc([1, 0, 1, 0], [1, 1, 1, 1]) == 0.5
    assert L.auc([1, 1, 0, 0], [3, 4, 1, 2]) == 1.0 and L.auc([1, 1, 0, 0], [1, 2, 3, 4]) == 0.0
    assert math.isnan(L.auc([1, 1], [1, 2]))


def test_brier_hand_value():
    assert L.brier([1, 0, 0, 1], [0.5, 0.0, 0.5, 1.0]) == pytest.approx((0.25 + 0 + 0.25 + 0) / 4)


def test_shift_makes_the_average_chance_equal_the_target():
    z = np.zeros(10)
    assert L._shift_to_mean(z, 0.25) == pytest.approx(math.log(0.25 / 0.75), abs=1e-6)
    z = np.array([-2.0, 0.0, 1.0, 3.0])
    s = L._shift_to_mean(z, 0.4)
    assert (1 / (1 + np.exp(-(z + s)))).mean() == pytest.approx(0.4, abs=1e-6)


def test_band_edges_belong_to_the_higher_band():
    assert list(L.band_of(np.array([-1.0, 0.0, 0.5, 1.0, 5.0]), [0.0, 1.0])) == [0, 1, 1, 2, 2]


def test_auc_difference_interval_is_seeded_and_brackets_a_real_gain():
    rng = np.random.default_rng(0)
    y = rng.random(3000) < 0.2
    good = y + rng.normal(0, 1, 3000)
    bad = rng.normal(0, 1, 3000)
    lo, hi = L.auc_difference_interval(y, good, bad, n_boot=100)
    assert 0 < lo < hi and (lo, hi) == L.auc_difference_interval(y, good, bad, n_boot=100)
    lo0, hi0 = L.auc_difference_interval(y, bad, bad + 0.0, n_boot=100)
    assert lo0 == hi0 == 0.0


# --------------------------------------------------------------------------------------------------------- rankings
def test_ranking_orders_by_the_low_end_so_luck_cannot_top_the_list():
    rows = []
    def add(k, n, late, month="2018-08"):
        rows.extend({"k": k, "late": i < late, "month": P(month)} for i in range(n))
    add("A", 1000, 100)            # 10% of 1000: interval clearly above 8%
    add("B", 20, 3)                # 15% of 20: higher rate than A but a wide interval
    add("C", 5, 5)                 # 100% of 5: below the minimum, dropped
    add("D", 1000, 50)             # 5%
    t = pd.DataFrame(rows)
    r = L.rank_groups(t, t["k"], min_orders=20)
    assert [x["key"] for x in r] == ["A", "B", "D"]                   # by raw rate B (15%) would come first; C (5 orders) is dropped
    a = r[0]
    assert (a["orders"], a["late"], a["rate"]) == (1000, 100, 0.1) and a["low"] < 0.1 < a["high"]
    lows = [x["low"] for x in r]
    assert lows == sorted(lows, reverse=True)


def test_ranking_recent_rate_uses_only_the_latest_months_and_may_be_absent():
    rows = [{"k": "A", "late": True, "month": P("2018-01")}] * 30 + [{"k": "A", "late": False, "month": P("2018-08")}] * 30 \
        + [{"k": "A", "late": True, "month": P("2018-08")}] * 10
    rows += [{"k": "Z", "late": True, "month": P("2018-01")}] * 30
    t = pd.DataFrame(rows)
    r = {x["key"]: x for x in L.rank_groups(t, t["k"], min_orders=20)}
    assert r["A"]["recent_orders"] == 40 and r["A"]["recent_rate"] == pytest.approx(0.25)
    assert r["Z"]["recent_orders"] == 0 and r["Z"]["recent_rate"] is None


def test_ranking_respects_top_and_breaks_ties_by_orders_then_name():
    rows = []
    for k in "BA":
        rows += [{"k": k, "late": i < 10, "month": P("2018-08")} for i in range(100)]
    t = pd.DataFrame(rows)
    assert [x["key"] for x in L.rank_groups(t, t["k"], min_orders=20)] == ["A", "B"]
    assert len(L.rank_groups(t, t["k"], min_orders=20, top=1)) == 1


# ----------------------------------------------------------------------------------------- evaluate on planted data
def planted(signal_train=True, signal_test=True, n=2500, months=10, seed=3, base=0.04):
    """Late chance depends on a short promised time; the route and category carry no information."""
    rng = np.random.default_rng(seed)
    rows = []
    for mi in range(months):
        m = P("2017-01") + mi
        is_test = mi >= months - L.TEST_MONTHS
        for _ in range(n):
            days = rng.uniform(5, 30)
            sig = signal_test if is_test else signal_train
            short = days < 12
            p = base + (0.20 if (short if sig else not short) else 0.0) if (signal_train or signal_test) else base
            rows.append((str(m) + str(len(rows)), m, rng.random() < p, days, rng.choice(["SP", "RJ", "MG"]),
                         rng.choice(["BA", "SP", "PR"]), rng.choice(["bed", "toys", "food"])))
    return pd.DataFrame(rows, columns=["order_id", "month", "late", "promised_days", "seller_state", "customer_state", "category"])


def test_a_real_signal_is_validated_and_the_bands_run_in_order():
    r = L.evaluate(planted())
    assert r.status == "validated" and r.reason is None
    assert r.auc_model > 0.7 and r.auc_baseline == pytest.approx(0.5, abs=0.03) and r.auc_gain[0] > 0.1
    assert r.bands_ordered and r.bands[-1].rate > 3 * r.bands[0].rate and r.bands[-1].low > r.bands[0].high
    assert sum(b.orders for b in r.bands) == r.periods["test"][2]
    assert sum(b.late for b in r.bands) == round(r.periods["test"][3] * r.periods["test"][2])
    assert r.periods["train"][:2] == ("2017-01", "2017-05") and r.periods["calibrate"][:2] == ("2017-06", "2017-07")
    assert r.periods["test"][:2] == ("2017-08", "2017-10")


def test_with_a_stable_signal_the_calibrated_chances_beat_quoting_the_recent_rate():
    r = L.evaluate(planted())
    assert r.brier_model < r.brier_flat and r.probabilities_reliable
    assert abs(r.mean_predicted - r.test_rate) < 0.01


def test_noise_is_not_validated():
    t = planted(signal_train=False, signal_test=False)
    r = L.evaluate(t)
    assert r.status == "not_better_than_baseline" and "did not rank orders clearly better" in r.reason
    assert r.auc_gain[0] <= 0


def test_a_signal_that_stops_holding_on_the_test_months_is_not_validated():
    r = L.evaluate(planted(signal_train=True, signal_test=False))
    assert r.status == "not_better_than_baseline" and r.auc_model < 0.6


def test_too_few_months_or_too_few_late_orders_gives_no_model():
    r = L.evaluate(planted(months=5))
    assert r.status == "insufficient_evidence" and "too few months" in r.reason and r.model is None
    t = planted(); t["late"] = False
    r = L.evaluate(t)
    assert r.status == "insufficient_evidence" and "too few late orders" in r.reason
    r = L.evaluate(planted(n=20))
    assert r.status == "insufficient_evidence"


def test_bands_come_from_the_calibration_months_not_the_test_months():
    t = planted()
    r = L.evaluate(t)
    _, cal, _ = L.split(t)
    z = r.model.score(cal)
    assert r.cuts == pytest.approx(list(np.quantile(z, [0.25, 0.5, 0.75])))
    share = np.bincount(L.band_of(z, r.cuts), minlength=4) / len(z)
    assert share == pytest.approx([0.25] * 4, abs=0.01)


def test_calibration_shift_is_fitted_on_the_calibration_months():
    t = planted()
    r = L.evaluate(t)
    _, cal, _ = L.split(t)
    assert (1 / (1 + np.exp(-(r.model.score(cal) + r.shift)))).mean() == pytest.approx(cal["late"].mean(), abs=1e-6)


def test_evaluation_is_repeatable():
    a, b = L.evaluate(planted()), L.evaluate(planted())
    assert (a.auc_model, a.auc_gain, a.cuts) == (b.auc_model, b.auc_gain, b.cuts)


# --------------------------------------------------------------------------------------------------------- the model
def fitted():
    t = planted()
    return L.evaluate(t).model, t


def test_contributions_add_up_to_the_score_above_the_average_order():
    m, t = fitted()
    row = t.iloc[[17]]
    c = m.contributions(row)
    assert set(c) == set(L.GROUPS)
    avg = float(m.lr.intercept_[0] + m.lr.coef_[0] @ m.mean_x)
    assert sum(c.values()) == pytest.approx(float(m.score(row)[0]) - avg)


def test_short_promise_raises_risk_and_long_promise_lowers_it_in_the_planted_world():
    m, _ = fitted()
    mk = lambda d: pd.DataFrame({"promised_days": [d], "seller_state": ["SP"], "customer_state": ["BA"], "category": ["bed"]})
    assert m.score(mk(6))[0] > m.score(mk(20))[0]
    assert m.contributions(mk(6))["Promised delivery time"] > 0 > m.contributions(mk(25))["Promised delivery time"]


def test_unseen_values_contribute_nothing_instead_of_failing():
    m, _ = fitted()
    known = pd.DataFrame({"promised_days": [m.mean_days], "seller_state": ["SP"], "customer_state": ["BA"], "category": ["bed"]})
    odd = pd.DataFrame({"promised_days": [m.mean_days], "seller_state": ["ZZ"], "customer_state": ["QQ"], "category": ["new thing"]})
    assert np.isfinite(m.score(odd)[0])
    c = m.contributions(odd)
    assert c["Product category"] == pytest.approx(-sum(m.lr.coef_[0][i] * m.mean_x[i] for i, g in enumerate(m.group) if g == "Product category"))
    assert np.isfinite(m.score(known)[0])


def test_model_remembers_the_range_it_was_trained_on():
    m, t = fitted()
    tr, _, _ = L.split(t)
    assert m.min_days == tr["promised_days"].min() and m.max_days == tr["promised_days"].max()
    assert set(m.sellers) == {"SP", "RJ", "MG"} and set(m.all_categories) == {"bed", "toys", "food"}


# --------------------------------------------------------------------------------------------------------- real data
@pytest.fixture(scope="module")
def real():
    from src.data_pipeline import load_datasets
    from src.data_governance import schema as sc
    d = load_datasets()
    t = L.build_table(d["orders"], d["items"], d["products"], d["sellers"], d["customers"], d["translation"],
                      (sc.RELIABLE_WINDOW_START, sc.RELIABLE_WINDOW_END))
    return d, t


@pytest.mark.needs_data
def test_real_late_share_equals_the_one_the_rest_of_the_twin_reports(real):
    from src.analysis.drivers import build_order_frame
    from src.assessment.lateness import LATE_DAYS
    d, t = real
    assert L.LATE_DAYS == LATE_DAYS
    f = build_order_frame(d["orders"], d["items"], d["reviews"], d["customers"])
    f = f[f["delivered"] & f["delay_days"].notna() & (f["month"] >= P("2017-01")) & (f["month"] <= P("2018-08"))]
    assert len(t) == len(f) and t["late"].sum() == (f["delay_days"] > LATE_DAYS).sum()


@pytest.mark.needs_data
def test_real_evaluation_is_validated_on_ranking_and_says_what_it_can_and_cannot_do(real):
    _, t = real
    r = L.evaluate(t)
    assert r.status == "validated" and r.periods["test"][:2] == ("2018-06", "2018-08")
    assert r.auc_model > r.auc_baseline and r.auc_gain[0] > 0 and r.bands_ordered
    assert r.probabilities_reliable == (r.brier_model < r.brier_flat)


# ------------------------------------------------------------------------------------------------------ band ordering
def band(rate, n=1000, label="x"):
    late = round(rate * n)
    lo, hi = L.wilson(late, n)
    return L.Band(label, n, late, late / n, lo, hi)


def test_bands_in_order_accepts_a_clear_climb_and_a_dip_inside_the_noise():
    assert L.bands_in_order([band(0.01), band(0.02), band(0.04), band(0.08)])
    assert L.bands_in_order([band(0.04), band(0.038), band(0.07), band(0.24)])          # 4.0% then 3.8%: intervals overlap


def test_bands_in_order_rejects_a_real_reversal_a_flat_top_and_an_empty_band():
    assert not L.bands_in_order([band(0.01), band(0.08), band(0.02), band(0.09)])        # 8% then 2%: well outside the noise
    assert not L.bands_in_order([band(0.04), band(0.04), band(0.04), band(0.04)])        # top not clearly above bottom
    assert not L.bands_in_order([band(0.01), band(0.02), L.Band("x", 0, 0, float("nan"), float("nan"), float("nan")), band(0.08)])

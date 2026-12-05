"""Next-month orders outlook: every number is checked against a hand calculation on a tiny series."""
import math

import numpy as np
import pytest

from src.predict import outlook as ol
from src.predict.outlook import BacktestPoint, backtest, choose, forecast, interval, next_month, outlook, score

M = [f"2017-{i:02d}" for i in range(1, 13)] + [f"2018-{i:02d}" for i in range(1, 9)]


# ------------------------------------------------------------ the three methods
def test_methods_on_hand_numbers():
    assert forecast("last", [10, 20, 30]) == 30
    assert forecast("avg3", [10, 20, 30, 40]) == 30                    # mean of 20, 30, 40
    assert forecast("trend", [10, 20, 40]) == 55                       # 40 + (40 - 10) / 2
    assert forecast("avg3", [5, 7]) == 6                               # fewer than three months: the average of what there is


def test_trend_uses_the_whole_history_not_the_last_two_months():
    assert forecast("trend", [0, 100, 100, 100, 100]) == 125           # 100 + 100 / 4, not 100 + 0


# ------------------------------------------------------------ backtest
def test_backtest_forecasts_each_month_only_from_earlier_months():
    t = backtest(M[:5], [100, 110, 120, 130, 140], min_history=3)
    assert [x.month for x in t] == ["2017-04", "2017-05"] and [x.actual for x in t] == [130, 140]
    assert t[0].forecasts == {"last": 120, "avg3": 110, "trend": 130}  # from 100, 110, 120 only
    assert t[1].forecasts == {"last": 130, "avg3": 120, "trend": 140}  # from 100, 110, 120, 130 only


def test_backtest_is_not_fooled_by_the_future():
    a = backtest(M[:6], [100, 110, 120, 130, 140, 150], min_history=3)
    b = backtest(M[:6], [100, 110, 120, 130, 140, 9999], min_history=3)
    assert [x.forecasts for x in a[:2]] == [x.forecasts for x in b[:2]]          # a later month never changes an earlier forecast


def test_twenty_months_give_eleven_tests_as_documented():
    assert len(backtest(M, np.arange(1, 21) * 100.0)) == 11


# ------------------------------------------------------------ scoring and choosing
def test_scores_match_hand_calculation():
    s = score(backtest(M[:5], [100, 110, 120, 130, 140], min_history=3))
    assert s["last"]["mape"] == pytest.approx((10 / 130 + 10 / 140) / 2) and s["last"]["mae"] == 10 and s["last"]["bias"] == -10
    assert s["trend"]["mape"] == 0 and s["trend"]["mae"] == 0
    assert s["avg3"]["mape"] == pytest.approx((20 / 130 + 20 / 140) / 2) and s["avg3"]["worst"] == pytest.approx(20 / 130)


def test_a_method_that_beats_last_month_is_chosen_and_counts_as_validated():
    s = score(backtest(M[:5], [100, 110, 120, 130, 140], min_history=3))
    assert choose(s) == ("trend", True)


def test_when_nothing_beats_last_month_the_simplest_wins_and_is_not_validated():
    flat = score(backtest(M[:6], [100.0] * 6, min_history=3))          # every method is exact: a tie
    assert choose(flat) == ("last", False)
    worse = {"last": {"mape": 0.05}, "avg3": {"mape": 0.08}, "trend": {"mape": 0.07}}
    assert choose(worse) == ("last", False)
    assert choose({"last": {"mape": 0.10}, "avg3": {"mape": 0.06}, "trend": {"mape": 0.06}}) == ("avg3", True)   # tie between the two: simpler first


# ------------------------------------------------------------ the likely range
def test_interval_leaves_out_the_single_best_and_worst_miss():
    errs = [0.30, -0.10, 0.02, 0.0, 0.05, -0.05, 0.04, 0.06, 0.08, 0.12, 0.10]       # 11 misses
    assert interval(errs, 1) == (-0.05, 0.12)
    assert interval(errs, 0) == (-0.10, 0.30)


def test_range_uses_trim_only_with_enough_tests():
    rising = np.array([100 + 7 * i + (3 if i % 2 else -3) for i in range(20)], dtype=float)
    o = outlook(M, rising)
    assert len(o.tests) == 11 and o.trimmed == 1 and sum(o.in_range) == 9              # 9 of the 11 backtest months fall inside the range
    short = outlook(M[:14], rising[:14])
    assert len(short.tests) == 5 and short.trimmed == 0 and all(short.in_range)


def test_range_brackets_the_forecast_and_scales_with_it():
    rising = np.array([100 + 7 * i + (3 if i % 2 else -3) for i in range(20)], dtype=float)
    o = outlook(M, rising)
    assert o.low < o.forecast < o.high
    big = outlook(M, rising * 10)
    assert big.forecast == pytest.approx(o.forecast * 10) and big.low == pytest.approx(o.low * 10) and big.high == pytest.approx(o.high * 10)


# ------------------------------------------------------------ the outlook as a whole
def test_outlook_on_a_straight_line_is_exact_and_validated():
    o = outlook(M, np.arange(1, 21) * 100.0)
    assert (o.status, o.method) == ("beats_naive", "trend")
    assert o.forecast == pytest.approx(2100.0) and o.low == pytest.approx(2100.0) and o.high == pytest.approx(2100.0)
    assert o.last_month == "2018-08" and o.outlook_month == "2018-09" and o.last_actual == 2000


def test_outlook_on_a_flat_business_says_nothing_beats_last_month():
    o = outlook(M, [500.0] * 20)
    assert (o.status, o.method, o.forecast) == ("no_better_than_naive", "last", 500.0)


def test_outlook_month_rolls_over_the_year():
    assert next_month("2018-08") == "2018-09" and next_month("2017-12") == "2018-01"


def test_too_little_history_gives_no_forecast():
    o = outlook(M[:11], np.arange(1, 12) * 100.0)                       # 11 months: only 2 tests possible
    assert o.status == "insufficient_history" and o.forecast is None and "at least 12" in o.reason
    assert outlook(M[:12], np.arange(1, 13) * 100.0).status == "beats_naive"      # exactly 3 tests is enough


def test_a_month_with_no_orders_or_a_missing_value_gives_no_forecast():
    v = np.arange(1, 21) * 100.0
    for bad in (0.0, -5.0, math.nan, math.inf):
        w = v.copy()
        w[7] = bad
        o = outlook(M, w)
        assert o.status == "insufficient_evidence" and o.forecast is None and o.last_actual == 2000


def test_inputs_must_line_up():
    with pytest.raises(ValueError):
        outlook(M[:5], [1, 2, 3])
    with pytest.raises(ValueError):
        outlook([], [])


def test_the_chosen_method_is_the_one_with_the_lowest_average_miss_in_the_report():
    rng = np.random.default_rng(3)
    v = 1000 + np.cumsum(rng.normal(0, 40, 20))
    o = outlook(M, v)
    assert o.method == min(o.scores, key=lambda m: (round(o.scores[m]["mape"], 12), list(ol.METHODS).index(m)))
    assert o.forecast == pytest.approx(forecast(o.method, v))


# ------------------------------------------------------------ real data
@pytest.mark.needs_data
def test_real_series_is_the_overview_orders_and_the_outlook_is_consistent():
    from src.data_pipeline import load_datasets
    from src.kpi import KPIEngine
    d = load_datasets()
    m = KPIEngine(d["orders"], d["items"], d["reviews"]).monthly()
    m = m[m.in_window]
    o = outlook(list(m.month), m.orders.values)
    assert len(m) == 20 and len(o.tests) == 11 and o.outlook_month == "2018-09" and o.last_actual == m.orders.values[-1]
    assert o.low < o.forecast < o.high and o.scores["last"]["mape"] > 0
    assert o.method in ol.METHODS and (o.status == "beats_naive") == (o.scores[o.method]["mape"] < o.scores["last"]["mape"])


def test_recent_scores_cover_only_the_last_six_backtests():
    v = np.array([100.0] * 10 + [130.0] * 10)      # the jump is month 11: the second backtest, long before the last six
    o = outlook(M, v)
    assert len(o.tests) == 11
    assert o.recent_scores["last"]["mape"] == pytest.approx(0.0) and o.scores["last"]["mape"] == pytest.approx((30 / 130) / 11)   # one jump in 11 tests, none in the last 6
    assert o.recent_scores["last"]["mae"] == 0
    assert outlook(M[:14], np.arange(1, 15) * 100.0).recent_scores == {}                                                            # 5 tests: not more than 6, so no separate recent score

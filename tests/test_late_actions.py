"""Where-to-act engine: hand-built tables with known answers."""
import pandas as pd
import pytest

from src.optimize import late_actions as O
from src.predict.late import wilson

P = pd.Period


def frame(spec, month="2018-08"):
    """spec: {group: (orders, late)} -> one row per order."""
    rows = []
    for k, (n, late) in spec.items():
        rows += [{"k": k, "late": i < late, "month": P(month)} for i in range(n)]
    return pd.DataFrame(rows)


def run(spec, typical, **kw):
    f = frame(spec)
    return O.rank_excess(f, f, f["k"], f["k"], typical, **kw)


def test_excess_is_late_orders_beyond_the_typical_rate_and_only_for_clear_groups():
    r = run({"A": (100, 10), "B": (100, 6), "C": (20, 10), "D": (100, 4)}, typical=0.04)
    assert wilson(10, 100)[0] > 0.04 > wilson(6, 100)[0]                       # A is clearly above, B is not
    assert [x["key"] for x in r["rows"]] == ["A"]
    assert r["rows"][0]["excess"] == pytest.approx(10 - 100 * 0.04)             # 6 more than typical
    assert (r["rows"][0]["orders"], r["rows"][0]["late"], r["rows"][0]["rate"]) == (100, 10, 0.1)
    assert r["clear_count"] == 1 and r["total_excess"] == pytest.approx(6.0)
    assert r["eligible"] == 3                                                  # C has only 20 orders and is not counted


def test_groups_are_sorted_by_excess_then_rate_then_name_and_top_limits_the_rows_but_not_the_totals():
    spec = {"X": (1000, 100), "Y": (100, 20), "Z": (100, 20), "W": (100, 15)}
    r = run(spec, typical=0.05)
    ex = {x["key"]: x["excess"] for x in r["rows"]}
    assert ex["X"] == pytest.approx(100 - 50) and ex["Y"] == ex["Z"] == pytest.approx(15) and ex["W"] == pytest.approx(10)
    assert [x["key"] for x in r["rows"]] == ["X", "Y", "Z", "W"]                # Y and Z tie on excess and rate: by name
    t = run(spec, typical=0.05, top=2)
    assert [x["key"] for x in t["rows"]] == ["X", "Y"] and t["clear_count"] == 4 and t["total_excess"] == pytest.approx(50 + 15 + 15 + 10)


def test_minimum_orders_is_exact():
    assert run({"A": (30, 15)}, 0.02, min_orders=30)["clear_count"] == 1
    assert run({"A": (29, 15)}, 0.02, min_orders=30)["clear_count"] == 0


def test_a_group_must_be_clearly_above_not_just_above():
    assert run({"A": (100, 5)}, 0.04)["clear_count"] == 0                      # 5% against 4%: within the noise
    assert run({"A": (100, 5)}, 0.01)["clear_count"] == 1


def test_whole_period_rate_is_context_from_the_full_frame():
    recent_f = frame({"A": (100, 10)}, "2018-08")
    full = pd.concat([recent_f, frame({"A": (900, 90)}, "2018-01"), frame({"B": (50, 5)}, "2018-01")], ignore_index=True)
    r = O.rank_excess(recent_f, full, recent_f["k"], full["k"], 0.04)
    assert (r["rows"][0]["whole_orders"], r["rows"][0]["whole_rate"]) == (1000, 0.1)


def test_recent_keeps_only_the_latest_months():
    f = pd.concat([frame({"A": (5, 1)}, m) for m in ("2018-05", "2018-06", "2018-07", "2018-08")], ignore_index=True)
    assert sorted(O.recent(f)["month"].unique()) == [P("2018-06"), P("2018-07"), P("2018-08")]
    assert sorted(O.recent(f, months=1)["month"].unique()) == [P("2018-08")]


def test_nothing_clear_gives_empty_results_not_an_error():
    r = run({"A": (100, 4), "B": (100, 4)}, 0.04)
    assert r["rows"] == [] and r["clear_count"] == 0 and r["total_excess"] == 0
    assert O.scenario(r, 0.5) == {"steps": [], "all": 0.0}


def test_scenario_scales_the_excess_by_the_stated_share_and_accumulates():
    r = run({"X": (1000, 100), "Y": (100, 20)}, typical=0.05)                  # excess 50 and 15
    s = O.scenario(r, 0.5)
    assert [(x["rank"], x["key"]) for x in s["steps"]] == [(1, "X"), (2, "Y")]
    assert [x["avoided"] for x in s["steps"]] == pytest.approx([25.0, 7.5])
    assert [x["cumulative"] for x in s["steps"]] == pytest.approx([25.0, 32.5]) and s["all"] == pytest.approx(32.5)
    assert O.scenario(r, 1.0)["all"] == pytest.approx(65.0)


def test_all_includes_groups_beyond_the_top():
    r = run({"X": (1000, 100), "Y": (100, 20), "Z": (100, 20)}, 0.05, top=1)
    s = O.scenario(r, 1.0)
    assert len(s["steps"]) == 1 and s["steps"][0]["cumulative"] == pytest.approx(50.0) and s["all"] == pytest.approx(80.0)


@pytest.mark.parametrize("bad", [0, -0.1, 1.01])
def test_share_must_be_above_zero_and_at_most_one(bad):
    with pytest.raises(ValueError):
        O.scenario({"rows": [], "total_excess": 0}, bad)


@pytest.mark.needs_data
def test_real_excess_matches_a_hand_count_and_never_exceeds_the_late_orders():
    from src.api import late as A
    t, items, sellers = A.default_loader()
    rec = O.recent(t)
    typical = rec["late"].mean()
    r = O.rank_excess(rec, t, rec["seller_state"] + ">" + rec["customer_state"], t["seller_state"] + ">" + t["customer_state"], typical)
    top = r["rows"][0]
    a, b = top["key"].split(">")
    g = rec[(rec["seller_state"] == a) & (rec["customer_state"] == b)]
    assert (top["orders"], top["late"]) == (len(g), int(g["late"].sum()))
    assert top["excess"] == pytest.approx(g["late"].sum() - len(g) * typical)
    assert 0 < r["total_excess"] < rec["late"].sum()


def test_equal_excess_puts_the_higher_rate_first():
    r = run({"B": (200, 20), "A": (100, 15)}, typical=0.05)                    # both 10 over typical; A has the higher rate
    assert [x["excess"] for x in r["rows"]] == pytest.approx([10.0, 10.0])
    assert [x["key"] for x in r["rows"]] == ["A", "B"]

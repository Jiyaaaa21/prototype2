"""
Tests for src/data_governance.

Synthetic tests use tiny tables whose correct answers are worked out by hand.
Real-data tests (marked needs_data) check figures that were verified
independently against the raw CSVs during the audit.
"""
import json

import pandas as pd
import pytest

from config.settings import DATA_DIR
from src.data_governance import docs, schema as sc
from src.data_governance.metrics_catalog import METRICS, Availability
from src.data_governance.validator import (
    DatasetValidator, Severity, in_reliable_window, iqr_outliers,
)


def ts(s):
    return pd.Timestamp(s)


def make_orders(rows):
    cols = ["order_id", "customer_id", "order_status", "order_purchase_timestamp",
            "order_approved_at", "order_delivered_carrier_date",
            "order_delivered_customer_date", "order_estimated_delivery_date"]
    df = pd.DataFrame(rows, columns=cols)
    for c in cols[3:]:
        df[c] = pd.to_datetime(df[c])
    return df


def validator(**tables):
    return DatasetValidator(tables)


def one(v, check, table=None):
    found = [f for f in v.findings if f.check == check and (table is None or f.table == table)]
    assert len(found) == 1, f"expected one '{check}' finding, got {len(found)}"
    return found[0]


# ---------------------------------------------------------------- schema
def test_missing_column_is_error_and_extra_is_warning():
    df = pd.DataFrame({"seller_id": ["a"], "seller_city": ["x"], "seller_state": ["SP"],
                       "bogus": [1]})  # seller_zip_code_prefix missing
    v = validator(sellers=df)
    v.check_schema()
    errs = [f for f in v.findings if f.table == "sellers" and f.severity is Severity.ERROR]
    warns = [f for f in v.findings if f.table == "sellers" and f.severity is Severity.WARNING]
    assert errs and errs[0].detail["missing"] == ["seller_zip_code_prefix"]
    assert warns and warns[0].detail["extra"] == ["bogus"]


# ----------------------------------------------------------------- keys
def test_duplicate_primary_key_error_but_reviews_only_warning():
    orders = make_orders([["o1", "c1", "delivered", "2017-02-01", None, None, None, None],
                          ["o1", "c2", "delivered", "2017-02-02", None, None, None, None]])
    reviews = pd.DataFrame({"review_id": ["r1", "r1", "r2"], "order_id": ["o1", "o1", "o2"],
                            "review_score": [5, 4, 3]})
    v = validator(orders=orders, reviews=reviews)
    v.check_primary_keys()
    assert one(v, "primary_key_duplicate", "orders").severity is Severity.ERROR
    assert one(v, "primary_key_duplicate", "orders").count == 1
    rv = one(v, "primary_key_duplicate", "reviews")
    assert rv.severity is Severity.WARNING and rv.count == 1


def test_foreign_key_orphans_counted_and_severity_depends_on_requirement():
    orders = make_orders([["o1", "c1", "delivered", "2017-02-01", None, None, None, None]])
    items = pd.DataFrame({"order_id": ["o1", "o1", "ghost"], "order_item_id": [1, 2, 1],
                          "product_id": ["p1", "p1", "p1"], "seller_id": ["s1"] * 3,
                          "price": [1.0] * 3, "freight_value": [0.0] * 3})
    products = pd.DataFrame({"product_id": ["p1"], "product_category_name": ["unmapped"]})
    translation = pd.DataFrame({"product_category_name": ["known"],
                                "product_category_name_english": ["Known"]})
    v = validator(orders=orders, order_items=items, products=products,
                  category_translation=translation)
    v.check_foreign_keys()
    fk_items = [f for f in v.findings if f.table == "order_items" and f.detail["column"] == "order_id"]
    assert fk_items[0].count == 1 and fk_items[0].severity is Severity.ERROR
    fk_prod = [f for f in v.findings if f.table == "products"][0]
    assert fk_prod.count == 1 and fk_prod.severity is Severity.WARNING


# ---------------------------------------------------------------- dates
def test_unparseable_date_is_error():
    orders = pd.DataFrame({"order_id": ["o1", "o2"], "customer_id": ["c1", "c2"],
                           "order_status": ["delivered"] * 2,
                           "order_purchase_timestamp": ["2017-01-05 10:00:00", "not a date"],
                           "order_approved_at": [None, None], "order_delivered_carrier_date": [None, None],
                           "order_delivered_customer_date": [None, None],
                           "order_estimated_delivery_date": [None, None]})
    v = validator(orders=orders)
    v.check_dates()
    f = one(v, "date_parse")
    assert f.severity is Severity.ERROR and f.count == 1


def test_window_boundaries():
    s = pd.Series(pd.to_datetime(["2016-12-31 23:59", "2017-01-01 00:00",
                                  "2018-08-31 23:59", "2018-09-01 00:00"]))
    assert in_reliable_window(s).tolist() == [False, True, True, False]


# ------------------------------------------------------ temporal coverage
def test_temporal_coverage_flags_gap_outside_and_sparse_month():
    rows, i = [], 0
    def add(month, n):
        nonlocal i
        for _ in range(n):
            i += 1
            rows.append([f"o{i}", f"c{i}", "delivered", f"{month}-10", None, None, None, None])
    add("2016-12", 1)      # outside window, sparse
    # 2017-01 .. 2017-02: normal and sparse-inside-window
    add("2017-01", 150)
    add("2017-02", 50)     # inside window but < 100 orders -> WARNING
    add("2017-04", 150)    # 2017-03 missing -> gap
    v = validator(orders=make_orders(rows))
    v.check_temporal_coverage()
    assert one(v, "temporal_gap").detail["months"] == ["2017-03"]
    assert one(v, "sparse_month_in_window").detail["months"] == ["2017-02", "2017-03"]
    outside = one(v, "outside_reliable_window")
    assert outside.detail["months"] == {"2016-12": 1}
    m = {r["month"]: r for r in v.facts["monthly_orders"]}
    assert m["2017-03"]["orders"] == 0 and m["2017-01"]["in_reliable_window"]
    assert v.facts["window_months"] == 4 and v.facts["window_min_monthly_orders"] == 0


# ----------------------------------------------------------- consistency
def test_consistency_findings_with_hand_counted_values():
    orders = make_orders([
        # delivered, no delivery date
        ["o1", "c1", "delivered", "2017-02-01", "2017-02-01", "2017-02-02", None, "2017-02-20"],
        # canceled but has delivery date
        ["o2", "c2", "canceled", "2017-02-01", "2017-02-01", "2017-02-02", "2017-02-05", "2017-02-20"],
        # delivered before purchase (ERROR) and before carrier (WARNING)
        ["o3", "c3", "delivered", "2017-02-10", "2017-02-10", "2017-02-12", "2017-02-09", "2017-02-20"],
        # clean
        ["o4", "c4", "delivered", "2017-02-01", "2017-02-01", "2017-02-02", "2017-02-06", "2017-02-20"],
    ])
    v = validator(orders=orders)
    v.check_consistency()
    assert one(v, "delivered_without_date").count == 1
    assert one(v, "delivery_date_on_undelivered").count == 1
    dbp = one(v, "delivered_before_purchase")
    assert dbp.count == 1 and dbp.severity is Severity.ERROR
    assert one(v, "delivered_before_carrier").count == 1


def test_payment_reconciliation_percentage():
    items = pd.DataFrame({"order_id": ["a", "b", "c"], "order_item_id": [1, 1, 1],
                          "product_id": ["p"] * 3, "seller_id": ["s"] * 3,
                          "price": [100.0, 50.0, 20.0], "freight_value": [10.0, 5.0, 0.0]})
    pay = pd.DataFrame({"order_id": ["a", "b", "b", "c"], "payment_sequential": [1, 1, 2, 1],
                        "payment_type": ["credit_card"] * 4, "payment_installments": [1] * 4,
                        # a: 110 ok; b: 30+25=55 ok; c: 25 vs 20 -> mismatch
                        "payment_value": [110.0, 30.0, 25.0, 25.0]})
    v = validator(order_items=items, payments=pay)
    v.check_consistency()
    r = v.facts["payment_reconciliation"]
    assert r["orders_compared"] == 3 and r["mismatched"] == 1 and r["mismatch_pct"] == 33.33


def test_multiple_reviews_and_score_range():
    rev = pd.DataFrame({"review_id": ["r1", "r2", "r3"], "order_id": ["o1", "o1", "o2"],
                        "review_score": [5, 3, 6]})
    v = validator(reviews=rev)
    v.check_consistency()
    assert one(v, "multiple_reviews_per_order").count == 1
    assert one(v, "review_score_range").count == 1
    assert one(v, "review_score_range").severity is Severity.ERROR


# -------------------------------------------------------------- outliers
def test_iqr_outliers_hand_computed():
    s = pd.Series([1.0] * 20 + [100.0])   # Q1 = Q3 = 1 -> fence 1 -> only 100 above
    r = iqr_outliers(s)
    assert r["count"] == 1 and r["max"] == 100.0 and r["fence"] == 1.0


# ---------------------------------------------------------- behaviour
def test_validator_does_not_modify_inputs():
    orders = make_orders([["o1", "c1", "delivered", "2017-02-01", None, None, None, None]])
    before = orders.copy(deep=True)
    v = validator(orders=orders)
    v.check_primary_keys(); v.check_consistency(); v.check_temporal_coverage()
    pd.testing.assert_frame_equal(orders, before)


def test_report_passed_flag_and_json_roundtrip(tmp_path):
    v = validator(sellers=pd.DataFrame({"seller_id": ["a"]}))  # most columns missing -> ERRORs
    report = v.validate()
    assert report.passed is False and report.summary()["ERROR"] > 0
    path = tmp_path / "r.json"
    report.to_json(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["passed"] is False and data["reliable_window"]["start"] == sc.RELIABLE_WINDOW_START


# ------------------------------------------------------------- catalogue
def test_catalog_never_claims_unavailable_data_as_measurable():
    names = {m.name: m for m in METRICS}
    for name in ("Marketing Expenditure", "Cost of Goods Sold / Net Profit", "Inventory Quantities",
                 "Historical Discount Interventions", "Seller Operating Costs",
                 "Customer Acquisition Cost / Lifetime Value"):
        assert names[name].availability is Availability.UNAVAILABLE
    assert names["Contribution Margin"].availability is Availability.ASSUMPTION
    assert names["Gross Merchandise Value (GMV)"].availability is Availability.CALCULATED
    assert "not accounting revenue" in names["Gross Merchandise Value (GMV)"].limitation


def test_dictionary_covers_every_expected_column_and_file():
    assert set(sc.DICTIONARY) == set(sc.FILES) == set(sc.COMPONENT_MAP)
    for table, cols in sc.PRIMARY_KEYS.items():
        assert all(c in sc.DICTIONARY[table] for c in cols)
    for fk in sc.FOREIGN_KEYS:
        assert fk.column in sc.DICTIONARY[fk.child] and fk.parent_column in sc.DICTIONARY[fk.parent]


# ------------------------------------------------------------- real data
@pytest.fixture(scope="module")
def real_report():
    return DatasetValidator.from_directory(DATA_DIR).validate()


@pytest.mark.needs_data
def test_real_data_no_errors_and_expected_facts(real_report):
    r = real_report
    assert r.passed, [f.message for f in r.findings if f.severity is Severity.ERROR]
    assert r.facts["rows"]["orders"] == 99441
    assert r.facts["rows"]["order_items"] == 112650
    assert r.get("primary_key_duplicate", "reviews")[0].count == 814
    assert r.get("delivered_without_date")[0].count == 8
    assert r.facts["customers"]["repeat_rate_pct"] == 3.12
    assert r.facts["payment_reconciliation"]["mismatch_pct"] == 0.37


@pytest.mark.needs_data
def test_real_data_window_and_coverage(real_report):
    f = real_report.facts
    months = {m["month"]: m for m in f["monthly_orders"]}
    assert f["window_months"] == 20 and f["window_min_monthly_orders"] == 800
    assert (months["2016-09"]["orders"], months["2016-11"]["orders"], months["2016-12"]["orders"]) == (4, 0, 1)
    assert (months["2018-09"]["orders"], months["2018-10"]["orders"]) == (16, 4)
    assert not real_report.get("sparse_month_in_window")
    assert f["order_status_counts"]["canceled"] == 625


@pytest.mark.needs_data
def test_committed_docs_match_generated_content():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent / "docs"
    assert (root / "data_dictionary.md").read_text(encoding="utf-8") == docs.render_data_dictionary()
    assert (root / "metric_availability.md").read_text(encoding="utf-8") == docs.render_metric_catalog()

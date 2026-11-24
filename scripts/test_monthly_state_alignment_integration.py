
import pandas as pd

from config.settings import DATA_DIR

from src.components.customer_management import CustomerManagement
from src.components.product_management import ProductManagement
from src.components.seller_management import SellerManagement
from src.components.order_sales_management import OrderSalesManagement
from src.components.payment_revenue_management import PaymentRevenueManagement
from src.components.delivery_customer_experience import (
    DeliveryCustomerExperience
)
from src.simulation.monthly_state_aligner import MonthlyStateAligner


from src.data_pipeline import (  # noqa: F401  (re-exported for other test scripts)
    build_monthly_states,
    build_specifications,
    existing_columns,
    load_datasets,
)


def check_close(actual, expected, label):
    assert abs(float(actual) - float(expected)) < 0.01, (
        f"{label} mismatch: actual={actual}, expected={expected}"
    )


def main():
    print("\nLOADING OLIST DATASETS")
    data = load_datasets()
    print("All datasets loaded.")

    print("\nBUILDING MONTHLY STATES")
    monthly_states = build_monthly_states(data)

    purchase_dates = pd.to_datetime(
        data["orders"]["order_purchase_timestamp"],
        errors="raise"
    )

    timeline = pd.period_range(
        start=purchase_dates.min().to_period("M"),
        end=purchase_dates.max().to_period("M"),
        freq="M"
    )

    assert len(timeline) == 26
    assert str(timeline[0]) == "2016-09"
    assert str(timeline[-1]) == "2018-10"

    print("Source timeline:", len(timeline), "months")
    print("Range:", timeline[0], "to", timeline[-1])

    specifications = build_specifications(monthly_states)

    aligner = MonthlyStateAligner(
        timeline=timeline,
        specifications=specifications
    )

    print("\nALIGNING ALL MONTHLY STATES")
    aligned = aligner.align(monthly_states)

    assert set(aligned) == set(monthly_states)

    # --------------------------------------------------
    # 1. TIMELINE AND GRAIN VALIDATION
    # --------------------------------------------------

    print("\nALIGNED STATE AUDIT")
    print("-" * 65)

    entity_keys = {
        "customer": ["purchase_month"],
        "product": ["purchase_month", "product_id"],
        "category": ["purchase_month", "category_english"],
        "seller": ["purchase_month", "seller_id"],
        "order_sales": ["purchase_month"],
        "payment_revenue": ["purchase_month"],
        "delivery_experience": ["purchase_month"]
    }

    for name, frame in aligned.items():
        keys = entity_keys[name]

        assert not frame.duplicated(keys).any(), (
            f"{name}: duplicate aligned keys found."
        )

        if not specifications[name]["entity_keys"]:
            assert frame["purchase_month"].astype(str).tolist() == (
                timeline.astype(str).tolist()
            ), f"{name}: summary timeline is incomplete."

        print(
            f"{name}: {len(frame)} records, "
            f"{frame['purchase_month'].nunique()} represented months"
        )

    # --------------------------------------------------
    # 2. ZERO-ACTIVITY MONTH VALIDATION
    # --------------------------------------------------

    print("\nZERO-ACTIVITY MONTH VALIDATION")
    print("-" * 65)

    zero_month = "2016-11"

    for name in [
        "customer",
        "order_sales",
        "payment_revenue",
        "delivery_experience"
    ]:
        row = aligned[name].loc[
            aligned[name]["purchase_month"] == zero_month
        ]

        assert len(row) == 1, (
            f"{name}: missing zero-activity month."
        )

        for column in specifications[name]["zero_fill_columns"]:
            assert row.iloc[0][column] == 0, (
                f"{name}: {column} was not zero-filled."
            )

    # Average metrics must not be invented for a zero-activity month.
    for name, average_columns in {
        "customer": ["average_order_value"],
        "order_sales": ["average_order_value"],
        "payment_revenue": ["average_payment_per_order"],
        "delivery_experience": [
            "average_delivery_duration_days",
            "average_delivery_delay_days",
            "average_review_score"
        ]
    }.items():
        row = aligned[name].loc[
            aligned[name]["purchase_month"] == zero_month
        ]

        for column in average_columns:
            if column in row.columns:
                assert pd.isna(row.iloc[0][column]), (
                    f"{name}: {column} should remain missing "
                    "for a zero-activity month."
                )

    print("Zero-activity month checks passed.")

    # Sparse entity-level states must not receive fabricated records.
    for name in ["product", "category", "seller"]:
        assert zero_month not in set(
            aligned[name]["purchase_month"]
        ), f"{name}: fabricated entity records found."

    print("Sparse entity-state checks passed.")

    # --------------------------------------------------
    # 3. HISTORICAL RECONCILIATION
    # --------------------------------------------------

    print("\nHISTORICAL RECONCILIATION")
    print("-" * 65)

    check_close(
        aligned["customer"]["total_orders"].sum(),
        monthly_states["customer"]["total_orders"].sum(),
        "Customer orders"
    )

    check_close(
        aligned["product"]["item_line_count"].sum(),
        monthly_states["product"]["item_line_count"].sum(),
        "Product item lines"
    )

    check_close(
        aligned["product"]["units_value"].sum(),
        monthly_states["product"]["units_value"].sum(),
        "Product merchandise value"
    )

    check_close(
        aligned["category"]["item_line_count"].sum(),
        monthly_states["category"]["item_line_count"].sum(),
        "Category item lines"
    )

    check_close(
        aligned["category"]["merchandise_value"].sum(),
        monthly_states["category"]["merchandise_value"].sum(),
        "Category merchandise value"
    )

    check_close(
        aligned["seller"]["item_line_count"].sum(),
        monthly_states["seller"]["item_line_count"].sum(),
        "Seller item lines"
    )

    check_close(
        aligned["seller"]["merchandise_value"].sum(),
        monthly_states["seller"]["merchandise_value"].sum(),
        "Seller merchandise value"
    )

    check_close(
        aligned["order_sales"]["order_count"].sum(),
        monthly_states["order_sales"]["order_count"].sum(),
        "Order count"
    )

    check_close(
        aligned["order_sales"]["merchandise_value"].sum(),
        monthly_states["order_sales"]["merchandise_value"].sum(),
        "Order merchandise value"
    )

    check_close(
        aligned["payment_revenue"]["total_payment_value"].sum(),
        monthly_states["payment_revenue"]["total_payment_value"].sum(),
        "Payment value"
    )

    check_close(
        aligned["delivery_experience"]["total_orders"].sum(),
        monthly_states["delivery_experience"]["total_orders"].sum(),
        "Delivery monthly order count"
    )

    print("All seven state reconciliations passed.")

    print("\nALL MONTHLY STATE ALIGNMENT INTEGRATION TESTS PASSED.")


if __name__ == "__main__":
    main()

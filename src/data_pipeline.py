"""
Data pipeline: load the Olist CSVs and build the monthly component states.

Moved verbatim from scripts/test_monthly_state_alignment_integration.py so that
production code no longer imports from a test script. No logic changed.
"""
import threading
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


def load_datasets():
    files = {
        "customers": "olist_customers_dataset.csv",
        "orders": "olist_orders_dataset.csv",
        "items": "olist_order_items_dataset.csv",
        "products": "olist_products_dataset.csv",
        "sellers": "olist_sellers_dataset.csv",
        "payments": "olist_order_payments_dataset.csv",
        "reviews": "olist_order_reviews_dataset.csv",
        "translation": "product_category_name_translation.csv"
    }

    return {
        name: pd.read_csv(DATA_DIR / filename)
        for name, filename in files.items()
    }


_SHARED = None
_SHARED_LOCK = threading.Lock()


def load_shared():
    """The Olist tables read once per process and handed out as copies. The API's services all start at once;
    reading the CSV files once instead of once per service saves minutes on a laptop. Each caller gets its own
    copy, so no service can change another's data."""
    global _SHARED
    with _SHARED_LOCK:
        if _SHARED is None:
            _SHARED = load_datasets()
        return {k: v.copy() for k, v in _SHARED.items()}


def existing_columns(frame, candidates):
    return [column for column in candidates if column in frame.columns]


def build_monthly_states(data):
    # 1. Customer
    customer_manager = CustomerManagement(
        data["customers"],
        data["orders"],
        data["items"]
    )
    customer_manager.build_monthly_state()
    customer_monthly = customer_manager.monthly_state

    # 2. Product and Category
    product_manager = ProductManagement(
        data["products"],
        data["items"],
        data["translation"]
    )
    product_manager.orders = data["orders"].copy(deep=True)
    product_manager.build_monthly_state()

    product_monthly = product_manager.product_monthly_state
    category_monthly = product_manager.category_monthly_state

    # 3. Seller
    seller_manager = SellerManagement(
        data["sellers"],
        data["items"],
        data["orders"]
    )
    seller_manager.build_monthly_state()
    seller_monthly = seller_manager.monthly_state

    # 4. Order and Sales
    order_manager = OrderSalesManagement(
        data["orders"],
        data["items"],
        data["customers"],
        data["products"],
        data["sellers"]
    )
    order_manager.build_order_state()
    order_monthly = order_manager.monthly_state

    # 5. Payment and Revenue
    payment_manager = PaymentRevenueManagement(
        data["orders"],
        data["payments"]
    )
    payment_manager.build_payment_state()
    payment_monthly = payment_manager.monthly_state

    # 6. Delivery and Customer Experience
    delivery_manager = DeliveryCustomerExperience(
        data["orders"],
        data["items"],
        data["reviews"],
        data["customers"],
        data["sellers"]
    )
    delivery_manager.build_all_states()
    delivery_monthly = delivery_manager.monthly_state

    monthly_states = {
        "customer": customer_monthly,
        "product": product_monthly,
        "category": category_monthly,
        "seller": seller_monthly,
        "order_sales": order_monthly,
        "payment_revenue": payment_monthly,
        "delivery_experience": delivery_monthly
    }

    return monthly_states


def build_specifications(monthly_states):
    order_state = monthly_states["order_sales"]
    payment_state = monthly_states["payment_revenue"]
    delivery_state = monthly_states["delivery_experience"]

    order_status_columns = [
        column for column in order_state.columns
        if column.startswith("status_")
    ]

    payment_method_columns = [
        column for column in payment_state.columns
        if column.startswith("method_value_")
    ]

    delivery_count_candidates = [
        "total_orders",
        "delivered_orders",
        "late_orders",
        "on_time_orders",
        "pending_orders",
        "unavailable_orders",
        "orders_with_reviews",
        "total_review_records"
    ]

    delivery_zero_columns = existing_columns(
        delivery_state,
        delivery_count_candidates
    )

    return {
        "customer": {
            "entity_keys": [],
            "zero_fill_columns": [
                "total_orders",
                "active_customers",
                "orders_with_items",
                "item_count",
                "merchandise_spend",
                "freight_spend"
            ]
        },
        "product": {
            "entity_keys": ["product_id"],
            "zero_fill_columns": []
        },
        "category": {
            "entity_keys": ["category_english"],
            "zero_fill_columns": []
        },
        "seller": {
            "entity_keys": ["seller_id"],
            "zero_fill_columns": []
        },
        "order_sales": {
            "entity_keys": [],
            "zero_fill_columns": [
                "order_count",
                "orders_with_items",
                "merchandise_value",
                "freight_value",
                *order_status_columns
            ]
        },
        "payment_revenue": {
            "entity_keys": [],
            "zero_fill_columns": [
                "total_orders",
                "orders_with_payments",
                "payment_record_count",
                "total_payment_value",
                *payment_method_columns
            ]
        },
        "delivery_experience": {
            "entity_keys": [],
            "zero_fill_columns": delivery_zero_columns
        }
    }

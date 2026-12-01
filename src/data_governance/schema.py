"""
Olist schema: expected columns, keys, relationships, data dictionary and
dataset-to-component mapping. Single source of truth for the validator and the
generated docs.
"""
from __future__ import annotations

from dataclasses import dataclass

# --- Analysis window (decision D1, approved) -------------------------------
# Trends and period comparisons use this window only. Months outside it stay in
# the data but are flagged "sparse": Nov 2016 has no orders, Dec 2016 has 1, and
# Sep/Oct 2018 have 16 and 4 (partial extraction).
RELIABLE_WINDOW_START = "2017-01"
RELIABLE_WINDOW_END = "2018-08"

# --- Review rule (decision D2, approved) ------------------------------------
# One review score per order = mean of that order's review scores.
REVIEW_RULE = "mean of review_score per order_id"

FILES = {
    "orders": "olist_orders_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "payments": "olist_order_payments_dataset.csv",
    "reviews": "olist_order_reviews_dataset.csv",
    "customers": "olist_customers_dataset.csv",
    "products": "olist_products_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "geolocation": "olist_geolocation_dataset.csv",
    "category_translation": "product_category_name_translation.csv",
}

# Columns parsed as timestamps, per table.
DATE_COLUMNS = {
    "orders": [
        "order_purchase_timestamp", "order_approved_at",
        "order_delivered_carrier_date", "order_delivered_customer_date",
        "order_estimated_delivery_date",
    ],
    "order_items": ["shipping_limit_date"],
    "reviews": ["review_creation_date", "review_answer_timestamp"],
}

# Primary keys. Geolocation has no key (many rows per zip prefix).
PRIMARY_KEYS = {
    "orders": ["order_id"],
    "order_items": ["order_id", "order_item_id"],
    "payments": ["order_id", "payment_sequential"],
    "reviews": ["review_id"],
    "customers": ["customer_id"],
    "products": ["product_id"],
    "sellers": ["seller_id"],
    "category_translation": ["product_category_name"],
}


@dataclass(frozen=True)
class ForeignKey:
    child: str
    column: str
    parent: str
    parent_column: str
    required: bool = True  # False: orphans are expected and reported as INFO


FOREIGN_KEYS = [
    ForeignKey("orders", "customer_id", "customers", "customer_id"),
    ForeignKey("order_items", "order_id", "orders", "order_id"),
    ForeignKey("order_items", "product_id", "products", "product_id"),
    ForeignKey("order_items", "seller_id", "sellers", "seller_id"),
    ForeignKey("payments", "order_id", "orders", "order_id"),
    ForeignKey("reviews", "order_id", "orders", "order_id"),
    ForeignKey("products", "product_category_name", "category_translation",
               "product_category_name", required=False),
]

# column -> (type, description)
DICTIONARY: dict[str, dict[str, tuple[str, str]]] = {
    "orders": {
        "order_id": ("string", "Unique order identifier."),
        "customer_id": ("string", "Per-order customer key (changes on every order); links to customers."),
        "order_status": ("category", "Order lifecycle status (delivered, shipped, canceled, unavailable, ...)."),
        "order_purchase_timestamp": ("datetime", "When the customer placed the order."),
        "order_approved_at": ("datetime", "When payment was approved."),
        "order_delivered_carrier_date": ("datetime", "When the order was handed to the carrier."),
        "order_delivered_customer_date": ("datetime", "When the customer received the order."),
        "order_estimated_delivery_date": ("datetime", "Delivery date promised to the customer at purchase."),
    },
    "order_items": {
        "order_id": ("string", "Order the line belongs to."),
        "order_item_id": ("int", "Sequence number of the item within the order (one row per unit; there is no quantity column)."),
        "product_id": ("string", "Product sold."),
        "seller_id": ("string", "Seller fulfilling the item."),
        "shipping_limit_date": ("datetime", "Deadline for the seller to hand the item to the carrier."),
        "price": ("float", "Item price in BRL, excluding freight."),
        "freight_value": ("float", "Freight charged to the customer for the item, in BRL. Not the logistics cost."),
    },
    "payments": {
        "order_id": ("string", "Order paid."),
        "payment_sequential": ("int", "Sequence of payment methods used for the order."),
        "payment_type": ("category", "credit_card, boleto, voucher, debit_card or not_defined."),
        "payment_installments": ("int", "Number of installments chosen."),
        "payment_value": ("float", "Amount paid with this method, in BRL."),
    },
    "reviews": {
        "review_id": ("string", "Review identifier. Not unique in the source file."),
        "order_id": ("string", "Order reviewed. Some orders have several reviews."),
        "review_score": ("int", "Satisfaction score, 1 (worst) to 5 (best)."),
        "review_comment_title": ("string", "Optional comment title (mostly empty)."),
        "review_comment_message": ("string", "Optional comment text (often empty)."),
        "review_creation_date": ("datetime", "When the satisfaction survey was sent."),
        "review_answer_timestamp": ("datetime", "When the customer answered."),
    },
    "customers": {
        "customer_id": ("string", "Per-order customer key; links to orders."),
        "customer_unique_id": ("string", "Stable customer identity; use this to identify repeat buyers."),
        "customer_zip_code_prefix": ("string", "First five digits of the customer zip code."),
        "customer_city": ("string", "Customer city."),
        "customer_state": ("category", "Customer state (UF)."),
    },
    "products": {
        "product_id": ("string", "Unique product identifier."),
        "product_category_name": ("category", "Category name in Portuguese."),
        "product_name_lenght": ("int", "Characters in the product name (column name misspelled in the source)."),
        "product_description_lenght": ("int", "Characters in the description (column name misspelled in the source)."),
        "product_photos_qty": ("int", "Number of product photos."),
        "product_weight_g": ("float", "Weight in grams."),
        "product_length_cm": ("float", "Length in cm."),
        "product_height_cm": ("float", "Height in cm."),
        "product_width_cm": ("float", "Width in cm."),
    },
    "sellers": {
        "seller_id": ("string", "Unique seller identifier."),
        "seller_zip_code_prefix": ("string", "First five digits of the seller zip code."),
        "seller_city": ("string", "Seller city."),
        "seller_state": ("category", "Seller state (UF)."),
    },
    "geolocation": {
        "geolocation_zip_code_prefix": ("string", "Zip code prefix."),
        "geolocation_lat": ("float", "Latitude."),
        "geolocation_lng": ("float", "Longitude."),
        "geolocation_city": ("string", "City."),
        "geolocation_state": ("category", "State (UF)."),
    },
    "category_translation": {
        "product_category_name": ("category", "Category name in Portuguese."),
        "product_category_name_english": ("category", "Category name in English."),
    },
}

EXPECTED_COLUMNS = {t: list(cols) for t, cols in DICTIONARY.items()}

# table -> (primary component, secondary components)
COMPONENT_MAP = {
    "orders": ("Order & Sales Management", ["Delivery & Customer Experience", "Customer Management"]),
    "order_items": ("Order & Sales Management", ["Product Management", "Seller Management", "Payment & Revenue Management"]),
    "payments": ("Payment & Revenue Management", ["Order & Sales Management"]),
    "reviews": ("Delivery & Customer Experience", ["Customer Management"]),
    "customers": ("Customer Management", ["Order & Sales Management"]),
    "products": ("Product Management", []),
    "sellers": ("Seller Management", []),
    "geolocation": ("Customer Management", ["Seller Management"]),
    "category_translation": ("Product Management", []),
}

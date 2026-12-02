"""
Metric availability catalogue.

Each metric is classified by how the Olist data supports it. Nothing here is a
calculation: the KPI engine (Phase 4) implements the formulas, the catalogue
records what the data can and cannot support.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Availability(str, Enum):
    MEASURABLE = "Directly measurable"
    CALCULATED = "Calculated from available fields"
    PROXY = "Proxy-based"
    ASSUMPTION = "Requires additional assumptions"
    UNAVAILABLE = "Unavailable"


A = Availability


@dataclass(frozen=True)
class Metric:
    name: str
    category: str
    availability: Availability
    definition: str
    sources: str          # "csv: columns"
    limitation: str


METRICS: list[Metric] = [
    # --- A. Financial and revenue -------------------------------------
    Metric("Gross Merchandise Value (GMV)", "Financial", A.CALCULATED,
           "Sum of item price over all orders placed in the period, before cancellations.",
           "order_items: price; orders: order_status",
           "Merchandise value only: not accounting revenue, not net of cancellations, refunds or discounts, and excludes freight. Implemented in src/kpi/engine.py."),
    Metric("Net Merchandise Value", "Financial", A.CALCULATED,
           "GMV excluding orders with status canceled or unavailable.",
           "order_items: price; orders: order_status",
           "Still includes orders in progress (shipped, invoiced, processing). Not net of returns, refunds or discounts: none are recorded."),
    Metric("Revenue Growth Rate", "Financial", A.CALCULATED,
           "(GMV in period - GMV in previous period) / GMV in previous period.",
           "order_items: price; orders: order_purchase_timestamp",
           "Valid only inside the reliable window (2017-01 to 2018-08); growth off months with 1 to 16 orders is meaningless."),
    Metric("Average Order Value (AOV)", "Financial", A.CALCULATED,
           "Net GMV / orders that are not canceled or unavailable and have items.",
           "order_items: price; orders: order_id",
           "Excludes freight. Orders without items are left out of the denominator."),
    Metric("Revenue per Customer", "Financial", A.CALCULATED,
           "Net GMV / distinct customers (customer_unique_id) with at least one order that was not canceled or unavailable.",
           "order_items: price; orders: order_status; customers: customer_unique_id",
           "About 97% of customers order once, so this is close to AOV. Shown as 'net sales per customer'; customers whose only orders were canceled are not counted."),
    Metric("Payment Method Mix", "Financial", A.MEASURABLE,
           "Share of payment value by payment type, and the average number of installments on credit-card payments.",
           "payments: payment_type, payment_value, payment_installments",
           "Payment value includes freight and installment interest, and covers all orders placed in the period, including canceled ones."),
    Metric("Payment Value", "Financial", A.MEASURABLE,
           "Sum of payment_value.",
           "payments: payment_value",
           "Includes freight and installment interest; does not equal GMV. Voucher splits mean several rows per order."),
    Metric("Freight-to-Order-Value Ratio", "Financial", A.CALCULATED,
           "Sum of freight_value / sum of price.",
           "order_items: freight_value, price",
           "Freight is what the customer paid, not what logistics cost the seller or platform."),
    Metric("Contribution Margin", "Financial", A.ASSUMPTION,
           "Revenue minus variable cost. Cannot be derived from the data.",
           "none",
           "No cost, commission or margin fields exist. Any figure needs external assumptions (the existing twin uses documented ones in docs/method_and_assumptions.md) and must be labelled assumption-based."),
    # --- B. Sales -------------------------------------------------------
    Metric("Total Orders", "Sales", A.MEASURABLE,
           "Count of distinct order_id.", "orders: order_id",
           "Status scope must be stated when quoted."),
    Metric("Completed Orders", "Sales", A.CALCULATED,
           "Orders with order_status = delivered.", "orders: order_status",
           "'Delivered' is the only terminal success status; shipped and invoiced orders are still in progress."),
    Metric("Cancellation Rate", "Sales", A.CALCULATED,
           "Orders with status canceled / total orders.", "orders: order_status",
           "'Unavailable' orders are a separate status and are reported separately. No cancellation reason is recorded."),
    Metric("Sales Growth / Order Growth Rate", "Sales", A.CALCULATED,
           "Period-over-period change in GMV or order count.", "orders, order_items",
           "Reliable window only."),
    Metric("Average Selling Price", "Sales", A.CALCULATED,
           "Sum of price / number of item rows.", "order_items: price",
           "There is no quantity column: each row is one unit."),
    Metric("Product Category Contribution", "Sales", A.CALCULATED,
           "Category GMV / total GMV, using the English category name where a translation exists and the original name otherwise.",
           "order_items: price; products: product_category_name; category_translation",
           "Products with no category are shown as 'Uncategorised' and kept out of the named-category ranking."),
    Metric("Seller-wise Sales Contribution", "Sales", A.CALCULATED,
           "Seller GMV / total GMV.", "order_items: seller_id, price", "Concentrated: the top 10% of sellers account for about 67% of GMV, and about 59% of sellers have fewer than 10 orders."),
    # --- C. Customer ----------------------------------------------------
    Metric("Repeat Purchase Rate", "Customer", A.CALCULATED,
           "Among customers whose first order was delivered and placed early enough for 180 days to be observed inside the "
           "reliable period, the share who placed another order within 180 days.",
           "customers: customer_unique_id; orders: order_purchase_timestamp, order_status",
           "Only about 3% of customers repeat. The cohort excludes recent customers so they are not mislabelled as non-repeaters."),
    Metric("Customer Retention Rate", "Customer", A.PROXY,
           "Same measure as repeat purchase within 180 days: with no account data, retention can only be inferred from repeat orders.",
           "customers: customer_unique_id; orders: order_purchase_timestamp",
           "Not shown separately: in this data it equals the repeat purchase rate, so a second card would repeat the same number."),
    Metric("Customer Purchase Frequency", "Customer", A.CALCULATED,
           "Orders / distinct customers who placed an order in the period (customer_unique_id).", "customers, orders",
           "Close to 1.0 in this dataset."),
    Metric("Customer Churn Proxy", "Customer", A.PROXY,
           "The mirror image of repeat purchase: customers with no further order within 180 days.",
           "customers, orders: order_purchase_timestamp",
           "Withheld: about 97% of customers buy once, so a churn figure would be about 97% for a marketplace that is not subscription-based. "
           "It would alarm without informing. Use the repeat purchase rate."),
    Metric("Review Score", "Customer", A.MEASURABLE,
           "Mean review_score of delivered orders, one score per order (mean of that order's reviews).",
           "reviews: review_score, order_id",
           "99.2% of orders have a review row and scores are never missing, but answering is voluntary. Some orders have several reviews; they are collapsed per order."),
    Metric("Customer Satisfaction Distribution", "Customer", A.MEASURABLE,
           "Share of orders per score 1 to 5.", "reviews", "Same caveat: voluntary responses, one score per order."),
    # --- D. Operational -------------------------------------------------
    Metric("Average Delivery Time", "Operational", A.CALCULATED,
           "Mean days from order_purchase_timestamp to order_delivered_customer_date.",
           "orders: order_purchase_timestamp, order_delivered_customer_date",
           "Delivered orders with a delivery date only; a few delivered orders have none. The distribution is skewed, so the median and 90th percentile are shown too."),
    Metric("Delivery Time Distribution", "Operational", A.CALCULATED,
           "Median and 90th percentile of days from purchase to delivery, and the share of delivered orders by lateness band.",
           "orders: order_purchase_timestamp, order_delivered_customer_date, order_estimated_delivery_date",
           "Delivered orders with both dates only. Lateness is measured against the platform's estimate, not against an absolute standard."),
    Metric("Orders Delivered More Than 3 Days Late", "Operational", A.CALCULATED,
           "Share of delivered orders delivered more than 3 days after the estimated date.",
           "orders: order_delivered_customer_date, order_estimated_delivery_date",
           "The 3-day line is a reporting choice: review scores fall steeply beyond it, but it is not a measured threshold."),
    Metric("On-Time / Late Delivery Rate", "Operational", A.CALCULATED,
           "On time: delivered_customer_date <= estimated_delivery_date.",
           "orders: order_delivered_customer_date, order_estimated_delivery_date",
           "The estimate is set by the platform at purchase, so lateness measures promise-keeping, not absolute speed."),
    Metric("Estimated vs Actual Delivery Difference", "Operational", A.CALCULATED,
           "Days between estimated and actual delivery.", "orders", "Delivered orders only."),
    Metric("Seller Fulfillment Performance", "Operational", A.PROXY,
           "Share of items handed to the carrier by shipping_limit_date.",
           "order_items: shipping_limit_date; orders: order_delivered_carrier_date",
           "Proxy: no seller processing times or operating data."),
    Metric("Cancellation Distribution", "Operational", A.CALCULATED,
           "Canceled orders by month, category, seller or state.", "orders, order_items, customers",
           "Counts only: the data holds no cancellation reason or initiator."),
    # --- E. Predictive --------------------------------------------------
    Metric("Expected Sales / Order Demand", "Predictive", A.ASSUMPTION,
           "Forecast of GMV or orders.", "orders, order_items",
           "Only about 20 usable months. Forecasts need a validated model (Phase 10) and must be shown as model-based."),
    Metric("Delivery Delay / Cancellation Risk", "Predictive", A.ASSUMPTION,
           "Order-level probability from a classifier.", "orders, order_items, customers, sellers",
           "Needs time-aware validation and leakage control; some features (e.g. delivery dates) exist only after the event."),
    Metric("Repeat Purchase Prediction", "Predictive", A.ASSUMPTION,
           "Probability a customer orders again.", "customers, orders, reviews",
           "About 3% positive rate with right-censoring: likely weak. Feasibility to be tested before any claim."),
    Metric("Seller Performance Forecast", "Predictive", A.ASSUMPTION,
           "Forecast of seller GMV or delivery performance.", "order_items, orders",
           "The median seller has 6 orders and about 59% have fewer than 10: too little history for per-seller models."),
    # --- Not available in the data -------------------------------------
    Metric("Marketing Expenditure", "Not in data", A.UNAVAILABLE, "-", "none", "Not recorded. Must not be estimated."),
    Metric("Cost of Goods Sold / Net Profit", "Not in data", A.UNAVAILABLE, "-", "none", "No cost or margin fields."),
    Metric("Inventory Quantities", "Not in data", A.UNAVAILABLE, "-", "none", "No stock data."),
    Metric("Historical Discount Interventions", "Not in data", A.UNAVAILABLE, "-", "none",
           "Prices are final prices; no discount or promotion records. Discount effects can only be simulated from stated assumptions."),
    Metric("Seller Operating Costs", "Not in data", A.UNAVAILABLE, "-", "none", "Not recorded."),
    Metric("Customer Acquisition Cost / Lifetime Value", "Not in data", A.UNAVAILABLE, "-", "none",
           "No acquisition spend; lifetime value needs margin data and a longer horizon."),
]

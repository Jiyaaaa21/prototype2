"""
Builds the Business Performance payload from PerformanceEngine. Numbers come from the engine;
each KPI's availability label, definition and limitation come from the metric catalogue; the
summary sentences are assembled here from those numbers. No calculation happens in this module.
"""
from __future__ import annotations

from datetime import datetime, timezone

from src.api.overview import API_VERSION, clean
from src.api.plain import KPI_PLAIN, guide
from src.api.schemas import Performance
from src.data_governance.metrics_catalog import METRICS
from src.kpi.engine import EVIDENCE, FORMULA_VERSION
from src.kpi.performance import PERFORMANCE_VERSION, PerformanceEngine

CATALOG = {m.name: m for m in METRICS}


def _catalog(name: str):
    return CATALOG[name]            # a missing entry fails the build rather than shipping an unlabelled KPI


def _ratio(v): return "n/a" if v is None else f"{v * 100:.1f}%"
def _money(v): return "n/a" if v is None else f"R$ {v:,.2f}"
def _number(v): return "n/a" if v is None else f"{v:.2f}"
def _days(v): return "n/a" if v is None else f"{v:.1f} days"


def _kpi(key: str, name: str, value, text: str, catalog_name: str, sample: int) -> dict:
    m = _catalog(catalog_name)
    return {"key": key, "name": name, "value": value, "value_text": text, "availability": m.availability.value,
            "definition": m.definition, "limitation": m.limitation, "sample_size": sample, "evidence": EVIDENCE, "plain": KPI_PLAIN[key]}


def build_performance_payload(data: dict, fingerprint: str) -> dict:
    """data: the dict returned by src.data_pipeline.load_datasets()."""
    out = PerformanceEngine(data["orders"], data["items"], data["reviews"], data["customers"], data["products"],
                            data["translation"], data["payments"]).compute()
    cust, sc_, oo = out["customers"], out["sales_customers"], out["orders_operations"]
    cat, sel = sc_["category"], sc_["sellers"]
    dl, lt, pay = oo["delivery"], oo["sellers"], oo["payments"]
    rep = sc_["repeat_180"]

    sales_kpis = [
        _kpi("repeat_180", "Repeat purchase within 180 days", rep["rate"], _ratio(rep["rate"]), "Repeat Purchase Rate", rep["cohort_size"]),
        _kpi("sales_per_customer", "Net sales per customer", cust["sales_per_customer"], _money(cust["sales_per_customer"]),
             "Revenue per Customer", cust["buying_customers"]),
        _kpi("orders_per_customer", "Orders per customer", cust["orders_per_customer"], _number(cust["orders_per_customer"]),
             "Customer Purchase Frequency", cust["count"]),
    ]
    ops_kpis = [
        _kpi("delivery_mean", "Delivery time (average)", dl["mean_days"], _days(dl["mean_days"]), "Average Delivery Time", dl["n"]),
        _kpi("delivery_median", "Delivery time (median)", dl["median_days"], _days(dl["median_days"]), "Delivery Time Distribution", dl["n"]),
        _kpi("delivery_p90", "Delivery time (90th percentile)", dl["p90_days"], _days(dl["p90_days"]), "Delivery Time Distribution", dl["n"]),
        _kpi("late_3d", f"Delivered more than {dl['late_days']:.0f} days late", dl["late_3d_share"], _ratio(dl["late_3d_share"]),
             "Orders Delivered More Than 3 Days Late", dl["n"]),
        _kpi("freight_ratio", "Freight relative to item value", oo["freight_ratio"], _ratio(oo["freight_ratio"]),
             "Freight-to-Order-Value Ratio", cust["orders"]),
    ]
    cat_m, sel_m, pay_m = _catalog("Product Category Contribution"), _catalog("Seller-wise Sales Contribution"), _catalog("Payment Method Mix")
    card = pay["methods"][0] if pay["methods"] else None
    payload = {
        "meta": {"api_version": API_VERSION, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "window": out["window"], "formula_versions": {"kpi": FORMULA_VERSION, "performance": PERFORMANCE_VERSION},
                 "dataset_fingerprint": fingerprint},
        "sales_customers": {
            "kpis": sales_kpis,
            "category": {**cat, "availability": cat_m.availability.value, "limitation": cat_m.limitation,
                         "summary": (f"The 5 largest of {cat['named_categories']} named categories account for {_ratio(cat['top5_share'])} of sales; "
                                     f"{_ratio(cat['uncategorised_share'])} of sales have no category.")},
            "sellers": {**sel, "availability": sel_m.availability.value, "limitation": sel_m.limitation,
                        "summary": (f"{sel['count']:,} sellers sold in the period. The top {sel['top_fraction'] * 100:.0f}% "
                                    f"({sel['top_fraction_sellers']:,} sellers) account for {_ratio(sel['top_fraction_share'])} of sales; "
                                    f"the largest single seller accounts for {_ratio(sel['largest_share'])}.")},
            "monthly": sc_["monthly"],
        },
        "orders_operations": {
            "kpis": ops_kpis, "status": oo["status"],
            "delivery": {k: dl[k] for k in ("n", "late_days", "buckets", "monthly")},
            "sellers": {**lt, "summary": (
                f"Among {lt['eligible']:,} sellers with at least {lt['min_orders']} delivered orders, the median seller delivered "
                f"{_ratio(lt['median_late_rate'])} of them more than {lt['late_days']:.0f} days late; the worst 10% were at "
                f"{_ratio(lt['p90_late_rate'])} or more.")},
            "payments": {**pay, "availability": pay_m.availability.value, "limitation": pay_m.limitation,
                         "summary": ((f"{card['type'].replace('_', ' ').capitalize()} accounts for {_ratio(card['share'])} of payment value"
                                      + (f"; card payments average {pay['avg_card_installments']:.1f} installments." if pay["avg_card_installments"] is not None else "."))
                                     if card else "No payments in the period.")},
        },
    }
    payload["guide"] = guide("performance")
    payload = clean(payload)
    Performance.model_validate(payload)      # the contract is checked before anything is cached or served
    return payload

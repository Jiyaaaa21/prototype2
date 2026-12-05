"""
Builds the Business Components payload by regrouping what the other engines already produce:
KPIs from the Overview and Performance payloads, issues from the Overview insights, relationships
from the KPI dependency graph, and "not measured" items from the metric catalogue. No new statistic
is calculated here and no per-component health score is invented.
"""
from __future__ import annotations

from datetime import datetime, timezone

from src.analysis.dependency import NODES, DependencyGraph, build_edges
from src.analysis.drivers import build_order_frame
from src.analysis.ranking import compute_effects
from src.api.overview import API_VERSION, DRIVERS_VERSION, N_BOOT, build_overview_payload, clean
from src.api.performance import _kpi, build_performance_payload
from src.api.plain import EXPLAIN, guide
from src.api.schemas import Components
from src.data_governance.metrics_catalog import METRICS
from src.kpi.engine import FORMULA_VERSION
from src.kpi.performance import PERFORMANCE_VERSION

CATALOG = {m.name: m for m in METRICS}

# component display name -> (key, what it covers)
COMPONENTS = {
    "Customer Management": ("customer", "Who buys, how often, and whether they come back."),
    "Product Management": ("product", "What is sold and how sales are spread across product categories."),
    "Seller Management": ("seller", "Who fulfils orders and how concentrated sales are among sellers."),
    "Order & Sales Management": ("order_sales", "Order volume, order value and sales, including canceled orders."),
    "Payment & Revenue Management": ("payment_revenue", "How customers pay and what freight adds to the order."),
    "Delivery & Customer Experience": ("delivery_experience", "How fast and how reliably orders arrive, and how customers rate them."),
}

# Overview KPI key -> (component, catalogue entry used for its availability label)
OVERVIEW_KPIS = {
    "gmv": ("Order & Sales Management", "Gross Merchandise Value (GMV)"),
    "orders": ("Order & Sales Management", "Total Orders"),
    "aov": ("Order & Sales Management", "Average Order Value (AOV)"),
    "cancellation_rate": ("Order & Sales Management", "Cancellation Rate"),
    "on_time_rate": ("Delivery & Customer Experience", "On-Time / Late Delivery Rate"),
    "satisfaction": ("Delivery & Customer Experience", "Review Score"),
}
# Performance KPI key -> component
PERFORMANCE_KPIS = {
    "repeat_180": "Customer Management", "sales_per_customer": "Customer Management", "orders_per_customer": "Customer Management",
    "delivery_mean": "Delivery & Customer Experience", "delivery_median": "Delivery & Customer Experience",
    "delivery_p90": "Delivery & Customer Experience", "late_3d": "Delivery & Customer Experience",
    "freight_ratio": "Payment & Revenue Management",
}
# What the catalogue says cannot be measured, per component (names must exist in the catalogue)
NOT_MEASURED = {
    "Customer Management": ["Customer Churn Proxy", "Customer Acquisition Cost / Lifetime Value"],
    "Product Management": ["Historical Discount Interventions", "Inventory Quantities", "Cost of Goods Sold / Net Profit"],
    "Seller Management": ["Seller Operating Costs"],
    "Order & Sales Management": ["Marketing Expenditure"],
    "Payment & Revenue Management": ["Contribution Margin", "Cost of Goods Sold / Net Profit"],
    "Delivery & Customer Experience": [],
}
KIND_LABEL = {"identity": "Identity (true by definition)", "association": "Association in observed history",
              "association_ns": "No measurable effect", "assumption": "Assumption", "untestable": "Not testable with this data"}
NOTE = ("Relationships are associations seen in past data, not proven causes. Components have no health score because "
        "no validated rule exists for one; each component shows its measured KPIs and the issues found for it.")


# Strongest evidence first: when two parts are joined by several links, the map draws the strongest.
KIND_STRENGTH = ["identity", "association", "untestable", "assumption", "association_ns"]
ATTENTION_KINDS = {"deteriorating", "attention"}


def _join(names: list[str]) -> str:
    """'A', 'A and B', 'A, B and C'."""
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _map(components: list[dict], relationships: list[dict]) -> dict:
    keys = {c["name"]: c["key"] for c in components}
    nodes = []
    for c in components:
        n = len(c["issues"])
        nodes.append({"key": c["key"], "name": c["name"], "note": "No issue found" if n == 0 else f"{n} issue{'s' if n != 1 else ''} found",
                      "attention": any(i["kind"] in ATTENTION_KINDS for i in c["issues"])})
    edges = []
    for r in relationships:
        kind = min((l["kind"] for l in r["links"]), key=KIND_STRENGTH.index)
        edges.append({"source": keys[r["from_component"]], "target": keys[r["to_component"]], "kind": kind,
                      "kind_label": KIND_LABEL[kind], "count": len(r["links"])})
    used = [k for k in KIND_STRENGTH if any(e["kind"] == k for e in edges)]
    legend = [{"kind": k, "label": KIND_LABEL[k], "meaning": EXPLAIN[KIND_LABEL[k]]} for k in used]
    degree = {n["key"]: sum(1 for e in edges if n["key"] in (e["source"], e["target"])) for n in nodes}
    top = max(degree.values()) if degree else 0
    busiest = [n["name"] for n in nodes if degree[n["key"]] == top and top > 0]
    alone = [n["name"] for n in nodes if degree[n["key"]] == 0]
    caption = ("Each arrow points from the part that influences to the part that is influenced. "
               "When two parts are joined by several links, the arrow shows the strongest one.")
    if busiest:
        caption += f" {_join(busiest)} {'is' if len(busiest) == 1 else 'are'} joined to the most other parts ({top})."
    if len(alone) == len(nodes):
        caption += " No part has a measured link to another part."
    elif alone:
        caption += f" {_join(alone)} {'has' if len(alone) == 1 else 'have'} no measured link to another part."
    return {"nodes": nodes, "edges": edges, "legend": legend, "caption": caption}


def _fmt_ratio(v): return f"{v * 100:.1f}%"


def _from_perf(k: dict) -> dict:
    return {**{f: k[f] for f in ("key", "name", "value_text", "availability", "definition", "limitation", "evidence", "sample_size", "plain")},
            "change_text": None, "direction": None}


def _from_overview(k: dict, availability: str) -> dict:
    c = k["vs_previous"]
    return {**{f: k[f] for f in ("key", "name", "value_text", "definition", "limitation", "evidence", "sample_size", "plain")},
            "availability": availability,
            "change_text": c["change_text"] if c["valid"] else None, "direction": c["direction"] if c["valid"] else None}


def _derived(key: str, name: str, value: float, catalog_name: str, sample: int, text: str) -> dict:
    return _from_perf(_kpi(key, name, value, text, catalog_name, sample))


def assemble(overview: dict, performance: dict, graph: dict, fingerprint: str) -> dict:
    """Pure regrouping of already-built payloads; kept separate from the engines so it can be tested exactly."""
    buckets: dict[str, list[dict]] = {name: [] for name in COMPONENTS}
    for k in overview["kpis"]:
        comp, cat = OVERVIEW_KPIS[k["key"]]
        buckets[comp].append(_from_overview(k, CATALOG[cat].availability.value))
    perf_kpis = performance["sales_customers"]["kpis"] + performance["orders_operations"]["kpis"]
    for k in perf_kpis:
        buckets[PERFORMANCE_KPIS[k["key"]]].append(_from_perf(k))

    sc_, oo = performance["sales_customers"], performance["orders_operations"]
    cat, sel, pay = sc_["category"], sc_["sellers"], oo["payments"]
    buckets["Product Management"] += [
        _derived("top5_category_share", "Top 5 categories' share of sales", cat["top5_share"], "Product Category Contribution",
                 cat["named_categories"], _fmt_ratio(cat["top5_share"])),
        _derived("uncategorised_share", "Sales with no product category", cat["uncategorised_share"], "Product Category Contribution",
                 cat["named_categories"], _fmt_ratio(cat["uncategorised_share"])),
    ]
    buckets["Seller Management"] += [
        _derived("largest_seller_share", "Largest seller's share of sales", sel["largest_share"], "Seller-wise Sales Contribution",
                 sel["count"], _fmt_ratio(sel["largest_share"])),
        _derived("top_seller_group_share", f"Top {sel['top_fraction'] * 100:.0f}% of sellers' share of sales", sel["top_fraction_share"],
                 "Seller-wise Sales Contribution", sel["count"], _fmt_ratio(sel["top_fraction_share"])),
    ]
    late = oo["sellers"]
    if late["median_late_rate"] is not None:
        buckets["Seller Management"].append(
            _derived("seller_late_median", f"Median seller's orders delivered more than {late['late_days']:.0f} days late",
                     late["median_late_rate"], "Orders Delivered More Than 3 Days Late", late["eligible"], _fmt_ratio(late["median_late_rate"])))
    if pay["methods"]:
        top = pay["methods"][0]
        buckets["Payment & Revenue Management"].append(
            _derived("top_payment_share", f"Share of payment value by {top['type'].replace('_', ' ')}", top["share"],
                     "Payment Method Mix", pay["orders_with_payment"], _fmt_ratio(top["share"])))

    nodes = graph["nodes"]
    pairs: dict[tuple[str, str], list[dict]] = {}
    influences: dict[str, set] = {n: set() for n in COMPONENTS}
    influenced_by: dict[str, set] = {n: set() for n in COMPONENTS}
    for e in graph["edges"]:
        a, b = nodes[e["cause"]]["component"], nodes[e["effect"]]["component"]
        if a == b:
            continue
        pairs.setdefault((a, b), []).append({
            "cause": nodes[e["cause"]]["label"], "effect": nodes[e["effect"]]["label"], "kind": e["kind"],
            "kind_label": KIND_LABEL[e["kind"]],
            "direction": {1: "positive", -1: "negative", 0: "none"}[e["sign"]], "evidence": e["evidence"], "summary": e["summary"]})
        influences[a].add(b)
        influenced_by[b].add(a)

    components = []
    for name, (key, covers) in COMPONENTS.items():
        issues = [{f: i[f] for f in ("id", "kind", "title", "happened", "evidence")}
                  for i in overview["assessment"]["insights"] if i["component"] == name]
        components.append({
            "key": key, "name": name, "covers": covers, "kpis": buckets[name],
            "not_measured": [{"name": n, "availability": CATALOG[n].availability.value, "limitation": CATALOG[n].limitation}
                             for n in NOT_MEASURED[name]],
            "issues": issues, "influences": sorted(influences[name]), "influenced_by": sorted(influenced_by[name])})
    order = list(COMPONENTS)
    relationships = [{"from_component": a, "to_component": b, "links": links}
                     for (a, b), links in sorted(pairs.items(), key=lambda kv: (order.index(kv[0][0]), order.index(kv[0][1])))]
    return {
        "meta": {"api_version": API_VERSION, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "window": overview["meta"]["window"],
                 "formula_versions": {"kpi": FORMULA_VERSION, "performance": PERFORMANCE_VERSION, "drivers": DRIVERS_VERSION},
                 "dataset_fingerprint": fingerprint},
        "components": components, "relationships": relationships, "map": _map(components, relationships), "note": NOTE, "guide": guide("components")}


def build_components_payload(data: dict, fingerprint: str) -> dict:
    """data: the dict returned by src.data_pipeline.load_datasets()."""
    from src.analysis.ranking import analyse
    overview = build_overview_payload(data, fingerprint)
    performance = build_performance_payload(data, fingerprint)
    frame = build_order_frame(data["orders"], data["items"], data["reviews"], data["customers"])
    graph = analyse(frame, data["items"], n_boot=N_BOOT,
                    provenance={"analysis_version": DRIVERS_VERSION, "bootstrap_resamples": N_BOOT, "seed": 11})["dependency"]
    payload = clean(assemble(overview, performance, graph, fingerprint))
    Components.model_validate(payload)
    return payload

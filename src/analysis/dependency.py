"""
KPI dependency graph. Every edge carries an evidence class; nothing is drawn
without one. Indirect paths are rated by their weakest link, so a chain such as
delivery -> satisfaction -> repeat purchase -> sales is reported as unsupported
when any link is not distinguishable from zero.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import pandas as pd

# strength: higher = stronger evidence
STRENGTH = {"identity": 4, "association": 3, "association_ns": 2, "assumption": 1, "untestable": 0}

NODES = {
    # key: (label, role, controllable, component)
    "late_days": ("Late delivery", "leading", "partly", "Delivery & Customer Experience"),
    "delivery_days": ("Delivery time", "leading", "partly", "Delivery & Customer Experience"),
    "freight_ratio": ("Freight cost relative to price", "leading", "yes", "Payment & Revenue Management"),
    "order_value": ("Order value", "leading", "partly", "Order & Sales Management"),
    "n_items": ("Items per order", "leading", "no", "Order & Sales Management"),
    "seller_late_rate": ("Seller late-delivery rate", "leading", "partly", "Seller Management"),
    "seller_score": ("Seller average review score", "lagging", "no", "Seller Management"),
    "satisfaction": ("Customer satisfaction", "lagging", "no", "Delivery & Customer Experience"),
    "repeat_purchase": ("Repeat purchase", "lagging", "no", "Customer Management"),
    "new_customer_orders": ("First-time-customer orders", "driver", "no", "Customer Management"),
    "repeat_orders": ("Repeat-customer orders", "driver", "no", "Customer Management"),
    "orders": ("Order volume", "driver", "no", "Order & Sales Management"),
    "completion": ("Order completion (not canceled)", "driver", "partly", "Order & Sales Management"),
    "aov": ("Average order value", "driver", "partly", "Order & Sales Management"),
    "net_gmv": ("Net sales (GMV)", "outcome", "no", "Order & Sales Management"),
    "price": ("Product prices", "driver", "yes", "Product Management"),
    "discount": ("Discounts", "driver", "yes", "Product Management"),
}


@dataclass
class Edge:
    cause: str
    effect: str
    kind: str                 # identity | association | association_ns | assumption | untestable
    sign: int                 # +1, -1, 0 (none measured)
    evidence: str
    summary: str
    effect_id: str | None = None

    @property
    def strength(self) -> int:
        return STRENGTH[self.kind]


def _sign(x: float | None) -> int:
    return 0 if x is None or abs(x) < 1e-12 else (1 if x > 0 else -1)


def build_edges(results: dict) -> list[Edge]:
    eff = {e.id: e for e in results["effects"]}
    edges: list[Edge] = []

    def assoc(cause, effect, eid, text):
        e = eff[eid]
        kind = "association" if e.distinguishable else "association_ns"
        edges.append(Edge(cause, effect, kind, _sign(e.estimate) if e.distinguishable else 0,
                          e.evidence, text.format(est=e.estimate, lo=e.ci_low, hi=e.ci_high, n=e.n), eid))

    sat_txt = "Standardised effect {est:+.3f} (95% interval {lo:+.3f} to {hi:+.3f}), n={n:,}"
    assoc("late_days", "satisfaction", "sat_late_days", sat_txt)
    assoc("delivery_days", "satisfaction", "sat_delivery_days", sat_txt)
    assoc("freight_ratio", "satisfaction", "sat_freight_ratio", sat_txt)
    assoc("order_value", "satisfaction", "sat_log_price", sat_txt)
    assoc("n_items", "satisfaction", "sat_n_items", sat_txt)
    assoc("seller_late_rate", "seller_score", "seller_late_vs_score",
          "Spearman rho {est:+.2f} (95% interval {lo:+.2f} to {hi:+.2f}) across {n} sellers")
    rep_txt = "Repeat-rate difference {est:+.2%} (95% interval {lo:+.2%} to {hi:+.2%}), n={n:,}"
    assoc("satisfaction", "repeat_purchase", "repeat_low_vs_high_score", rep_txt)
    assoc("late_days", "repeat_purchase", "repeat_late_vs_on_time", rep_txt)

    for cause, eid in (("orders", "decomp_orders"), ("completion", "decomp_completion"), ("aov", "decomp_aov")):
        e = eff[eid]
        edges.append(Edge(cause, "net_gmv", "identity", 1, e.evidence,
                          f"Net GMV = Orders x Completion x AOV. Share of monthly movement {e.estimate:+.1%} "
                          f"(interval {e.ci_low:+.1%} to {e.ci_high:+.1%})", eid))
    for cause, eid in (("new_customer_orders", "split_new"), ("repeat_orders", "split_repeat")):
        if eid not in eff:          # split undefined when monthly orders do not vary
            continue
        e = eff[eid]
        edges.append(Edge(cause, "orders", "identity", 1, e.evidence,
                          f"Orders = first-time + repeat orders. Share of monthly movement {e.estimate:+.1%}", eid))
    edges.append(Edge("repeat_purchase", "repeat_orders", "identity", 1, "Empirically validated",
                      "Repeat orders are, by definition, orders from customers buying again."))
    edges.append(Edge("price", "orders", "untestable", 0, "Insufficient evidence",
                      "No price experiments or discount history in the data. The simulator uses a literature "
                      "elasticity, which is assumption-based."))
    edges.append(Edge("discount", "orders", "untestable", 0, "Insufficient evidence",
                      "No discount data. Effects can only be simulated from stated assumptions."))
    return edges


class DependencyGraph:
    def __init__(self, edges: list[Edge]) -> None:
        self.edges = edges

    def to_dict(self) -> dict:
        return {"nodes": {k: dict(zip(("label", "role", "controllable", "component"), v)) for k, v in NODES.items()},
                "edges": [{**asdict(e), "strength": e.strength} for e in self.edges]}

    def neighbours(self, key: str) -> list[str]:
        return sorted({e.effect for e in self.edges if e.cause == key} | {e.cause for e in self.edges if e.effect == key})

    def matrix(self) -> pd.DataFrame:
        m = pd.DataFrame("", index=list(NODES), columns=list(NODES))
        for e in self.edges:
            tag = {"identity": "identity", "untestable": "not testable", "assumption": "assumption",
                   "association_ns": "no measurable effect"}.get(e.kind)
            m.loc[e.cause, e.effect] = tag or ("association (+)" if e.sign > 0 else "association (-)")
        return m

    def component_matrix(self) -> pd.DataFrame:
        comps = sorted({v[3] for v in NODES.values()})
        m = pd.DataFrame(0, index=comps, columns=comps)
        for e in self.edges:
            a, b = NODES[e.cause][3], NODES[e.effect][3]
            if a != b:
                m.loc[a, b] += 1
        return m

    def indirect_paths(self, target: str = "net_gmv", max_len: int = 5) -> list[dict]:
        out = []

        def walk(node, path, edges):
            if node == target and edges:
                weakest = min(edges, key=lambda e: e.strength)
                out.append({"chain": path[:], "links": len(edges), "weakest_link": f"{weakest.cause} -> {weakest.effect}",
                            "weakest_kind": weakest.kind, "supported": weakest.strength >= STRENGTH["association"]})
                return
            if len(edges) >= max_len:
                return
            for e in self.edges:
                if e.cause == node and e.effect not in path:
                    walk(e.effect, path + [e.effect], edges + [e])

        for start in NODES:
            if start != target:
                walk(start, [start], [])
        return sorted(out, key=lambda p: (p["chain"][0], p["links"]))

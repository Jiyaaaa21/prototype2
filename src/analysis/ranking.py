"""
Top-KPI ranking. Two lenses are produced now; predictive importance (Phase 10)
and sensitivity to decisions (Phase 11) are deferred and reported as such.

Ranking rules (documented, no blended score):
  Lens "overall"      what moves net sales.
      Group 1: KPIs with an exact accounting contribution to net GMV, ordered by
               the size of their share of monthly movement.
      Group 2: KPIs whose link to sales rests on a statistical test (repeat
               purchase), ordered by the size of the measured difference.
      Group 1 ranks above group 2 because an exact contribution is stronger
      evidence than an estimated association.
  Lens "satisfaction" what moves customer satisfaction (review score), ordered by
      the absolute standardised effect from one regression.
Exactly five KPIs are always shown (decision D5, option B). A KPI whose 95%
interval includes zero is labelled "No measurable effect"; it is never hidden
and never given a higher level than the data supports.
Impact-level cut-offs are presentation thresholds, not statistical tests.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

from src.analysis.dependency import NODES, DependencyGraph, build_edges
from src.analysis.drivers import compute_effects

SHARE_HIGH, SHARE_MEDIUM = 0.50, 0.10      # lens "overall": share of monthly movement
STD_HIGH, STD_MEDIUM = 0.15, 0.05          # lens "satisfaction": |standardised effect|
NO_EFFECT = "No measurable effect"


@dataclass
class RankedKPI:
    rank: int
    key: str
    name: str
    current_value: str
    impact_level: str
    direction: str
    explanation: str
    affected_components: list[str]
    related_kpis: list[str]
    recommended_action: str
    evidence: str
    measure: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)



def _share(x: float) -> str:
    """A share of movement in words a reader can take at face value: above 95% (estimates can pass 100% when the
    other factors partly offset each other) it is "nearly all"."""
    return "nearly all" if x >= 0.95 else f"{x:.0%}"

def _level(est: float, lo: float, hi: float, high: float, medium: float) -> str:
    if lo <= 0 <= hi:
        return NO_EFFECT
    a = abs(est)
    return "High" if a >= high else "Medium" if a >= medium else "Low"


def _related(graph: DependencyGraph, key: str) -> list[str]:
    return [NODES[k][0] for k in graph.neighbours(key) if k in NODES]


def _components(graph: DependencyGraph, key: str) -> list[str]:
    comps = [NODES[key][3]] + [NODES[k][3] for k in graph.neighbours(key) if k in NODES]
    return list(dict.fromkeys(comps))


def _word(sign: int, up: str, down: str) -> str:
    return up if sign > 0 else down


def rank_top_kpis(results: dict, graph: DependencyGraph) -> dict:
    eff = {e.id: e for e in results["effects"]}
    dec, sat, rep, sel = results["decomposition"], results["satisfaction"], results["repeat"], results["seller"]
    f = dec["facts"]
    buckets = {b["bucket"]: b for b in sat["buckets"]}
    sf = sat["facts"]

    # ---------------- lens 1: overall (what moves net sales)
    g1 = []
    texts1 = {
        "orders": ("Order volume", f"{f['orders']:,} orders",
                   lambda e: (f"Order volume accounts for {_share(e.estimate)} of month-to-month movement in net sales. "
                              + (f"{dec['orders_split']['new']['share']:.0%} of the movement in orders comes from "
                                 f"first-time customers; " if dec["orders_split"] else "")
                              + f"repeat customers place only {f['repeat_order_share']:.1%} of orders."),
                   "Sales follow order volume, and nearly all of it is new-customer volume. This data cannot show which "
                   "marketing, pricing or discount action would raise it."),
        "aov": ("Average order value", f"R$ {f['aov']:,.2f}",
                lambda e: (f"Order value's share of month-to-month movement in net sales is {e.estimate:+.0%} "
                           f"(95% interval {e.ci_low:+.0%} to {e.ci_high:+.0%})"
                           + (", which cannot be told apart from zero." if e.ci_low <= 0 <= e.ci_high else ".")),
                "Order value explains little of how sales move; treat it as secondary."),
        "completion": ("Order completion", f"{f['completion']:.1%} of orders kept",
                       lambda e: (f"Canceled or unavailable orders hold {f['canceled_unavailable_gmv_share']:.1%} of sales value. "
                                  f"Order completion's share of monthly movement in net sales is {e.estimate:+.0%} "
                                  f"(95% interval {e.ci_low:+.0%} to {e.ci_high:+.0%})"
                                  + (", which cannot be told apart from zero." if e.ci_low <= 0 <= e.ci_high else ".")),
                       "Cancellations are a small part of sales value. Reduce them where it is cheap, but this is not a large lever."),
    }
    for k, (name, cur, expl, act) in texts1.items():
        e = eff[f"decomp_{k}"]
        g1.append((abs(e.estimate), RankedKPI(
            0, k, name, cur, _level(e.estimate, e.ci_low, e.ci_high, SHARE_HIGH, SHARE_MEDIUM),
            "No measurable direction" if _level(e.estimate, e.ci_low, e.ci_high, SHARE_HIGH, SHARE_MEDIUM) == NO_EFFECT
            else f"{_word(1 if e.estimate > 0 else -1, 'Moves with', 'Moves against')} net sales (exact identity)",
            expl(e), _components(graph, k), _related(graph, k), act, e.evidence,
            {"quantity": "share of month-to-month variance in net GMV", "estimate": e.estimate,
             "ci": [e.ci_low, e.ci_high], "n": e.n})))
    g2 = []
    node_of = {"on_time_rate": "late_days"}   # graph node used for related KPIs / components
    texts2 = {
        "late_vs_on_time": ("on_time_rate", "On-time delivery", f"{1 - sf['share_late']:.1%} of orders on time",
                            "Late first deliveries are followed by repeat purchase within 180 days at {a:.2%} against {b:.2%} for on-time ones",
                            "No effect of late delivery on repeat purchase was detected. Keep delivery performance for its effect on "
                            "satisfaction, not for an expected effect on sales."),
        "low_vs_high_score": ("satisfaction", "Customer satisfaction", f"{sf['avg_score']:.2f} / 5",
                              "Customers whose first order scored 2 or less repeat within 180 days at {a:.2%}, against {b:.2%} for those scoring 4 or more",
                              "Review scores did not predict repeat purchase, so higher scores alone should not be expected to lift sales."),
    }
    for rk, (k, name, cur, base, act) in texts2.items():
        e, v = eff[f"repeat_{rk}"], rep[rk]
        level = _level(e.estimate, e.ci_low, e.ci_high, 1.0, 1.0)   # sales effect: only "none" vs "some" is claimed
        level = NO_EFFECT if level == NO_EFFECT else "Low"
        g2.append((abs(e.estimate), RankedKPI(
            0, k, name, cur, level,
            "No measurable direction" if level == NO_EFFECT else f"{_word(e.estimate, 'Higher', 'Lower')} repeat purchase",
            base.format(a=v["rate_a"], b=v["rate_b"]) + f" (difference {e.estimate * 100:+.2f} points, interval {e.ci_low * 100:+.2f} to {e.ci_high * 100:+.2f} points). "
            "This is an association in observed data, not a proven cause.",
            _components(graph, node_of.get(k, k)), _related(graph, node_of.get(k, k)), act, e.evidence,
            {"quantity": "difference in 180-day repeat rate", "estimate": e.estimate, "ci": [e.ci_low, e.ci_high], "n": e.n})))
    overall = [r for _, r in sorted(g1, key=lambda t: -t[0])] + [r for _, r in sorted(g2, key=lambda t: -t[0])]

    # ---------------- lens 2: what moves satisfaction
    names2 = {
        "delivery_days": ("Delivery time", f"{sf['avg_delivery_days']:.1f} days on average"),
        "n_items": ("Items per order", f"{sf['avg_items']:.2f} items on average"),
        "late_days": ("Late delivery", f"{sf['share_late']:.1%} of delivered orders late"),
        "freight_ratio": ("Freight relative to price", f"{sf['freight_to_price']:.1%} of item value"),
        "log_price": ("Order value", f"R$ {f['aov']:,.2f} average"),
    }
    o2 = []
    late = {b: buckets[b] for b in buckets}
    actions = {
        "delivery_days": "Shortening delivery time shows the largest association with satisfaction. Avoiding deliveries "
                         f"more than 3 days past the estimate matters most: average scores are {late['3-7 days late']['mean_score']:.1f} "
                         f"and {late['More than 7 days late']['mean_score']:.1f} for 3-7 and 7+ days late, against {late['On time']['mean_score']:.1f} on time.",
        "n_items": "Orders with more items score lower. Investigate whether they ship in parts or arrive late; this data does not say why.",
        "late_days": "Missing the delivery estimate is associated with lower scores, most strongly beyond 3 days late. "
                     "Its separate effect is smaller here because it overlaps with delivery time.",
        "freight_ratio": "The association is small and positive, probably reflecting what is in the order, not that higher freight pleases customers. Not an action lever.",
        "log_price": "The association is small. Not a priority lever for satisfaction.",
    }
    for o in sat["ols"]:
        k = o["name"]; name, cur = names2[k]
        sign = 1 if o["std_coef"] > 0 else -1
        node = {"log_price": "order_value"}.get(k, k)
        o2.append((abs(o["std_coef"]), RankedKPI(
            0, node, name, cur, _level(o["std_coef"], *o["std_ci"], STD_HIGH, STD_MEDIUM),
            "No measurable direction" if _level(o["std_coef"], *o["std_ci"], STD_HIGH, STD_MEDIUM) == NO_EFFECT
            else f"Higher {name.lower()} \u2192 {_word(sign, 'higher', 'lower')} satisfaction",
            f"One standard deviation more {name.lower()} goes with {o['std_coef']:+.2f} standard deviations of review score "
            f"(interval {o['std_ci'][0]:+.2f} to {o['std_ci'][1]:+.2f}), holding the other four factors fixed "
            f"(n={sat['n']:,}). Observational association; delivery time and lateness overlap "
            f"(correlation {sf['late_vs_delivery_days_corr']:.2f}), so their separate effects are hard to split.",
            _components(graph, node), _related(graph, node), actions[k], eff[f"sat_{k}"].evidence,
            {"quantity": "standardised effect on review score", "estimate": o["std_coef"], "ci": o["std_ci"], "n": sat["n"]})))
    satisfaction = [r for _, r in sorted(o2, key=lambda t: -t[0])]

    for lens in (overall, satisfaction):
        for i, r in enumerate(lens, start=1):
            r.rank = i
    assert len(overall) == 5 and len(satisfaction) == 5
    return {"overall": overall, "satisfaction": satisfaction,
            "deferred": {"predictive_importance": "Phase 10 (needs validated predictive models and SHAP)",
                         "sensitivity_to_decisions": "Phase 11 (needs the simulator and Sobol analysis)"}}


def headline(results: dict, ranking: dict) -> list[str]:
    """Short plain-language findings, assembled from computed numbers only (no generated text)."""
    dec, sat, rep = results["decomposition"], results["satisfaction"], results["repeat"]
    top_sales = ranking["overall"][0]
    top_sat = ranking["satisfaction"][0]
    buckets = {b["bucket"]: b for b in sat["buckets"]}
    out = []
    if top_sales.impact_level != NO_EFFECT:
        s = f"Sales movement follows {top_sales.name.lower()}: it accounts for {_share(top_sales.measure['estimate'])} of month-to-month movement."
        if top_sales.key == "orders" and dec["orders_split"]:
            s += f" {dec['orders_split']['new']['share']:.0%} of the movement in orders comes from first-time customers."
        out.append(s)
    else:
        out.append("No single KPI shows a measurable effect on sales movement in this data.")
    out.append(f"{top_sat.name} is the strongest measured driver of customer satisfaction. Orders delivered more than 7 days "
               f"late average {buckets['More than 7 days late']['mean_score']:.1f} out of 5, against "
               f"{buckets['On time']['mean_score']:.1f} for on-time orders.")
    v = rep["low_vs_high_score"]
    if v["distinguishable"]:
        out.append(f"Customers whose first order scored 2 or less repeat within {rep['follow_up_days']} days "
                   f"{abs(v['diff']) * 100:.1f} percentage points {'less' if v['diff'] < 0 else 'more'} often than those scoring 4 or more.")
    else:
        out.append("No link was found between review scores and repeat purchase, so higher satisfaction should not be expected "
                   "to lift sales on its own.")
    return out


def analyse(frame, items, window=None, n_boot: int = 2000, provenance: dict | None = None) -> dict:
    """Full Phase 5 output, JSON-ready."""
    results = compute_effects(frame, items, window, n_boot=n_boot)
    graph = DependencyGraph(build_edges(results))
    ranking = rank_top_kpis(results, graph)
    return {
        "provenance": provenance or {},
        "headline": headline(results, ranking),
        "rankings": {k: ([r.to_dict() for r in v] if isinstance(v, list) else v) for k, v in ranking.items()},
        "effects": [e.to_dict() for e in results["effects"]],
        "dependency": graph.to_dict(),
        "indirect_paths": graph.indirect_paths(),
        "details": {"decomposition": results["decomposition"], "satisfaction": results["satisfaction"],
                    "repeat": results["repeat"], "seller": results["seller"]},
    }

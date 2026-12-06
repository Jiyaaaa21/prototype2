"""
Insights and recommended actions, built by rules from computed numbers only.

Every number in a sentence comes from the KPI engine, the driver analysis or the
late-delivery summary. Benefits are never invented: where the data cannot quantify
one, the text says so. Action statuses follow the spec: Recommended, Recommended
with conditions, Requires further testing, Not recommended, Inconclusive due to
insufficient evidence.

Insight order: deteriorating, then attention (recovering or stable but below last
year), then improving, then structural; within a group by how many times the change
exceeds its threshold, then by the fixed KPI order.
Action order: by status (see ACTION_ORDER), then by the order below.
"""
from __future__ import annotations

from src.assessment.rules import KPI_ORDER, YOY_WATCH, assess_health, fmt_change, fmt_value

GROUP_ORDER = {"deteriorating": 0, "attention": 1, "improving": 2, "structural": 3}
ACTION_ORDER = ["Recommended", "Recommended with conditions", "Requires further testing",
                "Inconclusive due to insufficient evidence", "Not recommended"]
COMPONENT = {
    "gmv": "Order & Sales Management", "orders": "Order & Sales Management", "aov": "Order & Sales Management",
    "cancellation_rate": "Order & Sales Management", "on_time_rate": "Delivery & Customer Experience",
    "satisfaction": "Delivery & Customer Experience",
}
EV_OBSERVED, EV_MODEL, EV_NONE = "Empirically validated", "Model-based estimate", "Insufficient evidence"


def _facts(drivers: dict) -> dict:
    d = drivers["details"]
    dec, sat, rep = d["decomposition"], d["satisfaction"], d["repeat"]
    b = {x["bucket"]: x["mean_score"] for x in sat["buckets"]}
    aov_eff = next(e for e in drivers["effects"] if e["id"] == "decomp_aov")
    return {
        "orders_share": dec["factors"]["orders"]["share"],
        "new_share": dec["orders_split"]["new"]["share"] if dec["orders_split"] else None,
        "repeat_order_share": dec["facts"]["repeat_order_share"],
        "repeat_gmv_share": dec["facts"]["repeat_gmv_share"],
        "canceled_gmv_share": dec["facts"]["canceled_unavailable_gmv_share"],
        "aov_ci": [aov_eff["ci_low"], aov_eff["ci_high"]],
        "score_on_time": b["On time"], "score_3_7": b["3-7 days late"], "score_7plus": b["More than 7 days late"],
        "repeat": rep, "repeat_score_gap": rep["low_vs_high_score"],
    }


def _matters(key: str, f: dict) -> tuple[str, str]:
    """(sentence, evidence label of that sentence)."""
    if key in ("gmv", "orders"):
        share = "nearly all" if f["orders_share"] >= 0.95 else f"{f['orders_share']:.0%}"       # estimates can pass 100%
        s = f"Sales follow order volume, which accounts for {share} of month-to-month movement."
        if f["new_share"] is not None:
            s += f" {f['new_share']:.0%} of the movement in orders comes from first-time customers."
        return s, EV_OBSERVED
    if key == "aov":
        lo, hi = f["aov_ci"]
        s = "Order value explains little of how sales move"
        return (s + " (its share cannot be told apart from zero)." if lo <= 0 <= hi else s + "."), EV_OBSERVED
    if key == "cancellation_rate":
        return f"Canceled or unavailable orders hold {f['canceled_gmv_share']:.1%} of sales value.", EV_OBSERVED
    if key == "on_time_rate":
        return (f"Late deliveries are associated with lower review scores: {f['score_3_7']:.1f} out of 5 for 3-7 days late and "
                f"{f['score_7plus']:.1f} beyond 7 days, against {f['score_on_time']:.1f} on time."), EV_MODEL
    v = f["repeat_score_gap"]
    if v["distinguishable"]:
        return (f"Customers whose first order scored 2 or less repeat {abs(v['diff']) * 100:.1f} percentage points "
                f"{'less' if v['diff'] < 0 else 'more'} often than those scoring 4 or more."), EV_MODEL
    return "Review scores did not predict repeat purchase in this data, so satisfaction alone should not be expected to lift sales.", EV_MODEL


def _investigate(key: str, kind: str) -> str:
    if key in ("gmv", "orders"):
        return ("Check whether the movement is seasonal or tied to acquisition: this data holds one earlier year only, so compare "
                "first-time-customer orders by month.") if kind == "deteriorating" else \
               "Find what drove the increase so it can be repeated."
    if key == "aov":
        return "Check whether the mix of products or the number of items per order changed."
    if key == "cancellation_rate":
        return "Look at which product categories and sellers the extra canceled orders come from."
    if key == "on_time_rate":
        return ("Delivery is better than the previous 3 months but still below the same months last year; check whether the "
                "recovery holds." if kind == "attention" else
                "Find which sellers, regions or product types account for the late deliveries." if kind == "deteriorating" else
                "Find what changed (sellers, carriers, regions) so the improvement is kept.")
    return "Check whether the change follows delivery performance." if kind != "improving" else \
           "Find what changed so the improvement is kept."


def _happened(kpi, health_status: dict, lateness: dict | None) -> str:
    q, y = kpi.comparison, kpi.year_over_year
    s = (f"{kpi.name}: {fmt_value(kpi.unit, kpi.key, kpi.value)} over the reliable period. Latest 3 months: "
         f"{fmt_value(kpi.unit, kpi.key, q.current)}, {fmt_change(kpi.unit, health_status['qoq']['change'])} against the previous 3 "
         f"months ({fmt_value(kpi.unit, kpi.key, q.previous)})")
    if health_status["yoy"]["change"] is not None:
        s += f" and {fmt_change(kpi.unit, health_status['yoy']['change'])} against the same months last year"
    s += "."
    if kpi.key == "on_time_rate" and lateness and lateness["current"]["share"] is not None:
        s += (f" Orders delivered more than {lateness['late_days']:.0f} days late were {lateness['current']['share']:.1%} of deliveries "
              f"in the latest 3 months, against {lateness['previous']['share']:.1%} in the 3 before.")
    return s


def _below_last_year(key: str, y: dict) -> bool:
    """Same triggers as the health label: watched KPIs declining against last year, or sales below last year."""
    if key in YOY_WATCH:
        return y["status"] == "declining"
    return key == "gmv" and y["change"] is not None and y["change"] < 0


def _summary(kpi, q: dict) -> str:
    """One line for the card face: the measure and its change against the previous months, formatted like the longer text."""
    return f"{kpi.name} {fmt_change(kpi.unit, q['change'])} against the previous 3 months" if q["change"] is not None else kpi.name


def build_insights(kpis: dict, health: dict, drivers: dict, lateness: dict | None) -> list[dict]:
    f = _facts(drivers)
    out = []
    for i, key in enumerate(KPI_ORDER):
        st = health["statuses"][key]
        q, y = st["qoq"], st["yoy"]
        below = _below_last_year(key, y)
        y_mult = abs(y["change"]) / health["thresholds"][key]["limit"] if y["change"] is not None else 0
        if q["status"] == "declining":
            kind, mult = "deteriorating", q["multiple"]
        elif q["status"] == "improving":
            kind, mult = ("attention", y_mult) if below else ("improving", q["multiple"])
        elif q["status"] == "stable" and below:
            kind, mult = "attention", y_mult
        else:
            continue
        matters, matters_ev = _matters(key, f)
        out.append({"id": f"{key}_{kind}", "kind": kind, "kpi": key, "kpis": [key], "title": kpis[key].name,
                    "summary": _summary(kpis[key], q), "happened": _happened(kpis[key], st, lateness), "matters": matters,
                    "component": COMPONENT[key], "investigate": _investigate(key, kind),
                    "evidence": EV_OBSERVED, "matters_evidence": matters_ev, "_sort": (GROUP_ORDER[kind], -(mult or 0), i)})
    by_kpi = {r["kpi"]: r for r in out if r["kind"] != "structural"}
    if "gmv" in by_kpi and "orders" in by_kpi and by_kpi["gmv"]["kind"] == by_kpi["orders"]["kind"]:
        g, o = by_kpi["gmv"], by_kpi["orders"]
        g["id"], g["title"], g["kpis"] = f"sales_and_orders_{g['kind']}", "Sales and orders", ["gmv", "orders"]
        g["happened"] = g["happened"] + " " + o["happened"]
        g["summary"] = g["summary"] + "; " + o["summary"].replace(" against the previous 3 months", "")
        out.remove(o)
    out.append({"id": "first_time_dependence", "kind": "structural", "kpi": "orders", "kpis": ["orders"],
                "title": "Sales depend on first-time customers",
                "summary": f"Repeat customers place {f['repeat_order_share']:.1%} of orders",
                "happened": (f"Repeat customers place {f['repeat_order_share']:.1%} of orders and account for "
                             f"{f['repeat_gmv_share']:.1%} of sales value."),
                "matters": ("Order volume drives sales" + (f", and {f['new_share']:.0%} of the movement in orders comes from first-time "
                            "customers." if f["new_share"] is not None else ".")),
                "component": "Customer Management",
                "investigate": "Check how first-time customers are being acquired. This data has no channel, campaign or traffic information.",
                "evidence": EV_OBSERVED, "matters_evidence": EV_OBSERVED, "_sort": (GROUP_ORDER["structural"], 0, 99)})
    out.sort(key=lambda r: r["_sort"])
    for r in out:
        del r["_sort"]
    return out


def build_actions(kpis: dict, health: dict, drivers: dict, lateness: dict | None) -> list[dict]:
    f = _facts(drivers)
    actions = []

    if lateness and lateness["current"]["share"] is not None and lateness["current"]["share"] > 0:
        c, p, s = lateness["current"], lateness["previous"], lateness["sellers"]
        improving = p["share"] is not None and c["share"] < p["share"]
        reason = (f"{c['late']:,} orders ({c['share']:.1%} of deliveries) arrived more than {lateness['late_days']:.0f} days late in the "
                  f"latest 3 months, against {p['share']:.1%} in the previous 3.")
        if s["share_of_late_orders"] is not None:
            reason += (f" Late orders are spread widely: the {s['top_n']} sellers with the highest late rate (among {s['eligible']} with "
                       f"{s['min_orders']}+ orders) account for only {s['share_of_late_orders']:.1%} of all such orders in the reliable period.")
        actions.append({
            "id": "late_deliveries",
            "title": "Hold the delivery improvement and check for shared causes of the remaining late orders" if improving
                     else "Investigate why late deliveries are not falling",
            "status": "Recommended with conditions",
            "conditions": "The data shows how widespread lateness is, not why. Check shared causes (carriers, regions, product types) "
                          "before seller-specific measures, which would reach few late orders.",
            "reason": reason,
            "benefit": (f"Orders delivered 3-7 days late average {f['score_3_7']:.1f} out of 5 and those 7+ days late {f['score_7plus']:.1f}, "
                        f"against {f['score_on_time']:.1f} on time (an association in observed data). No effect on sales was measured."),
            "trade_off": "The cost and any side effects (for example on seller supply) are not measurable from this data.",
            "supporting": ["On-time delivery rate", "Customer satisfaction"], "evidence": EV_MODEL})

    q = kpis["orders"].comparison
    if health["statuses"]["orders"]["qoq"]["status"] == "declining":
        y = health["statuses"]["orders"]["yoy"]
        reason = (f"Orders are {fmt_change('count', health['statuses']['orders']['qoq']['change'])} against the previous 3 months "
                  f"({fmt_value('count', 'orders', q.previous)} to {fmt_value('count', 'orders', q.current)})")
        if y["change"] is not None:
            reason += f" but {fmt_change('count', y['change'])} against the same months last year"
        reason += "." + (f" {f['new_share']:.0%} of the movement in orders comes from first-time customers." if f["new_share"] is not None else "")
        actions.append({
            "id": "order_volume", "title": "Find out why order volume slipped", "status": "Inconclusive due to insufficient evidence",
            "conditions": "", "reason": reason,
            "benefit": "Cannot be quantified: the data has no traffic, campaign or price history that could explain the change.",
            "trade_off": "None assessed.", "supporting": ["Orders", "Total sales (GMV)"], "evidence": EV_NONE,
            "next_step": "Track first-time customers by month and add acquisition-channel data if it exists."})

    v = f["repeat_score_gap"]
    if not v["distinguishable"]:
        actions.append({
            "id": "satisfaction_as_sales_lever", "title": "Do not rely on review scores to lift sales", "status": "Not recommended",
            "conditions": "",
            "reason": (f"Customers whose first order scored 2 or less repeated within {f['repeat']['follow_up_days']} days at "
                       f"{v['rate_a']:.2%}, against {v['rate_b']:.2%} for those scoring 4 or more (difference {v['diff'] * 100:+.2f} points, "
                       f"95% interval {v['ci'][0] * 100:+.2f} to {v['ci'][1] * 100:+.2f} points)."),
            "benefit": "No sales benefit was measured.",
            "trade_off": "Review scores still reflect delivery experience, so this is not a reason to ignore them.",
            "supporting": ["Customer satisfaction"], "evidence": EV_MODEL})

    actions.append({
        "id": "price_and_discounts", "title": "Test price or discount changes before rolling them out", "status": "Requires further testing",
        "conditions": "", "reason": "The data holds no price experiments or discount records, so their effect on orders cannot be measured from history.",
        "benefit": "Cannot be quantified from history. The What-if page can explore it using a literature-based elasticity (an assumption-based simulation).",
        "trade_off": "Lower prices reduce value per order, and the demand response is uncertain.",
        "supporting": ["Average order value", "Orders"], "evidence": EV_NONE})

    actions.sort(key=lambda a: ACTION_ORDER.index(a["status"]))
    for i, a in enumerate(actions, start=1):
        a["priority"] = i
    return actions


def assess(kpis: dict, drivers: dict, lateness: dict | None, provenance: dict | None = None) -> dict:
    """Health label, insights and actions for the Overview. JSON-ready."""
    health = assess_health(kpis)
    return {"health": health, "insights": build_insights(kpis, health, drivers, lateness),
            "actions": build_actions(kpis, health, drivers, lateness), "lateness": lateness,
            "provenance": provenance or {}}

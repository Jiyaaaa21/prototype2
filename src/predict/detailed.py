"""
The detailed 6-month outlook at a twin clock month, from what was known then.

  * measures    - the four tracked KPIs plus order value, cancellations and low reviews on on-time orders; each projected
                  with the twin's own backtested method (src.twin.forward._ahead), with its likely range;
  * months      - per measure and month: expected, range, same month last year, change against last year, seasonal flag;
  * adjustment  - on a flagged November or December (Black Friday and the month after) the expected value follows last year's season (the scenario value) instead of
                  the tested method, and the range widens to cover both; the tested value is kept as "trend". Other
                  flagged months keep the tested value (one year of evidence, so it is labelled);
  * seasonal    - last year's change from the month before, less last year's average monthly drift (so a growth phase
                  is not read as a season). Flag: the month's expected value moved by that change falls outside its
                  likely range. Scenario: the expected path moved by last year's changes since 'now', added up (one
                  year of history, so a scenario, not a forecast);
  * behind      - orders split into first-time and repeat (the repeat share projected with the same method), and net
                  sales as orders x completed share x order value;
  * record      - method, whether it beats "same as last month" in the backtest, its average miss over the recent
                  backtests, and for the tracked KPIs the forecast record (actual inside the range) as of the clock month;
  * totals      - 6-month low, expected and high totals (low/high: every month at the edge of its range - extremes);
  * mix         - expected 6-month orders by top category and customer state if the last three months' mix holds (assumption).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.analysis import quality as qa
from src.analysis.drivers import build_order_frame
from src.predict.outlook import NAIVE, RECENT, outlook
from src.twin import feed
from src.twin.forward import HORIZON, NotEnoughHistory, _ahead, now_month
from src.twin.ledger import MIN_HISTORY, TRACKED, Tracked, _series, at, summarise

DETAILED_VERSION = "outlook-detail-1.1"
MORE = (
    Tracked("aov", "Order value", "BRL", 0, "relative"),
    Tracked("cancellation_rate", "Cancellations", "ratio", 0, "absolute"),
    Tracked("issue_rate", "Low reviews, on-time orders", "ratio", 1, "absolute"),
)
REPEAT = Tracked("repeat_share", "Repeat share of orders", "ratio", 0, "absolute")
METHOD_LABEL = {"last": "Same as last month", "avg3": "Average of last 3 months", "trend": "Recent trend"}
MIX_MONTHS = 3
MIX_TOP = 5
LOWER_IS_BETTER = {"cancellation_rate", "issue_rate"}
TOTALS = {"orders", "net_gmv"}
EVENT_MONTHS = {11, 12}       # Black Friday and the month after: the only months adjusted to last year's season


def adjust_label(month: str) -> str:
    mm = pd.Period(month, "M").month
    return "Black Friday" if mm == 11 else "After Black Friday"


def extra_series(known: dict, frame: pd.DataFrame) -> pd.DataFrame:
    """Monthly issue rate and repeat share from the data known at the clock month."""
    q = qa.quality_frame(known)
    on = q[~q["late"]].groupby("month")["low"].mean().rename("issue_rate")
    f = frame.assign(m=frame["month"].astype(str))
    rep = f.groupby("m")["order_idx"].apply(lambda s: float((s > 0).mean())).rename("repeat_share")
    return pd.concat([on, rep], axis=1).rename_axis("month").reset_index()


def _settled(t: Tracked, as_of: str) -> str:
    now = now_month(as_of)
    return now if pd.Period(as_of, "M") > pd.Period(now, "M") else str(pd.Period(now, "M") - t.settle)


def project(t: Tracked, view: pd.DataFrame, as_of: str):
    """(path over the HORIZON months after now, outlook used) - same rule as forward.baseline."""
    now = now_month(as_of)
    settled = _settled(t, as_of)
    months, values = _series(view, t.key, settled)
    if not months or months[-1] != settled:
        raise NotEnoughHistory(f"No settled {t.name.lower()} for {settled}.")
    gap = (pd.Period(now, "M") - pd.Period(settled, "M")).n
    p = _ahead(t, months, values, settled, HORIZON + gap)
    o = outlook(months, values, MIN_HISTORY)
    return (p.months[gap:], p.forecast[gap:], p.low[gap:], p.high[gap:], p.method), o, months, values


def _record(t: Tracked, o, track) -> dict:
    tests = o.tests[-RECENT:]
    if t.miss_kind == "relative":
        miss = float(np.mean([abs(x.forecasts[o.method] / x.actual - 1) for x in tests]))
    else:
        miss = float(np.mean([abs(x.forecasts[o.method] - x.actual) for x in tests]))
    out = {"method": o.method, "method_label": METHOD_LABEL[o.method], "beats_naive": o.status == "beats_naive",
           "avg_miss": miss, "miss_kind": t.miss_kind, "tests": len(tests), "in_range": None, "scored": None}
    if track is not None and track.recent:
        out.update(in_range=track.in_range, scored=track.recent)
    return out


def measure(t: Tracked, view: pd.DataFrame, as_of: str, track=None, group: str = "core") -> dict:
    (months, f, lo, hi, _), o, hist_m, hist_v = project(t, view, as_of)
    v = view.set_index("month")[t.key]
    last_m, last_v = hist_m[-1], hist_v[-1]
    year_ago = str(pd.Period(last_m, "M") - 12)
    base_ago = float(v[year_ago]) if year_ago in v.index and not pd.isna(v[year_ago]) \
        and pd.Period(year_ago, "M") >= pd.Period(feed.OPERATING_START, "M") else None
    if t.miss_kind == "relative":
        drift = (last_v / base_ago) ** (1 / 12) if base_ago else 1.0
    else:
        drift = (last_v - base_ago) / 12 if base_ago is not None else 0.0
    rows, scen, exp_a, lo_a, hi_a = [], [], [], [], []
    cum = 1.0 if t.miss_kind == "relative" else 0.0       # last year's movement since 'now', drift removed
    for i, m in enumerate(months):
        ly = str(pd.Period(m, "M") - 12)
        ly_prev = str(pd.Period(m, "M") - 13)
        ly_v = float(v[ly]) if ly in v.index and not pd.isna(v[ly]) and pd.Period(ly, "M") >= pd.Period(feed.OPERATING_START, "M") else None
        ly_p = float(v[ly_prev]) if ly_prev in v.index and not pd.isna(v[ly_prev]) and pd.Period(ly_prev, "M") >= pd.Period(feed.OPERATING_START, "M") else None
        step = None
        if ly_v is not None and ly_p:
            step = ly_v / ly_p / drift if t.miss_kind == "relative" else ly_v - ly_p - drift
        flag = False
        if step is not None:
            one = float(f[i]) * step if t.miss_kind == "relative" else float(f[i]) + step
            flag = bool(one > hi[i] + 1e-9 or one < lo[i] - 1e-9)
            cum = cum * step if t.miss_kind == "relative" else cum + step
            x = float(f[i]) * cum if t.miss_kind == "relative" else float(f[i]) + cum
            if t.unit == "ratio":
                x = min(max(x, 0.0), 1.0)
            if t.unit == "score":
                x = min(max(x, 1.0), 5.0)
            scen.append(x)
        else:
            scen.append(None)
        trend, e, l, h = float(f[i]), float(f[i]), float(lo[i]), float(hi[i])
        if flag and scen[-1] is not None and pd.Period(m, "M").month in EVENT_MONTHS:   # Black Friday season: follow last year
            e = scen[-1]
            l, h = min(l, e, trend), max(h, e, trend)
        exp_a.append(e); lo_a.append(l); hi_a.append(h)
        vs_ly = None if ly_v is None else (e / ly_v - 1 if t.miss_kind == "relative" else e - ly_v)
        rows.append({"month": m, "expected": e, "trend": trend, "low": l, "high": h,
                     "last_year": ly_v, "vs_last_year": vs_ly, "ly_step": step, "seasonal_flag": flag,
                     "adjusted": e != trend, "adjust_label": adjust_label(m) if e != trend else None})
    has_scen = all(x is not None for x in scen)
    total = t.key in TOTALS
    agg = np.sum if total else np.mean
    recent = hist_v[-HORIZON:]
    return {
        "key": t.key, "name": t.name, "unit": t.unit, "group": group, "summary": "total" if total else "average",
        "lower_is_better": t.key in LOWER_IS_BETTER,
        "last_month": last_m, "last_value": float(last_v),
        "history": [{"month": m, "value": float(x)} for m, x in zip(hist_m[-12:], hist_v[-12:])],
        "rows": rows,
        "scenario": scen if has_scen else None,
        "totals": {"low": float(agg(lo_a)), "expected": float(agg(exp_a)), "high": float(agg(hi_a)),
                   "trend": float(agg(f)),
                   "scenario": float(agg(scen)) if has_scen else None, "recent": float(agg(recent)),
                   "recent_months": len(recent)},
        "record": _record(t, o, track),
    }


def _mix(known: dict, now: str, orders_total: float) -> dict:
    o = known["orders"].assign(month=pd.to_datetime(known["orders"]["order_purchase_timestamp"]).dt.to_period("M").astype(str))
    months = [str(pd.Period(now, "M") - k) for k in range(MIX_MONTHS)]
    o = o[o["month"].isin(months)]
    first = known["items"].sort_values("order_item_id").drop_duplicates("order_id")[["order_id", "product_id"]]
    cat = known["products"].set_index("product_id")["product_category_name"]
    if "translation" in known:
        tr = known["translation"].set_index("product_category_name")["product_category_name_english"]
        cat = cat.map(lambda c: tr.get(c, c))
    cats = o.merge(first, on="order_id", how="left")["product_id"].map(cat).fillna("unknown")
    states = o["customer_id"].map(known["customers"].set_index("customer_id")["customer_state"]).fillna("unknown")

    def top(s: pd.Series, label) -> list[dict]:
        share = s.value_counts(normalize=True)
        rows = [{"name": label(k), "share": float(v), "orders": float(v * orders_total)} for k, v in share.head(MIX_TOP).items()]
        rest = float(share.iloc[MIX_TOP:].sum())
        rows.append({"name": "Everything else", "share": rest, "orders": rest * orders_total})
        return rows
    lab = lambda m: pd.Period(m, "M").strftime("%b %Y")
    return {"months": f"{lab(months[-1])} to {lab(months[0])}", "categories": top(cats, qa._label_category), "states": top(states, str)}


def _fmt(unit: str, v: float) -> str:
    if unit == "count":
        return f"{v:,.0f}"
    if unit == "BRL":
        return f"R$ {v / 1e6:.2f}M" if abs(v) >= 1e6 else f"R$ {v / 1e3:.0f}k" if abs(v) >= 1e4 else f"R$ {v:,.2f}"
    if unit == "ratio":
        return f"{v * 100:.1f}%"
    return f"{v:.2f}"


def _step_text(m: dict, r: dict) -> str:
    st = r["ly_step"]
    if m["unit"] == "ratio":
        return f"{st * 100:+.1f} pts"
    if m["unit"] == "score":
        return f"{st:+.2f}"
    return f"{(st - 1) * 100:+.0f}%"


def month_by_month(measures: list[dict], behind: dict) -> list[dict]:
    """One entry per month ahead: a summary line built from the numbers, and the notes on adjusted or flagged measures."""
    by = {m["key"]: m for m in measures}
    out = []
    for i, month in enumerate(by["orders"]["rows"][k]["month"] for k in range(len(by["orders"]["rows"]))):
        label = pd.Period(month, "M").strftime("%b %Y")
        o = by["orders"]["rows"][i]
        notes = []
        for m in measures:
            r = m["rows"][i]
            if r["adjusted"]:
                notes.append({"key": m["key"], "kind": "adjusted",
                              "text": f"{m['name']}: {_fmt(m['unit'], r['expected'])}, last year {_step_text(m, r)} on the month before"})
        lead = o["adjust_label"] if o["adjusted"] else None
        parts = [f"Orders {_fmt('count', o['expected'])} ({_fmt('count', o['low'])} to {_fmt('count', o['high'])})"]
        if "net_gmv" in by:
            parts.append(f"net sales {_fmt('BRL', by['net_gmv']['rows'][i]['expected'])}")
        if "on_time_rate" in by:
            parts.append(f"on time {_fmt('ratio', by['on_time_rate']['rows'][i]['expected'])}")
        if "satisfaction" in by:
            parts.append(f"stars {_fmt('score', by['satisfaction']['rows'][i]['expected'])}")
        if o["last_year"]:
            parts.append(f"{(o['expected'] / o['last_year'] - 1) * 100:+.0f}% orders vs {(pd.Period(month, 'M') - 12).strftime('%b %Y')}")
        out.append({"month": month, "label": label, "headline": lead,
                    "summary": f"{label}{', ' + lead if lead else ''}. " + "; ".join(parts) + ".",
                    "first": behind["first"][i], "repeat": behind["repeat"][i], "notes": notes})
    return out


def detailed(data: dict, view: pd.DataFrame, as_of: str, ledger) -> dict:
    """as_of: a resolved clock month; view: monthly KPIs known at it; ledger: the twin's full forecast record."""
    known = feed.known_at(data, as_of)
    frame = build_order_frame(known["orders"], known["items"], known["reviews"], known["customers"])
    v = view.merge(extra_series(known, frame), on="month", how="left")
    tracks = {k.kpi.key: k for k in summarise(at(ledger, as_of))}
    out, skipped = [], []
    for t in TRACKED:
        out.append(measure(t, v, as_of, tracks.get(t.key), "core"))
    for t in MORE:
        try:
            out.append(measure(t, v, as_of, None, "more"))
        except NotEnoughHistory:
            skipped.append(t.name)
    by = {m["key"]: m for m in out}
    rep = measure(REPEAT, v, as_of, None, "behind")
    orders = by["orders"]
    behind = {
        "months": [r["month"] for r in orders["rows"]],
        "orders": [r["expected"] for r in orders["rows"]],
        "repeat_share": [r["expected"] for r in rep["rows"]],
        "first": [o * (1 - s) for o, s in zip((r["expected"] for r in orders["rows"]), (r["expected"] for r in rep["rows"]))],
        "repeat": [o * s for o, s in zip((r["expected"] for r in orders["rows"]), (r["expected"] for r in rep["rows"]))],
        "repeat_share_recent": rep["totals"]["recent"],
    }
    if "aov" in by and "cancellation_rate" in by:
        comp = [1 - r["expected"] for r in by["cancellation_rate"]["rows"]]
        aov = [r["expected"] for r in by["aov"]["rows"]]
        behind.update(completed=comp, order_value=aov,
                      net_from_parts=[o * c * a for o, c, a in zip(behind["orders"], comp, aov)],
                      net_direct=[r["expected"] for r in by["net_gmv"]["rows"]])
    now = now_month(as_of)
    return {"meta": {"version": DETAILED_VERSION}, "now": now, "measures": out, "skipped": skipped, "behind": behind,
            "months": month_by_month(out, behind),
            "mix": _mix(known, now, orders["totals"]["expected"])}

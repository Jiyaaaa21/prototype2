"""
Forward simulation from the twin clock month.

Baseline. For each tracked KPI, the twin's own forecasting method (the one chosen by backtest and scored in the
forecast record) is run forward step by step from the history known at the clock month. The likely range is the
one-month range (from the method's recent misses) widened with the square root of the months ahead.

Changes. Price, discount and delivery-charge changes go through the existing month-by-month plant
(src.control.plant: same accounting as the What-If engine, demand response f ** elasticity with the default
lag and checkout delay), applied to the baseline. Faster delivery goes through src.twin.operations:
on-time and satisfaction from the measured lateness bands, then repeat purchase through the chosen link.

Starting point. "Now" is the clock month, or the last full-volume month if the clock is past it. Orders and net
sales are known up to then; delivery and review KPIs up to the month before (they settle one month later).
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd

from src.control.plant import Levers, MarketplacePlant, PlantParams
from src.predict.outlook import forecast, outlook
from src.twin import feed
from src.twin.ledger import CAPS, MIN_HISTORY, TRACKED, _series, likely_range
from src.twin.operations import (RepeatFacts, deliver_faster, extra_repeat_orders, link_effect)

HORIZON = 6
PROFILE_MONTHS = 6            # recent settled months whose deliveries stand in for the months ahead


class NotEnoughHistory(ValueError):
    pass


@dataclass(frozen=True)
class Changes:
    price_change_pct: float = 0.0
    discount_pct: float = 0.0
    freight_change_pct: float = 0.0
    faster_days: float = 0.0
    repeat_link: str = "measured"
    fix_sellers_pct: float = 0.0       # share of the problem sellers' extra low reviews removed (analysis.quality)


@dataclass
class Path:
    months: list[str]
    forecast: np.ndarray
    low: np.ndarray
    high: np.ndarray
    method: str


def _ahead(t, months: list[str], values: list[float], start: str, steps: int) -> Path:
    """Run the chosen method forward `steps` months after `start` (the last known month)."""
    o = outlook(months, values, MIN_HISTORY)
    if o.forecast is None:
        raise NotEnoughHistory(f"The twin needs {MIN_HISTORY + 3} months of history before it can look ahead.")
    lo1, hi1 = likely_range(t, o)
    rel_lo, rel_hi = lo1 / o.forecast - 1, hi1 / o.forecast - 1
    hist = list(values)
    f, lo, hi = [], [], []
    for k in range(1, steps + 1):
        v = forecast(o.method, hist)
        hist.append(v)
        w = np.sqrt(k)
        cap = CAPS.get(t.unit)
        f.append(min(v, cap) if cap else v)
        lo.append(max(v * (1 + rel_lo * w), 0.0))
        hi.append(min(v * (1 + rel_hi * w), cap) if cap else v * (1 + rel_hi * w))
    p0 = pd.Period(start, "M")
    return Path([str(p0 + k) for k in range(1, steps + 1)], np.array(f), np.array(lo), np.array(hi), o.method)


def now_month(as_of: str) -> str:
    return feed.window_end(as_of)


def baseline(view: pd.DataFrame, as_of: str) -> dict[str, Path]:
    """Every tracked KPI projected over the HORIZON months after 'now', from what was known at `as_of`."""
    now = now_month(as_of)
    out = {}
    for t in TRACKED:
        settled = now if pd.Period(as_of, "M") > pd.Period(now, "M") else str(pd.Period(now, "M") - t.settle)
        months, values = _series(view, t.key, settled)
        if not months or months[-1] != settled:
            raise NotEnoughHistory(f"No settled {t.name.lower()} for {settled}.")
        gap = (pd.Period(now, "M") - pd.Period(settled, "M")).n          # 1 for delivery/review KPIs, else 0
        p = _ahead(t, months, values, settled, HORIZON + gap)
        out[t.key] = Path(p.months[gap:], p.forecast[gap:], p.low[gap:], p.high[gap:], p.method)
    return out


def _plant_paths(base: dict[str, Path], ch: Changes, freight_ratio: float, lines_per_order: float,
                 elasticity: float) -> tuple[np.ndarray, np.ndarray]:
    """Orders and net sales with the price/discount/delivery-charge changes, through the month-by-month plant."""
    P = base["net_gmv"].forecast
    N = base["orders"].forecast
    frame = pd.DataFrame({"P": P, "F": P * freight_ratio, "N": N, "L": N * lines_per_order}, index=base["orders"].months)
    lv0 = Levers.baseline()
    lv = replace(lv0, price_adj=lv0.price_adj + ch.price_change_pct / 100, discount=lv0.discount + ch.discount_pct / 100,
                 freight_adj=lv0.freight_adj + ch.freight_change_pct / 100)
    plant = MarketplacePlant(frame, PlantParams(elasticity=elasticity))
    rows = [plant.advance(lv) for _ in range(len(frame))]
    return np.array([r["orders"] for r in rows]), np.array([r["nmv"] for r in rows])


@dataclass
class Projection:
    now: str
    base: dict[str, Path]
    changed: dict[str, np.ndarray]
    faster: object                       # operations.FasterResult
    extra_orders: np.ndarray             # repeat orders gained from faster delivery, per month
    link_effect: float


def project(view: pd.DataFrame, as_of: str, recent_orders: pd.DataFrame, band: np.ndarray, facts: RepeatFacts,
            freight_ratio: float, lines_per_order: float, first_order_share: float, elasticity: float,
            ch: Changes, quality=None) -> Projection:
    """
    view: monthly KPIs known at `as_of`; recent_orders: delivered orders of the PROFILE_MONTHS latest settled months
    (operations.delivered_orders); band: measured score per lateness band; the ratios come from the known data.
    quality: a callable share -> analysis.quality.FixResult for the same recent months (None: no quality lever).
    A quality fix moves review stars only: in Olist a low review on an on-time order is not followed by measurably
    fewer repeat orders, so it adds no orders.
    """
    base = baseline(view, as_of)
    orders, sales = _plant_paths(base, ch, freight_ratio, lines_per_order, elasticity)
    fr = deliver_faster(recent_orders, ch.faster_days, band)
    effect = link_effect(ch.repeat_link, facts)
    extra = extra_repeat_orders(orders * first_order_share, fr.late_share_base - fr.late_share_new, facts, effect)
    fix = quality(ch.fix_sellers_pct / 100) if quality is not None and ch.fix_sellers_pct else None
    aov = np.divide(sales, orders, out=np.zeros_like(sales), where=orders > 0)
    changed = {
        "orders": orders + extra,
        "net_gmv": sales + extra * aov,
        "on_time_rate": np.minimum(base["on_time_rate"].forecast + (fr.on_time_new - fr.on_time_base), 1.0),
        "satisfaction": np.clip(base["satisfaction"].forecast + fr.satisfaction_shift + (fix.stars_shift if fix else 0.0), 1.0, 5.0),
    }
    return Projection(now_month(as_of), base, changed, fr, extra, effect)

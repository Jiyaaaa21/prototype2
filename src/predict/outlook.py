"""
Next-month orders outlook.

Three simple methods are tried: "same as last month", "average of the last three months" and "last month plus the
average monthly change". Each is tested the way it would really be used: at every month from the tenth on, forecast
the following month from the months before it, and compare with what happened (a rolling-origin backtest, one month
ahead). The method with the smallest average miss is used, but only counts as validated if it beats "same as last
month". The likely range is taken from the misses seen in the backtest, trimmed of the single best and worst.

Nothing here knows about seasonality or events: with 20 months of history it cannot learn them, and says so.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

OUTLOOK_VERSION = "outlook-1.0"
MIN_HISTORY = 9               # months of history needed before the first backtest forecast
MIN_TESTS = 3                 # fewer backtests than this and no outlook is given
TRIM_FROM = 10                # with at least this many backtests, the single best and worst miss are left out of the range
NAIVE = "last"
RECENT = 6                    # the most recent backtests, reported separately because the early ones were a growth phase


def _last(h: np.ndarray) -> float:
    return float(h[-1])


def _avg3(h: np.ndarray) -> float:
    return float(np.mean(h[-3:]))


def _trend(h: np.ndarray) -> float:
    return float(h[-1] + (h[-1] - h[0]) / (len(h) - 1))


METHODS = {"last": _last, "avg3": _avg3, "trend": _trend}      # order is the tie-break order: simplest first


@dataclass
class BacktestPoint:
    month: str                        # the month that was forecast
    actual: float
    forecasts: dict[str, float]


@dataclass
class Outlook:
    status: str                       # "beats_naive" | "no_better_than_naive" | "insufficient_history" | "insufficient_evidence"
    reason: str | None = None
    method: str | None = None
    forecast: float | None = None
    low: float | None = None
    high: float | None = None
    last_month: str | None = None
    last_actual: float | None = None
    outlook_month: str | None = None
    tests: list[BacktestPoint] = field(default_factory=list)
    scores: dict[str, dict] = field(default_factory=dict)
    in_range: list[bool] = field(default_factory=list)
    trimmed: int = 0
    recent_scores: dict[str, dict] = field(default_factory=dict)      # the same scores over the last RECENT backtests only


def forecast(method: str, history) -> float:
    return METHODS[method](np.asarray(history, dtype=float))


def backtest(months: list[str], values, min_history: int = MIN_HISTORY) -> list[BacktestPoint]:
    """One forecast per month after the first `min_history`, each made only from the months before it."""
    v = np.asarray(values, dtype=float)
    return [BacktestPoint(months[t + 1], float(v[t + 1]), {m: f(v[: t + 1]) for m, f in METHODS.items()})
            for t in range(min_history - 1, len(v) - 1)]


def score(tests: list[BacktestPoint]) -> dict[str, dict]:
    """Average miss as a share of what happened (MAPE) and in orders (MAE), plus the average lean (bias), per method."""
    out = {}
    for m in METHODS:
        rel = np.array([abs(t.forecasts[m] - t.actual) / t.actual for t in tests])
        err = np.array([t.forecasts[m] - t.actual for t in tests])
        out[m] = {"mape": float(rel.mean()), "mae": float(np.abs(err).mean()), "bias": float(err.mean()),
                  "worst": float(rel.max())}
    return out


def choose(scores: dict[str, dict]) -> tuple[str, bool]:
    """The method with the smallest average miss (ties go to the simplest) and whether it strictly beats 'same as last month'."""
    best = min(METHODS, key=lambda m: (round(scores[m]["mape"], 12), list(METHODS).index(m)))
    return best, scores[best]["mape"] < scores[NAIVE]["mape"] - 1e-12


def interval(rel_errors, trim: int) -> tuple[float, float]:
    """Range of (actual / forecast - 1) seen in the backtest, leaving out the `trim` smallest and largest."""
    e = np.sort(np.asarray(rel_errors, dtype=float))
    return float(e[trim]), float(e[len(e) - 1 - trim])


def next_month(period: str) -> str:
    return str(pd.Period(period, "M") + 1)


def outlook(months: list[str], values, min_history: int = MIN_HISTORY) -> Outlook:
    v = np.asarray(values, dtype=float)
    if len(v) != len(months) or len(v) == 0:
        raise ValueError("months and values must be the same non-zero length")
    if len(v) < min_history + MIN_TESTS:
        return Outlook("insufficient_history", f"{len(v)} months of history is not enough to test a forecast "
                       f"(at least {min_history + MIN_TESTS} are needed).", last_month=months[-1], last_actual=float(v[-1]))
    if not np.all(np.isfinite(v)) or np.any(v <= 0):
        return Outlook("insufficient_evidence", "The monthly order counts include a month with no orders or a missing value, "
                       "so a share-of-orders error cannot be measured.", last_month=months[-1], last_actual=float(v[-1]))
    tests = backtest(months, v, min_history)
    scores = score(tests)
    method, beats = choose(scores)
    rel = [t.actual / t.forecasts[method] - 1 for t in tests]
    trim = 1 if len(tests) >= TRIM_FROM else 0
    lo, hi = interval(rel, trim)
    f = forecast(method, v)
    inside = [lo - 1e-12 <= r <= hi + 1e-12 for r in rel]
    return Outlook("beats_naive" if beats else "no_better_than_naive", None, method, f, f * (1 + lo), f * (1 + hi),
                   months[-1], float(v[-1]), next_month(months[-1]), tests, scores, inside, trim,
                   score(tests[-RECENT:]) if len(tests) > RECENT else {})

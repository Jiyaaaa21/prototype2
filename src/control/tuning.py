"""
Controller tuning from the plant's own step response ("expert" tuning rules).

1. A step test on the plant gives a first-order-plus-dead-time model
   (K, tau, theta) by the Smith two-point method (t28.3%, t63.2%).
2. Sampling adds delay: a monthly controller that holds its output for a month
   and reads a monthly average sees theta_eff = theta + Ts.
3. Classical rules turn (K, tau, theta_eff) into PI settings.

References
  Ziegler & Nichols (1942) Trans. ASME 64, 759-768          reaction-curve PI
  Cohen & Coon (1953) Trans. ASME 75, 827-834               reaction-curve PI
  Rivera, Morari & Skogestad (1986) Ind. Eng. Chem. Process Des. Dev. 25, 252-265   IMC-PI
  Skogestad (2003) J. Process Control 13, 291-309           SIMC rules
Rules are starting points; the closed-loop comparison decides.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from src.control.plant import (
    Levers, MarketplacePlant, PlantParams, margin_rate, outlay_factor,
)

TAU_FLOOR = 0.25   # months: an algebraic response still needs a finite time scale


@dataclass(frozen=True)
class FOPDT:
    K: float          # signed plant gain (output units per lever unit)
    tau: float        # months
    theta: float      # months (dead time of the continuous plant)
    ts: float = 1.0

    @property
    def theta_eff(self) -> float:
        return self.theta + self.ts

    @property
    def gain(self) -> float:
        return abs(self.K)


def _two_point(t: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    yf = y[-1]
    if abs(yf) < 1e-12:
        raise ValueError("Step test produced no response.")
    yn = y / yf
    t28 = float(np.interp(0.283, yn, t))
    t63 = float(np.interp(0.632, yn, t))
    tau = max(1.5 * (t63 - t28), TAU_FLOOR)
    theta = max(t63 - tau, 0.0)
    return tau, theta


def identify_orders_loop(base: pd.DataFrame, params: PlantParams, step: float = 0.02,
                         horizon: int = 16, ts: float = 1.0) -> FOPDT:
    """Discount -> orders index, from a step test on a constant-mix plant."""
    P, F = float(base["P"].mean()), float(base["F"].mean())
    const = pd.DataFrame({"P": [P] * horizon, "F": [F] * horizon,
                          "N": [1.0] * horizon, "L": [1.0] * horizon},
                         index=[str(i) for i in range(horizon)])
    pl = MarketplacePlant(const, params)
    lv = Levers.baseline().__class__(0.0, step, 0.0, Levers.baseline().commission)
    for _ in range(horizon):
        pl.advance(lv)
    tr = np.array(pl.trace) - 1.0
    t = (np.arange(len(tr)) + 1) / params.substeps
    K = tr[-1] / step
    tau, theta = _two_point(t, tr)
    return FOPDT(K=float(K), tau=tau, theta=theta, ts=ts)


def identify_margin_loop(base: pd.DataFrame, params: PlantParams, ts: float = 1.0) -> FOPDT:
    """Commission -> seller margin rate. Algebraic in the plant, so tau is the floor."""
    lv = Levers.baseline()
    h = 0.005
    hi = margin_rate(Levers(0, 0, 0, lv.commission + h), params.seller_cost_rate, params.pass_through)
    lo = margin_rate(Levers(0, 0, 0, lv.commission - h), params.seller_cost_rate, params.pass_through)
    return FOPDT(K=(hi - lo) / (2 * h), tau=TAU_FLOOR, theta=0.0, ts=ts)


def zn_pi(m: FOPDT) -> tuple[float, float]:
    kp = 0.9 * m.tau / (m.gain * m.theta_eff)
    return kp, kp / (3.33 * m.theta_eff)


def cohen_coon_pi(m: FOPDT) -> tuple[float, float]:
    r = m.theta_eff / m.tau
    kp = (1 / m.gain) * (1 / r) * (0.9 + r / 12)
    ti = m.theta_eff * (30 + 3 * r) / (9 + 20 * r)
    return kp, kp / ti


def simc_pi(m: FOPDT, tau_c: float | None = None) -> tuple[float, float]:
    tc = m.theta_eff if tau_c is None else tau_c
    kp = m.tau / (m.gain * (tc + m.theta_eff))
    ti = min(m.tau, 4 * (tc + m.theta_eff))
    return kp, kp / ti


def imc_pi(m: FOPDT, lam: float | None = None) -> tuple[float, float]:
    th = m.theta_eff
    lam = max(0.5 * m.tau, th) if lam is None else lam
    kp = (m.tau + th / 2) / (m.gain * (lam + th / 2))
    return kp, kp / (m.tau + th / 2)


RULES = {
    "Ziegler-Nichols": zn_pi,
    "Cohen-Coon": cohen_coon_pi,
    "SIMC": simc_pi,
    "SIMC (detuned)": lambda m: simc_pi(m, tau_c=2 * m.theta_eff),
    "IMC": imc_pi,
}

RULE_REFERENCES = {
    "Ziegler-Nichols": "Ziegler & Nichols (1942). Aggressive: designed for quarter-amplitude decay.",
    "Cohen-Coon": "Cohen & Coon (1953). Strong disturbance rejection; low margin when dead time is large.",
    "SIMC": "Skogestad (2003). Tight but robust (tau_c = effective dead time).",
    "SIMC (detuned)": "Skogestad (2003) with tau_c = 2 x dead time: slower, more robust.",
    "IMC": "Rivera, Morari & Skogestad (1986). Smooth, lambda-tuned.",
}


def tune_table(model: FOPDT) -> pd.DataFrame:
    rows = []
    for name, fn in RULES.items():
        kp, ki = fn(model)
        rows.append({"Rule": name, "Kp": kp, "Ki": ki, "Ti (months)": kp / ki if ki else np.nan,
                     "Reference": RULE_REFERENCES[name]})
    return pd.DataFrame(rows)


def gains_for(rule: str, model: FOPDT) -> tuple[float, float]:
    if rule not in RULES:
        raise KeyError(f"Unknown tuning rule '{rule}'. Choose from {sorted(RULES)}")
    return RULES[rule](model)

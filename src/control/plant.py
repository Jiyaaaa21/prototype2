"""
Dynamic marketplace plant.

The static engine answers "what if X changed for the whole period". This plant
adds TIME: month by month, levers set by a controller move demand through a
lagged, delayed response, and exogenous shocks and noise push back.

Accounting (identical to MultiParameterScenarioEngine, per month):
    p_eff   = (1 + price_adj) * (1 + pass_through * (kappa - kappa0) / (1 - kappa0)) - 1
    NMV     = P * (1 + p_eff) * (1 - discount)            (P = historical price sum)
    freight = F * (1 + freight_adj)
    comm    = NMV * kappa
    payout  = NMV - comm
    cost    = P * c                                       (historical price x cost rate)
    margin  = payout - cost
Demand response (identical to demand_response.py, applied per month):
    outlay factor f = (NMV + freight) / (P + F)
    steady-state volume multiplier m* = f ** elasticity
Dynamics (ASSUMPTIONS - Olist cannot identify them, see docs/dynamic_twin_method.md):
    m follows m* through a first-order lag (tau) after a dead time (theta).

Orders-index y1 = orders / planned orders; seller margin rate y2 = margin / P.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, replace

import numpy as np
import pandas as pd

from config.assumptions import get_baseline_parameters

# Months with real volume. 2016-09, 2016-12 and 2018-09 hold 1-6 orders and the
# 2016-10..2016-12 ramp is start-up, so the operating window is 2017-01..2018-08.
OPERATING_START = "2017-01"
OPERATING_END = "2018-08"


@dataclass(frozen=True)
class Levers:
    price_adj: float = 0.0
    discount: float = 0.0
    freight_adj: float = 0.0
    commission: float = 0.20

    @classmethod
    def baseline(cls) -> "Levers":
        b = get_baseline_parameters()
        return cls(b["product_price_adjustment"], b["discount_rate"],
                   b["freight_adjustment"], b["commission_rate"])


@dataclass(frozen=True)
class PlantParams:
    elasticity: float = -1.76        # TRUE plant elasticity (controller may assume another)
    tau_months: float = 1.5          # demand adjustment lag            (user-set assumption)
    dead_time_months: float = 0.5    # perception / checkout delay      (user-set assumption)
    substeps: int = 4                # internal resolution per month
    noise_sd: float = 0.0            # multiplicative demand noise (log sd)
    pass_through: float = 0.0        # share of a commission change passed into price
    seller_cost_rate: float = float(get_baseline_parameters()["seller_cost_rate"])
    seed: int = 7

    def __post_init__(self):
        if self.elasticity > 0:
            raise ValueError("Elasticity must be <= 0.")
        if self.tau_months <= 0 or self.dead_time_months < 0 or self.substeps < 1:
            raise ValueError("Invalid plant timing parameters.")


def monthly_baseline(data: dict, start: str = OPERATING_START,
                     end: str = OPERATING_END) -> pd.DataFrame:
    """Historical monthly P (price sum), F (freight sum), N (orders), L (item lines)."""
    o = data["orders"][["order_id", "order_purchase_timestamp"]].copy()
    o["month"] = pd.to_datetime(o["order_purchase_timestamp"]).dt.to_period("M")
    x = data["items"].merge(o[["order_id", "month"]], on="order_id", how="inner")
    g = x.groupby("month").agg(P=("price", "sum"), F=("freight_value", "sum"),
                               N=("order_id", "nunique"), L=("order_id", "size"))
    g = g.loc[(g.index >= pd.Period(start)) & (g.index <= pd.Period(end))]
    if g.empty:
        raise ValueError("No months in the requested operating window.")
    g.index = g.index.astype(str)
    g.index.name = "month"
    return g.astype(float)


def effective_price_adj(lv: Levers, pass_through: float, kappa0: float) -> float:
    return (1 + lv.price_adj) * (1 + pass_through * (lv.commission - kappa0) / (1 - kappa0)) - 1


def outlay_factor(P, F, lv: Levers, pass_through: float = 0.0, kappa0: float = 0.20):
    p = effective_price_adj(lv, pass_through, kappa0)
    return (P * (1 + p) * (1 - lv.discount) + F * (1 + lv.freight_adj)) / (P + F)


def margin_rate(lv: Levers, cost_rate: float, pass_through: float = 0.0,
                kappa0: float = 0.20) -> float:
    """Seller margin per unit of historical price sales (volume cancels out)."""
    p = effective_price_adj(lv, pass_through, kappa0)
    return (1 + p) * (1 - lv.discount) * (1 - lv.commission) - cost_rate


def month_kpis(P, F, N, L, m, lv: Levers, params: PlantParams, kappa0: float = 0.20) -> dict:
    """KPIs for one month at realised volume multiplier m (relative to plan)."""
    p = effective_price_adj(lv, params.pass_through, kappa0)
    nmv = P * (1 + p) * (1 - lv.discount) * m
    freight = F * (1 + lv.freight_adj) * m
    comm = nmv * lv.commission
    payout = nmv - comm
    cost = P * params.seller_cost_rate * m
    return {
        "orders": N * m, "item_lines": L * m, "nmv": nmv, "freight": freight,
        "commission_revenue": comm, "seller_payout": payout,
        "seller_margin": payout - cost,
        "seller_margin_rate": margin_rate(lv, params.seller_cost_rate,
                                          params.pass_through, kappa0),
        "customer_outlay": nmv + freight,
        "platform_take_rate": lv.commission,
    }


def static_kpis(base: pd.DataFrame, lv: Levers, params: PlantParams,
                demand_response: bool = True, kappa0: float = 0.20) -> dict:
    """Whole-window steady-state KPIs (every month settled at m = f**e)."""
    tot: dict = {}
    for P, F, N, L in base[["P", "F", "N", "L"]].itertuples(index=False):
        f = outlay_factor(P, F, lv, params.pass_through, kappa0)
        m = f ** params.elasticity if demand_response else 1.0
        for k, v in month_kpis(P, F, N, L, m, lv, params, kappa0).items():
            if k in ("seller_margin_rate", "platform_take_rate"):
                continue
            tot[k] = tot.get(k, 0.0) + v
    P_tot = float(base["P"].sum())
    tot["seller_margin_rate"] = margin_rate(lv, params.seller_cost_rate,
                                            params.pass_through, kappa0)
    tot["platform_take_rate"] = lv.commission
    tot["hist_price_sum"] = P_tot
    return tot


class MarketplacePlant:
    """Month-by-month plant with lagged, delayed demand response."""

    def __init__(self, base: pd.DataFrame, params: PlantParams, shock=None,
                 kappa0: float | None = None):
        self.base = base
        self.params = params
        self.T = len(base)
        self.shock = np.ones(self.T) if shock is None else np.asarray(shock, float)
        if len(self.shock) != self.T:
            raise ValueError("Shock series must match the number of months.")
        self.kappa0 = float(get_baseline_parameters()["commission_rate"]
                            if kappa0 is None else kappa0)
        self.reset()

    def reset(self) -> None:
        p = self.params
        self.m = 1.0
        self.t = 0
        self.trace: list[float] = []      # volume multiplier at every sub-step
        self._phi = float(np.exp(-(1.0 / p.substeps) / p.tau_months))
        self._nd = int(round(p.dead_time_months * p.substeps))
        self._buf = deque([1.0] * self._nd)
        rng = np.random.default_rng(p.seed)
        self._noise = np.exp(p.noise_sd * rng.standard_normal(self.T)) if p.noise_sd > 0 \
            else np.ones(self.T)

    def advance(self, lv: Levers) -> dict:
        """Hold the levers for one month and return that month's KPIs."""
        if self.t >= self.T:
            raise RuntimeError("Plant has no more months.")
        P, F, N, L = self.base[["P", "F", "N", "L"]].iloc[self.t]
        f = outlay_factor(P, F, lv, self.params.pass_through, self.kappa0)
        target = f ** self.params.elasticity
        ms = []
        for _ in range(self.params.substeps):
            self._buf.append(target)
            delayed = self._buf.popleft()
            self.m += (1 - self._phi) * (delayed - self.m)
            ms.append(self.m)
            self.trace.append(self.m)
        m_avg = float(np.mean(ms))
        vol = m_avg * self.shock[self.t] * self._noise[self.t]   # realised volume vs plan
        k = month_kpis(P, F, N, L, vol, lv, self.params, self.kappa0)
        k.update({"month": self.base.index[self.t], "volume_multiplier": m_avg,
                  "outlay_factor": f, "orders_index": vol, "shock": self.shock[self.t],
                  "plan_orders": N})
        self.t += 1
        return k


def rga_2x2(g11: float, g12: float, g21: float, g22: float) -> float:
    """Relative gain lambda_11 for pairing (u1->y1, u2->y2). 1 = no interaction."""
    den = g11 * g22 - g12 * g21
    if abs(den) < 1e-12:
        return float("inf")
    return float(g11 * g22 / den)


def gain_matrix(base: pd.DataFrame, params: PlantParams, d0: float = 0.0,
                k0: float | None = None, step: float = 0.005) -> np.ndarray:
    """Static 2x2 gains: rows (orders index, margin rate), cols (discount, commission)."""
    k0 = float(get_baseline_parameters()["commission_rate"]) if k0 is None else k0
    P, F = base["P"].mean(), base["F"].mean()

    def y(d, k):
        lv = Levers(0.0, d, 0.0, k)
        f = outlay_factor(P, F, lv, params.pass_through, k0)
        return np.array([f ** params.elasticity,
                         margin_rate(lv, params.seller_cost_rate, params.pass_through, k0)])

    dd = (y(d0 + step, k0) - y(d0 - step, k0)) / (2 * step)
    dk = (y(d0, k0 + step) - y(d0, k0 - step)) / (2 * step)
    return np.column_stack([dd, dk])

"""Dynamic plant: reconciliation with the static engine and dynamic sanity checks."""
import sys
from pathlib import Path

# Allow running directly (python scripts/<name>.py) from any folder, on any OS.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np

from config.assumptions import get_baseline_parameters
from scripts.test_monthly_state_alignment_integration import load_datasets
from src.control.plant import (
    Levers, MarketplacePlant, PlantParams, gain_matrix, monthly_baseline,
    outlay_factor, rga_2x2, static_kpis,
)
from src.scenarios.demand_response import outlay_factor as project_outlay_factor
from src.scenarios.multi_parameter_scenario import MultiParameterScenarioEngine

FAILS = []


def check(ok, label):
    print(f"[{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


data = load_datasets()
full = monthly_baseline(data, "2016-09", "2018-10")
base_p = get_baseline_parameters()
scn = dict(base_p, product_price_adjustment=0.03, discount_rate=0.05,
           freight_adjustment=0.10, commission_rate=0.18)

eng = MultiParameterScenarioEngine(
    data["products"], data["items"], data["orders"], data["customers"],
    data["translation"], base_p, scn).run()
es = eng["scenario"]["summary"]
lv = Levers(0.03, 0.05, 0.10, 0.18)
pp = PlantParams(elasticity=0.0)
st = static_kpis(full, lv, pp, demand_response=False)
for plant_key, eng_key in [("nmv", "net_merchandise_value"), ("freight", "freight_value"),
                           ("commission_revenue", "commission"),
                           ("seller_payout", "seller_payout"),
                           ("seller_margin", "seller_contribution"),
                           ("item_lines", "item_line_count")]:
    check(abs(st[plant_key] - es[eng_key]) < 0.01,
          f"plant {plant_key} equals engine {eng_key} ({st[plant_key]:.2f})")

neutral = static_kpis(full, Levers.baseline(), pp, demand_response=False)
check(abs(neutral["nmv"] - full["P"].sum()) < 0.01, "neutral levers reproduce historical price sum")
check(abs(neutral["freight"] - full["F"].sum()) < 0.01, "neutral levers reproduce historical freight sum")

# demand response equals the project's own outlay factor for the same month
row = full.iloc[10]
f_mine = outlay_factor(row.P, row.F, lv)
base_sum = {"net_merchandise_value": row.P, "freight_value": row.F}
scn_sum = {"net_merchandise_value": row.P * 1.03 * 0.95, "freight_value": row.F * 1.10}
check(abs(f_mine - project_outlay_factor(base_sum, scn_sum)) < 1e-12,
      "outlay factor equals demand_response.outlay_factor")

# dynamics: dead time, lag, steady state
win = monthly_baseline(data)
pl = MarketplacePlant(win, PlantParams(elasticity=-1.76, tau_months=1.5, dead_time_months=1.0))
step = Levers(0.0, 0.05, 0.0, 0.20)
path = [pl.advance(step) for _ in range(len(win))]
idx = np.array([p["volume_multiplier"] for p in path])
check(idx[0] < 1.0 + 1e-9 or abs(idx[0] - 1) < 0.02, "dead time: no response in the first month")
import pandas as pd
const = pd.DataFrame({"P": [1e6] * 20, "F": [1.6e5] * 20, "N": [5000.0] * 20, "L": [5500.0] * 20},
                     index=win.index)
plc = MarketplacePlant(const, PlantParams(elasticity=-1.76, tau_months=1.5, dead_time_months=1.0))
ic = np.array([plc.advance(step)["volume_multiplier"] for _ in range(20)])
check(np.all(np.diff(ic) >= -1e-12), "step response is monotone on a constant base (first-order, no oscillation)")
tgt = np.array([p["outlay_factor"] ** -1.76 for p in path])
check(np.max(np.abs(idx[6:] - tgt[6:])) < 0.01,
      "on real data the response tracks the drifting steady-state target (freight share moves it)")
f_end = path[-1]["outlay_factor"]
check(abs(idx[-1] - f_end ** -1.76) < 0.02, "response settles at m = f**elasticity")
check(idx[-1] > 1.05, "a 5% discount raises volume for elastic demand")

# neutral plant stays at plan; shock and noise behave
pl0 = MarketplacePlant(win, PlantParams())
o0 = [pl0.advance(Levers.baseline())["orders_index"] for _ in range(len(win))]
check(np.allclose(o0, 1.0), "uncontrolled, no shock, no noise: orders equal plan")
sh = np.ones(len(win)); sh[5:] = 0.9
pl1 = MarketplacePlant(win, PlantParams(), shock=sh)
o1 = [pl1.advance(Levers.baseline())["orders_index"] for _ in range(len(win))]
check(np.allclose(o1[5:], 0.9) and np.allclose(o1[:5], 1.0), "demand shock scales orders from its start month")
a = [MarketplacePlant(win, PlantParams(noise_sd=0.03, seed=1)).advance(Levers.baseline())]
n1 = MarketplacePlant(win, PlantParams(noise_sd=0.03, seed=1))
n2 = MarketplacePlant(win, PlantParams(noise_sd=0.03, seed=1))
check(n1.advance(Levers.baseline())["orders_index"] == n2.advance(Levers.baseline())["orders_index"],
      "noise is reproducible for a given seed")

# gains and interaction
G0 = gain_matrix(win, PlantParams(elasticity=-1.76, pass_through=0.0))
G1 = gain_matrix(win, PlantParams(elasticity=-1.76, pass_through=0.6))
check(G0[0, 0] > 0 and G0[1, 1] < 0, "gain signs: discount raises orders, commission lowers margin")
check(abs(G0[0, 1]) < 1e-9, "no pass-through: commission does not move orders (triangular)")
check(abs(rga_2x2(*G0.ravel()) - 1.0) < 1e-9, "triangular system has RGA lambda11 = 1")
check(abs(G1[0, 1]) > 1e-3 and abs(rga_2x2(*G1.ravel()) - 1.0) > 1e-3,
      "pass-through creates real loop interaction (RGA != 1)")
check(PlantParams(elasticity=-0.5).elasticity == -0.5, "parameter validation accepts valid values")
try:
    PlantParams(elasticity=0.5)
    check(False, "positive elasticity rejected")
except ValueError:
    check(True, "positive elasticity rejected")

print()
print("DYNAMIC PLANT VERIFIED" if not FAILS else f"FAILED: {FAILS}")
raise SystemExit(1 if FAILS else 0)

"""Controllers, tuning, closed loop, KPI ranking, expert panel and advisor."""
import sys
from pathlib import Path

# Allow running directly (python scripts/<name>.py) from any folder, on any OS.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd

from scripts.test_monthly_state_alignment_integration import load_datasets
from src.control.closed_loop import (
    D_BOUNDS, K_BOUNDS, Design, Scenario, evaluate, loop_metrics, make_scenario,
    nominal_from, run_closed_loop, business_metrics,
)
from src.control.controllers import CONTROLLERS, make_controller
from src.control.plant import PlantParams, monthly_baseline
from src.control.tuning import FOPDT, RULES, identify_margin_loop, identify_orders_loop, tune_table
from src.insights.advisor import advise, break_even_discount, recommend_design
from src.insights.expert_panel import Expert, ExpertPanel
from src.insights.kpi_ranking import (
    _spearman, composite_driver_rank, controllability_screen, historical_driver_ranking,
    lever_tornado, monthly_operational_kpis, rank_drivers,
)

FAILS = []


def check(ok, label):
    print(f"[{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


def raises(fn, exc):
    try:
        fn()
    except exc:
        return True
    return False


data = load_datasets()
win = monthly_baseline(data)
T = len(win)
win_before = win.copy(deep=True)

print("--- controllers ---")
mk = lambda kind, **kw: make_controller(kind, 0.5, 0.2, 0.0, 0.0, 0.2, **kw)
check(set(CONTROLLERS) == {"P", "PI", "PI-AW", "PI-Velocity", "PI-2DOF", "PI-FF", "PI-GS", "PI-Deadband"},
      "all eight controller variants are registered")
check(raises(lambda: make_controller("PIDD", 1, 1, 0, 0, 1), KeyError), "unknown controller rejected")
check(raises(lambda: make_controller("PI", -1, 1, 0, 0, 1), ValueError), "negative gain rejected")
check(raises(lambda: make_controller("PI", 1, 1, 0, 1, 0), ValueError), "inverted bounds rejected")
check(raises(lambda: make_controller("PI", 1, 1, 0, 0, 1, direction=2), ValueError), "bad direction rejected")
p = mk("P")
check(abs(p.update(1.0, 0.9) - 0.05) < 1e-12, "P: u = bias + Kp*e")
check(abs(make_controller("P", 0.5, 0, 0.1, 0, 0.2, direction=-1).update(1.0, 0.9) - 0.05) < 1e-12,
      "reverse-acting P lowers the lever for positive error")
check(mk("P").update(5.0, 0.0) == 0.2, "output is clamped at the upper bound")
pi = mk("PI")
u1, u2 = pi.update(1.0, 0.9), pi.update(1.0, 0.9)
check(u2 > u1, "PI: constant error makes the output keep rising (integral action)")
a, b = mk("PI"), mk("PI-AW")
seq = [(1.0, 0.99), (1.0, 0.985), (1.0, 0.99)]
check(all(abs(a.update(r, y) - b.update(r, y)) < 1e-15 for r, y in seq),
      "PI-AW equals PI exactly while nothing saturates")
a, b = mk("PI"), mk("PI-AW")
for _ in range(10):
    a.update(1.0, 0.4), b.update(1.0, 0.4)      # long saturation (u_max = 0.2)
ua = [a.update(1.0, 1.05) for _ in range(2)]
ub = [b.update(1.0, 1.05) for _ in range(2)]
check(ub[-1] < ua[-1] and ub[0] < ua[0], "anti-windup leaves saturation sooner than plain PI")
v = mk("PI-Velocity", rate_limit=0.01)
us = [v.update(1.0, 0.0) for _ in range(5)]
check(max(np.abs(np.diff([0.0] + us))) <= 0.01 + 1e-12 and max(us) <= 0.2, "Velocity PI honours rate limit and bounds")
d2, d1 = mk("PI-2DOF", b=0.3), mk("PI-AW")
check(d2.update(1.0, 0.8) < d1.update(1.0, 0.8), "2-DOF PI acts more gently on a setpoint step")
ff = mk("PI-FF", ff_tau=0.0)
check(abs(ff.update(1.0, 1.0, {"u_ff": 0.07}) - 0.07) < 1e-12, "PI-FF outputs the feedforward when error is zero")
g1, g2 = mk("PI-GS"), mk("PI-GS")
check(g2.update(1.0, 0.9, {"gain_ratio": 2.0}) > g1.update(1.0, 0.9, {"gain_ratio": 1.0}),
      "gain-scheduled PI scales its action with the plant-gain ratio")
db = mk("PI-Deadband", deadband=0.05)
check(db.update(1.0, 0.97) == 0.0, "deadband ignores errors inside the band")
db2 = mk("PI-Deadband", deadband=0.0, rate_limit=0.01)
check(db2.update(1.0, 0.0) <= 0.01 + 1e-12, "deadband controller's rate limit bounds each move")
c = mk("PI")
c.update(1, 0)
c.reset()
check(c.i == 0.0 and c.u == 0.0, "reset clears controller state")

print("--- tuning ---")
syn = FOPDT(K=1.0, tau=2.0, theta=0.0, ts=0.5)          # theta_eff = 0.5
kp, ki = RULES["Ziegler-Nichols"](syn)
check(abs(kp - 0.9 * 2.0 / 0.5) < 1e-9 and abs(ki - kp / (3.33 * 0.5)) < 1e-9, "Ziegler-Nichols matches its formula")
kp, ki = RULES["SIMC"](syn)
check(abs(kp - 2.0 / (1.0 * (0.5 + 0.5))) < 1e-9 and abs(kp / ki - min(2.0, 4.0)) < 1e-9, "SIMC matches its formula")
check(all(k > 0 and i > 0 for k, i in (fn(syn) for fn in RULES.values())), "every rule yields positive gains")
sd = RULES["SIMC (detuned)"](syn)[0]
check(sd < RULES["SIMC"](syn)[0], "detuned SIMC is less aggressive than SIMC")
for tau, th in [(1.5, 0.5), (2.5, 1.0), (0.8, 0.25)]:
    m = identify_orders_loop(win, PlantParams(tau_months=tau, dead_time_months=th))
    check(abs(m.tau - tau) / tau < 0.05 and abs(m.theta - th) < 0.1,
          f"step test recovers plant timing (tau {tau}, theta {th}) -> ({m.tau:.2f}, {m.theta:.2f})")
m_o = identify_orders_loop(win, PlantParams(elasticity=-1.76))
check(1.3 < m_o.K < 1.8, f"identified orders gain K = {m_o.K:.2f} matches -e*(1-s) = 1.5")
m_m = identify_margin_loop(win, PlantParams())
check(abs(m_m.K + 1.0) < 1e-6, "margin loop gain is -(1-d)(1+p) = -1")
check(len(tune_table(m_o)) == len(RULES), "tuning table lists every expert rule")

print("--- closed loop ---")
pp = PlantParams(elasticity=-1.76)
nm = nominal_from(win, pp)
scn = make_scenario(T)
none = run_closed_loop(win, pp, scn, nm, Design(loop1=False, loop2=False))
check(np.allclose(none["orders"], none["base_orders"]) and (none["discount"] == 0).all()
      and np.allclose(none["commission_revenue"], none["base_commission_revenue"]),
      "with both loops off the run equals the uncontrolled path")
df = run_closed_loop(win, pp, scn, nm, Design(kind1="PI-AW", kind2="PI-AW"))
check(df["discount"].between(*D_BOUNDS).all() and df["commission"].between(*K_BOUNDS).all(),
      "levers always stay inside the policy bounds")
step_window = df.iloc[scn.step_at + 5: scn.shock_at]
check((step_window["orders_index"] - 1.10).abs().max() < 0.03, "PI tracks the +10% target with no offset")
post = df.iloc[scn.shock_at + 5:]
check((post["orders_index"] - 1.10).abs().max() < 0.03, "PI rejects the -10% demand shock")
pdf = run_closed_loop(win, pp, scn, nm, Design(kind1="P", kind2="P", loop2=False))
check(abs(pdf["orders_index"].iloc[scn.step_at + 5: scn.shock_at] - 1.10).mean() > 0.05,
      "P-only leaves a clear steady-state offset")
check(df["discount"].iloc[:scn.step_at].eq(0).all(), "no discount is used before the target changes")
again = run_closed_loop(win, pp, scn, nm, Design(kind1="PI-AW", kind2="PI-AW"))
check(df.equals(again), "closed-loop runs are deterministic")
n1 = run_closed_loop(win, PlantParams(noise_sd=0.03, seed=5), scn, nm, Design())
n2 = run_closed_loop(win, PlantParams(noise_sd=0.03, seed=5), scn, nm, Design())
check(n1.equals(n2) and not n1["orders_index"].equals(df["orders_index"]), "noise is seeded and does change the run")
ffd = evaluate(win, pp, scn, nm, Design(kind1="PI-FF", kind2="PI-FF"))
pid = evaluate(win, pp, scn, nm, Design(kind1="PI-AW", kind2="PI-AW"))
check(ffd["Months margin below 90% of target"] < pid["Months margin below 90% of target"],
      "feedforward decoupler keeps seller margin up more months than plain PI")
check(ffd["orders Overshoot %"] < 30, "reference model keeps PI-FF overshoot moderate")
# windup scenario: unreachable target, then withdrawn
tg = np.ones(T); tg[3:10] = 1.5
wscn = Scenario(tg, scn.margin_target, np.ones(T), np.ones(T), 3, 10)
w_pi = run_closed_loop(win, pp, wscn, nm, Design(kind1="PI", loop2=False))
w_aw = run_closed_loop(win, pp, wscn, nm, Design(kind1="PI-AW", loop2=False))
check(w_pi["sat_orders_loop"].mean() > 0.2, "unreachable target really saturates the discount lever")
check(w_aw["orders_index"].iloc[13] < w_pi["orders_index"].iloc[13] - 0.05,
      "after the target is withdrawn, anti-windup returns to plan faster than plain PI")
# robustness to a wrong elasticity assumption
for e in (-2.62, -4.0):
    m = evaluate(win, PlantParams(elasticity=e), scn, nm, Design(), seeds=2)
    check(m["stable"] and m["orders Final error"] < 0.03, f"stable and tracking when true elasticity is {e}")
m = evaluate(win, PlantParams(elasticity=-0.5), scn, nm, Design(), seeds=2)
check(m["stable"] and m["orders Saturated months %"] > 20,
      "inelastic demand: stays stable but the discount lever pins (target unreachable)")
# metrics on a known response
r = np.ones(8); y = np.array([1, 1, 0.5, 0.5, 1, 1, 1, 1.0]); u = np.zeros(8)
mm = loop_metrics(y, r, u, 2, 7, np.zeros(8, bool), 0.03)
check(abs(mm["IAE"] - 1.0) < 1e-9 and abs(mm["ISE"] - 0.5) < 1e-9, "IAE and ISE match hand calculation")
bm = business_metrics(df)
check(np.isfinite(bm["Commission change per extra order (R$)"]), "business metrics are finite")
check(win.equals(win_before), "source baseline table is not modified by any run")

print("--- KPI ranking ---")
t = lever_tornado(win, pp)
r1 = rank_drivers(t, "commission_revenue")
check(r1.iloc[0]["Driver"].startswith("Commission (10% to 25%"), "widest policy lever ranks first on commission revenue")
el = t[t["kind"] == "elasticity"].iloc[0]
check(el["Swing % - Platform commission revenue"] > 1.0, "elasticity matters once a lever moves (not hidden at baseline)")
check(t[t["kind"] == "cost"].iloc[0]["Swing % - Platform commission revenue"] == 0, "seller cost rate cannot move platform revenue")
comp = composite_driver_rank(t)
check(comp["Composite impact (0-100)"].is_monotonic_decreasing and comp["Rank"].tolist() == list(range(1, len(comp) + 1)),
      "composite ranking is ordered and numbered")
sc = controllability_screen(win, pp)
row = lambda l, k: sc[(sc.Lever == l) & (sc.KPI == k)].iloc[0]
check(row("discount", "Orders")["Sign-robust"] and row("commission", "Seller margin (proxy)")["Sign-robust"],
      "orders<-discount and margin<-commission are sign-robust")
rv = row("discount", "Platform commission revenue")
s_bar = win["F"].sum() / (win["P"].sum() + win["F"].sum())
check(rv["Sign flips"] and abs(rv["Flip elasticity"] + 1 / (1 - s_bar)) < 0.01,
      f"revenue<-discount flips at {rv['Flip elasticity']:.3f}, matching closed form -1/(1-s) = {-1/(1-s_bar):.3f}")
check(row("commission", "Orders")["No effect"], "commission has no link to orders in the model")
check(abs(_spearman(np.arange(10), np.arange(10) ** 3) - 1.0) < 1e-12, "Spearman helper is rank-based")
mo = monthly_operational_kpis(data)
hd = historical_driver_ranking(mo)
check(len(mo) == T and hd["n months"].min() >= 15, "historical lens uses the operating window")
check((hd["90% low"] <= hd["Spearman rho"]).all() and (hd["Spearman rho"] <= hd["90% high"]).all(),
      "bootstrap intervals contain the point estimates")
check(historical_driver_ranking(mo).equals(hd), "historical ranking is reproducible")

print("--- expert panel and advisor ---")
panel = ExpertPanel()
pl = panel.pooled()
check(abs(pl["mean"] - (-1.76 - 2.62) / 2) < 1e-9, "equal-weight pool is the mean of the experts")
check(pl["p10"] < pl["p50"] < pl["p90"] < 0, "pooled quantiles are ordered and negative")
p2 = panel.with_expert(Expert("Category manager", -1.0, 1.0))
check(p2.pooled()["mean"] > pl["mean"], "adding a less elastic expert moves the pool toward them")
p3 = panel.with_expert(Expert("Low-confidence", -0.5, 0.1))
check(abs(p3.pooled()["mean"] - pl["mean"]) < abs(p2.pooled()["mean"] - pl["mean"]), "confidence weights the pool")
check(min(panel.robustness_set()) == -2.62 and max(panel.robustness_set()) == -1.76, "robustness set spans the experts")
check(raises(lambda: Expert("x", 0.5), ValueError) and raises(lambda: Expert("x", -1, 0), ValueError),
      "invalid expert inputs rejected")
check(raises(lambda: ExpertPanel(()), ValueError), "empty panel rejected")
check(abs(break_even_discount(0.72667, 0.20) - (1 - 0.72667 / 0.8)) < 1e-12, "break-even discount arithmetic")
fnd = advise(win, pp, sc, df, Design(), pl)
sev = [f.severity for f in fnd]
check(sev == sorted(sev, key=lambda s: {"critical": 0, "warning": 1, "info": 2}[s]), "findings are ordered by severity")
check(any("commission revenue" in f.title for f in fnd), "advisor warns against a PI loop on revenue")
check(all(f.basis in {"Computed", "Arithmetic", "Literature", "Control theory"} and f.evidence and f.action for f in fnd),
      "every finding carries a basis, evidence and an action")
fp = advise(win, pp, sc, pdf, Design(kind1="P"), pl)
check(any("offset" in f.title for f in fp), "advisor flags P-only offset")
rec = recommend_design(win, pp, scn, nm, panel, kinds=["PI", "PI-AW", "PI-FF"], rules=["SIMC", "IMC"], top_robust=4)
check(len(rec) >= 3 and rec["Final score"].is_monotonic_increasing and rec["stable"].all(),
      "recommender returns a ranked table of stable designs")

print()
print("DYNAMIC TWIN VERIFIED" if not FAILS else f"{len(FAILS)} FAILED: {FAILS}")
raise SystemExit(1 if FAILS else 0)

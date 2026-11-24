# Dynamic Twin: method and assumptions

The static twin answers "what if parameter X changed for the whole period". The dynamic twin adds
time and feedback: each month, controllers read the last month's KPIs, move business levers, and the
plant (market response plus disturbances) answers back.

## Operating window
Only 2017-01 to 2018-08 is used. 2016-09, 2016-12 and 2018-09 hold 1-6 orders, and 2016-10 to 2016-12 is
start-up. Orders are controlled as an **index against plan** (plan = historical orders), so Olist's growth
trend (about 800 to 7,000 orders a month) never enters the loop.

## Plant (`src/control/plant.py`)
Accounting is identical to `MultiParameterScenarioEngine` (reconciled to the cent in
`scripts/test_dynamic_plant.py`). Demand response uses the same outlay factor as `demand_response.py`:
`m* = ((NMV + freight) / (P + F)) ** elasticity`. **New:** realised volume follows `m*` through a
first-order lag (tau) after a dead time (theta), plus exogenous demand shocks and seeded noise.

## Loops (`src/control/closed_loop.py`)
| Loop | Controlled KPI | Lever | Bounds (user-set) |
|---|---|---|---|
| 1 | Orders index vs target | Discount | 0-20% |
| 2 | Seller margin rate vs target | Platform commission | 10-25% |

Why these two: a PI loop needs the **sign of its gain to hold for every plausible elasticity**. The screen in
`src/insights/kpi_ranking.py` shows orders<-discount and margin<-commission are sign-robust, whereas
commission revenue and customer outlay flip sign at elasticity about -1.17 and -1.0. The numeric flip point
matches the closed form -1/(1-s) (s = freight share of outlay) to three decimals. Revenue is therefore
**monitored, never closed in a loop**.

Interaction: a seller-funded discount squeezes margin (loop 1 acts on loop 2). Commission does not move
orders unless `pass_through > 0`. The relative gain array (RGA) is reported; PI-FF adds a static decoupler.

## Controllers (`src/control/controllers.py`)
P, PI, PI-AW (back-calculation anti-windup), PI-Velocity (incremental, rate-limited), PI-2DOF (setpoint
weight), PI-FF (model feedforward + reference model + decoupler), PI-GS (gain-scheduled), PI-Deadband.
PI-AW is identical to PI while nothing saturates; they differ only under saturation (tested).

## Tuning experts (`src/control/tuning.py`)
A step test on the plant gives (K, tau, theta); sampling adds one month of effective delay. Rules:
Ziegler-Nichols (1942), Cohen-Coon (1953), IMC (Rivera, Morari, Skogestad 1986), SIMC (Skogestad 2003)
and a detuned SIMC. The step test recovers the plant's true timing to within 1-2%.

## Expert opinion (`src/insights`)
- **Elasticity panel**: published means (Tellis 1988: -1.76; Bijmolt et al. 2005: -2.62) plus any experts the
  user adds, combined by a confidence-weighted linear opinion pool. The per-expert spread is a user-set
  assumption. Nothing in the default panel is invented.
- **Advisor**: every finding states evidence, action and basis (Computed, Arithmetic, Literature,
  Control theory). None is a forecast.
- **Recommender**: ranks every controller x rule on nominal performance, then stress-tests the best across
  the expert elasticity range and different plant timings.

## KPI impact ranking (`src/insights/kpi_ranking.py`)
1. Driver swing over plausible ranges, per outcome and composite. The ranking depends on the ranges, so
   each is labelled by basis. Elasticity only acts once a lever moves, so it is judged at a 5% discount.
2. Controllability screen (above).
3. Historical lens: lag-1 Spearman correlation of operational KPIs with next-month order growth, bootstrap
   intervals. Over 18 months nothing is distinguishable from zero, so delivery and reviews are monitored,
   not controlled.

## What this cannot tell you
- **Lag and dead time are assumptions.** Olist has no price experiments and only monthly data. Treat
  controller timing as a design study and calibrate with a live price test.
- Elasticity is not estimated from Olist. One value covers price and promotions; the literature finds
  promotional response differs (Fok et al. 2006).
- Seller cost is an economy-wide proxy. At a 20% commission, seller margin reaches zero at about a 9% discount.
- Commission changes do not alter demand unless `pass_through` is set.
- Results are counterfactual design studies, not forecasts.

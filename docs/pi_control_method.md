# PI Control page

## Controller family (`src/control/controllers.py`)
The eight earlier variants are unchanged. Two are added:

* **PID**: PI-AW plus a derivative on the measurement (no kick on target changes), filtered with N = 5.
  Derivative time from IMC-PID for a first-order-plus-dead-time model: Td = tau*theta / (2*tau + theta).
* **PI-Smith**: PI around a Smith predictor. The internal model (gain K, lag tau, whole-month delay) removes the
  delayed part of the response from what the PI sees, so the PI is tuned as if there were no dead time.
* **Cascade PI** (Autopilot only, review-stars goal): an outer PI-AW on stars sets the on-time target of a faster inner
  PI-AW on on-time, which sets days faster.

Gains come from the selected tuning rule (Ziegler-Nichols, Cohen-Coon, SIMC, SIMC detuned, IMC) on the orders loop
identified from the monthly history (`identify_orders_loop`).

## Response comparison (`POST /api/control/compare`)
Every variant except the cascade runs the historical replay: the orders target steps up by the chosen percentage in
month 3, and demand is hit by the chosen shock in month 10. Metrics: ITAE (ranking), overshoot as a percent of the step,
settling and recovery months (3% band), percent of months at the discount limit, and total discount movement.

## Autopilot (`POST /api/control/autopilot`)
Starts at the twin-clock month and uses only data known then. The 12-month outlook (`_ahead`) is the starting point;
the T2 calibration supplies freight ratio, items per order, recent orders and the review-star bands.

* Orders: discount lever, plant = elasticity and lag of the orders loop; net sales after discount reported.
* On-time / stars: days-faster lever (assumption: delivery can be made that much faster), effect from re-banding
  recent orders (`deliver_faster`) with a one-month lag.
* Default targets: 8% above the orders outlook (rounded to 100), 96% on time, 4.4 stars.
* Reaches target: first month from which the value stays within 3% (orders), 0.5 points (on time) or 0.02 stars.

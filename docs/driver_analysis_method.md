# Driver analysis: method, rules and limits (Phase 5)

Code: `src/analysis/` (`drivers.py`, `dependency.py`, `ranking.py`). Run: `python scripts/run_driver_analysis.py`.
Every number is computed from the Olist data inside the reliable window (2017-01 to 2018-08). No number is written by AI.

## What is measured

| Question | Method | Evidence label |
|---|---|---|
| What moves net sales? | Net GMV = Orders x Completion x AOV is an exact identity. Each factor's share of the variance of month-to-month log change in net GMV is reported, summing to 100%. Interval: resampling months (2,000 draws, seed 11). Orders are also split into first-time and repeat-customer orders. | Empirically validated (accounting identity) |
| What moves satisfaction? | One OLS regression of the per-order review score on five order characteristics, robust (HC1) standard errors. Effects are reported standardised so they are comparable. | Model-based estimate |
| Does experience predict repeat purchase? | Difference in 180-day repeat rate between customers whose first order was late vs on time, and whose first review was 2 or less vs 4 or more. Normal-approximation interval. The cohort only includes first orders with the full 180 days observed inside the window. | Model-based estimate |
| Does seller delivery performance show up in seller reviews? | Spearman rank correlation of late-delivery rate and average score across sellers with 30 or more orders, bootstrap interval. | Model-based estimate |

## Rules

- **No causal claims.** The data holds no experiment or instrument. Results are associations in observed data, worded as such.
- **No blended score.** Each ranking uses one measured quantity. Two lenses exist now; predictive importance (Phase 10) and sensitivity to decisions (Phase 11) are deferred.
- **Overall ranking:** KPIs with an exact contribution to net sales rank above KPIs whose link to sales rests on a statistical test; within each group, by size of the measured effect.
- **Always five KPIs are shown** (decision D5). A KPI whose 95% interval includes zero is labelled "No measurable effect" and shows "No measurable direction". It is never hidden or promoted.
- **Impact levels** are presentation thresholds, not tests: overall lens High at 50% of movement or more, Medium at 10% or more; satisfaction lens High at |0.15| standardised effect or more, Medium at |0.05| or more. Any KPI whose interval includes zero is "No measurable effect" whatever its size.
- **Indirect chains** are rated by their weakest link. A chain with a link that is not distinguishable from zero, or not testable, is reported as unsupported.
- **Not testable here:** price and discount effects on demand. There are no price experiments and no discount records. The simulator's elasticity comes from literature and is assumption-based.

## Limits

- 19 monthly changes underlie the decomposition. Shares describe this history; they are not forecasts.
- Delivery time and lateness are correlated (about 0.7), so their separate regression effects are hard to split. The delay-bucket table shows the lateness effect directly.
- Reviews are voluntary. Repeat purchase is rare (about 3% of customers), so repeat-rate comparisons have wide intervals.
- Freight/price has a small positive association with satisfaction. It is probably an order-mix effect, not a lever.

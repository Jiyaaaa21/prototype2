# Business health, insights and actions: rules (Phase 6)

Code: `src/assessment/` (`rules.py`, `narrative.py`, `lateness.py`). All thresholds live in `rules.py`.
Every number comes from the KPI engine, the driver analysis or the late-delivery summary. No text is written by AI.

## KPI status
Each KPI is compared with the previous 3 months and with the same months a year earlier. A change within the
threshold (inclusive) is **stable**; beyond it, **improving** or **declining** in the good or bad direction.

| KPI | Stable within | Better when |
|---|---|---|
| Total sales (GMV), orders, average order value | ±5% | higher |
| On-time delivery | ±1.0 percentage point | higher |
| Customer satisfaction | ±0.10 review-score points | higher |
| Cancellation rate | ±0.25 percentage points | lower |

These are business rules, not statistical results. They are not calibrated from history: the usual 3-month swing in sales
(about 22%) is inflated by 2017's growth.

## Health label (checked in order)
1. **At Risk:** sales down 20% or more against the previous 3 months, or below the same months last year.
2. **Needs Attention:** any of the six KPIs declining against the previous 3 months, or on-time delivery or satisfaction
   declining against last year.
3. **Performing Well:** otherwise.
4. **Not assessed:** neither sales comparison is available.

The sales trend follows the sales comparison with the previous 3 months. The main positive and main concern are the KPIs with
the largest change as a multiple of their threshold (ties go to the fixed KPI order).

## Insights
One per KPI that is deteriorating (declining against the previous 3 months), needs attention (improving or stable but
below last year, using the same watched KPIs as the label) or is improving, plus a structural insight on first-time-customer
dependence. Sales and orders are merged when they share a kind. Order: deteriorating, attention, improving, structural; within
a group by multiple of threshold.

## Actions (at most four)
Triggered by rules; status follows the spec. Order: Recommended, Recommended with conditions, Requires further testing,
Inconclusive due to insufficient evidence, Not recommended. Expected benefits are never estimated: they are measured
associations, or the text says the benefit cannot be quantified.

## Late-delivery summary
"Late" means delivered more than 3 days after the estimate. Sellers need 30 or more delivered orders to be ranked by late
rate. Late orders are widespread: the 10 sellers with the highest late rate hold about 2.5% of them, so the action asks for
shared causes to be checked before seller-specific measures.

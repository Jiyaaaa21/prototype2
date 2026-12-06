# Live twin: method and assumptions

The live twin turns CostTwin from a digital model into a digital shadow: it follows the business month by
month and checks its own forecasts against what happened. Code: `src/twin/`, API: `src/api/twin.py`.

## Simulated live feed (`src/twin/feed.py`)
Olist is a finished historical dataset, so the twin replays it as if it arrived month by month. At an
"as of" month A the twin uses only what had happened by the last moment of A:

| Data | Rule at as-of A |
|---|---|
| Orders | placed on or before the end of A |
| Delivery, carrier and approval dates | kept only if on or before the end of A |
| Order status | "delivered" becomes "shipped" when the delivery came after A |
| Reviews | written on or before the end of A |
| Items, payments, customers | those of the orders that exist at A |
| Products, sellers, categories | reference data, unchanged |

Olist records no cancellation date, so a cancellation is treated as known from the month the order was placed.

Clock stops: Jun 2017 (six months in, so the 3-vs-3 month comparison exists) to Aug 2018, then "Latest"
(everything known; identical to the ordinary Overview). Past Aug 2018 the KPI window stays at Aug 2018,
because Sep and Oct 2018 hold 16 and 4 orders.

## Forecast record (`src/twin/ledger.py`)
Tracked: orders, net sales (net GMV), on-time delivery, customer satisfaction.

* **Forecasts** come from `src/predict/outlook.py` (same as last month / average of last three / recent
  trend, chosen by backtest), fed only with what the twin knew at the time. At least 9 months of history
  are needed (6 + 3 backtests), so the first forecasts are made in Sep-Oct 2017.
* **Settling.** Orders and net sales of a month are known when it ends. About 62% of a month's orders are
  delivered within that month and 98.5% by the end of the next, so on-time delivery and satisfaction are
  forecast and scored one month later. Either way, a forecast made at A is scored at A + 1.
* **Likely range** comes from the chosen method's last 8 backtest misses (so the 2017 growth phase stops
  widening 2018's ranges), always contains the forecast, and is capped at 100% / 5.
* **Typical miss** is the mean absolute miss over the last 6 scored months: a share for orders and sales,
  points for on-time delivery and satisfaction.
* **Drift alert** (fixed rule): the actual fell outside the likely range in the two latest scored months in a row.

## What it shows on the real data
Drift alerts fire around Black Friday 2017 (orders and sales above, then below the range) and the early-2018
delivery disruption, and clear as the twin's recent misses catch up. At Latest, 18 of 24 forecasts over the last
6 months were in range.


## Forward simulation (`src/twin/forward.py`, `POST /api/twin/forward`)
From the clock month ("now", or Aug 2018 past the last full month) the twin projects the next 6 months.

* **As things are:** each KPI's backtested method run forward step by step from the history known at the clock
  month. The likely range is the one-month range widened with the square root of the months ahead.
* **With your changes:** price, discount and delivery-charge changes go through the existing month-by-month plant
  (`src/control/plant.py`: same accounting as the What-If engine, demand response `f ** elasticity`, default lag
  and checkout delay, default elasticity from the expert panel).
* Needs 9 months of history, so the first clock month that can look ahead is Oct 2017. When the clock is in the
  past, the chart shows what actually happened after it.

## Operations chain (`src/twin/operations.py`)
Delivery -> on time -> satisfaction -> repeat buyers -> orders.

* **Delivery -> satisfaction (measured).** "Deliver X days faster" moves every delivered order of the last 6
  settled months X days earlier (never before the day after purchase), re-bands its lateness (on time, 1-3, 3-7,
  more than 7 days late) and moves its review score by the difference between the measured band averages
  (about 4.30, 3.77, 2.32 and 1.73 stars).
* **Satisfaction -> repeat -> orders (a setting).** Olist cannot measure it: about 3% of customers buy again within
  180 days, and late vs on-time first deliveries show no distinguishable gap. Settings: *measured* (no effect,
  default); *your data's point estimate* (about -12%, not significant); *published research* (Amorim,
  Eng-Larsson and Rooderkerk 2025, Journal of Retailing: next order delayed 7.22%, i.e. about -6.7% repeat
  purchases). Repeat orders gained are spread over the following 6 months.
* **Result on the real data:** 5 days faster lifts on-time from about 91% to 96% and satisfaction by about 0.07,
  but adds only a handful of orders in 6 months even with the published effect, because so few customers return.

## Self-calibration (`src/twin/calibration.py`)
At every clock month the twin re-learns, from what was known then: average stars per lateness band (all reviewed
deliveries), the share of late deliveries (latest 6 settled months), the 180-day repeat-buyer rate (first orders with
a full follow-up), delivery charge as a share of item price and items per order (latest 3 months). The forward
simulation uses exactly these values. Price reaction (elasticity) and customer response time cannot be learned from
Olist and stay fixed settings.

Shift rule (fixed): a learned value has shifted when it lies more than 3 standard deviations from the mean of its
previous 6 monthly values and at least 2% away from it. On the real data it flags late deliveries in Dec 2017 and
Jan 2018 and the stars for very late orders in Jan 2018 (the delivery problems after Black Friday).

## Action log (`src/twin/actions.py`, `POST /api/twin/action-check`)
"Log this plan" stores, in the browser only, the clock month, the changes and one goal KPI. At any clock month the
API re-runs the projection made at the logging month and compares it with what actually happened since, as known at
the current clock month (delivery and review KPIs settle a month later). Fixed rule on the average over the settled
months: above the "as things are" range = Worked; inside = No clear effect; below = Went the other way; fewer than 3
months = Too early; clock not past the logging month = Not started. In a replay of history the logged plan was never
actually carried out, so the verdict compares outcome with plan; it does not show the plan caused the outcome.

## Limits
* A replay of real data, not a live connection.
* Price response uses the literature elasticity (Olist has no price experiments); demand timing is assumed.

## Detailed 6-month outlook (`src/predict/detailed.py`, GET /api/predictive/outlook?as_of=)
Everything uses only what was known at the clock month.

* **Measures**: orders, net sales, on-time delivery, satisfaction, plus order value, cancellations and low reviews on
  on-time orders. Each uses the twin's backtested method choice and likely range (same as the forward baseline).
* **Month by month**: expected, likely range, the same month last year and the change against it.
* **Seasonal check**: last year's change from the month before, less last year's average monthly drift (so the 2017
  growth phase is not read as a season). A month is flagged when the expected value moved by that change falls outside
  its likely range (Nov 2018: Black Friday 2017 was +57% after drift). The "with last year's season" line applies those
  changes cumulatively to the expected path. One year of history: a scenario, not a forecast.
* **Track record**: method, whether it beats "same as last month", average miss over the last 6 backtests, and for the
  four tracked KPIs how many recent forecasts landed inside their range (the forecast record at the clock month).
* **Totals**: low / expected / high 6-month totals (low and high assume every month at the edge of its range).
* **Behind the orders**: repeat share projected with the same method and applied to expected orders; net sales from
  orders x completed x order value next to net sales' own trend.
* **Mix** (assumption): expected 6-month orders split by the last three months' category and customer-state mix.
* **Black Friday adjustment**: on a flagged November or December, the expected value follows last year's season
  (the scenario value) instead of the tested method, and the likely range widens to cover both; the tested value is kept
  ("tested trend") and shown beside it. Other flagged months keep the tested value. Why only these months: a seasonal
  method tested on every month where last year exists missed by 39% on average, against 5% for the tested method, so
  last year is used only for the one known event.
* **Month by month**: for each month ahead, every measure with its range and last year, first-time and repeat orders,
  the top categories and states (recent mix), and a summary line built from those numbers.

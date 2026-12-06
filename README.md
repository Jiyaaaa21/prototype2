# BizTwin: Commercial & Sales Digital Twin

A decision-support twin for the Olist Brazilian e-commerce dataset. It replays
the historical data month by month, runs what-if scenarios (price, discount,
freight, commission), and tests feedback controllers (PI family) in simulation.

Method, assumptions and limits: [`docs/method_and_assumptions.md`](docs/method_and_assumptions.md),
[`docs/dynamic_twin_method.md`](docs/dynamic_twin_method.md),
[`docs/live_twin_method.md`](docs/live_twin_method.md),
[`docs/component_interaction_matrix.md`](docs/component_interaction_matrix.md).

## Setup

Python 3.10 or newer (full test suite run on 3.12; the API and data-governance tests also run on 3.10). The web app needs Node 18 or newer.

```bash
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

## Data

The dataset is not stored in the repo (`data/raw/` is git-ignored). Download
"Brazilian E-Commerce Public Dataset by Olist" from Kaggle and place the nine
CSV files in `data/raw/olist/`:

```
data/raw/olist/olist_orders_dataset.csv
data/raw/olist/olist_order_items_dataset.csv
data/raw/olist/olist_order_payments_dataset.csv
data/raw/olist/olist_order_reviews_dataset.csv
data/raw/olist/olist_customers_dataset.csv
data/raw/olist/olist_products_dataset.csv
data/raw/olist/olist_sellers_dataset.csv
data/raw/olist/olist_geolocation_dataset.csv
data/raw/olist/product_category_name_translation.csv
```

## Run

```bash
python scripts/dev.py
```

This starts the API (http://127.0.0.1:8000) and the web app (http://localhost:5173) together; open the web address.
The first run also installs the web app's packages. The first start of the API prepares the data in the background
(the page says when it is ready) and caches it, so later starts take about a second. Press Ctrl+C to stop both.
To run them separately, see [API](#api) and [Web interface](#web-interface-react).

The earlier Streamlit interface is kept, unmaintained, in [`legacy/`](legacy/README.md) for one release.

## Layout

| Path | Contents |
|---|---|
| `scripts/dev.py` | Starts the API and the web app together |
| `config/` | Paths, assumptions register, literature evidence |
| `src/data_pipeline.py` | Loads the CSVs and builds the monthly component states |
| `src/data_governance/` | Schema, data dictionary, metric availability catalogue, dataset validator |
| `web/` | The interface: React + TypeScript (Vite) |
| `src/api/` | HTTP API (FastAPI): serves every page from the engines, with a disk cache for the data pages |
| `legacy/` | The retired Streamlit interface and its tests, kept for one release ([`legacy/README.md`](legacy/README.md)) |
| `src/kpi/` | KPI engine: the six essential KPIs, comparisons and monthly series |
| `src/assessment/` | Business health label, insights and recommended actions (rule-based) |
| `src/analysis/` | Driver analysis: measured effects, KPI dependency graph, top-KPI ranking |
| `src/components/` | Business components (customer, product, order/sales, seller, payment, delivery) |
| `src/simulation/` | Time, state and replay engine |
| `src/twin/` | Live twin: simulated monthly feed (no future data) and the forecast-vs-actual record |
| `src/scenarios/` | What-if scenario engine, demand response, Excel and PDF reports |
| `src/control/` | Plant model, controller family, tuning rules, closed loop |
| `src/insights/` | KPI/driver ranking, advisor, expert panel |
| `scripts/test_*.py` | Test scripts (also runnable directly: `PYTHONPATH=. python scripts/<name>.py`) |
| `tests/` | pytest entry point that runs every script test |

## API

```bash
python scripts/run_api.py        # http://127.0.0.1:8000  (interactive docs at /docs)
```

Endpoints: `GET /api/overview` (add `?as_of=YYYY-MM` for a twin-clock month), `GET /api/twin` (twin clock and forecast record, same `as_of`), `POST /api/twin/forward` (next 6 months from the clock month, with price, discount, delivery-charge and delivery-speed changes), `POST /api/twin/action-check` (a logged plan judged at the current clock month), `GET /api/performance/drivers` and `POST /api/performance/drivers-sim` (what drives sales: driver tree, what moved, advice, driver simulator; same `as_of`), `GET /api/performance` (Business Performance: customers, categories, sellers, delivery, payments) and
`GET /api/components` (the six components with their KPIs, issues and links; used by Ask, no longer a page), and
`GET /api/status`. The What-If page (Scenario Analysis) is live rather than cached: `GET /api/whatif/setup`,
`GET /api/whatif/product/{id}`, `POST /api/whatif/run`, `POST /api/whatif/portfolio` (about 15 s),
`POST /api/whatif/report` (a one-product report takes about a second; a whole-business report about two minutes) and
`GET /api/whatif/report/{name}`. The month-by-month view of the What-If section (the Dynamic Twin's live simulation) is also live: `GET /api/dynamic/setup` and
`POST /api/dynamic/run` (a run takes well under a second), plus `POST /api/dynamic/impact` (which drivers matter most), `POST /api/dynamic/experts` (the elasticity expert panel) and `POST /api/dynamic/advice` (plain-language findings; about a second), `POST /api/dynamic/compare` (every adjuster and tuning style side by side on the same scenario; about a second) and `POST /api/dynamic/robust` (scores all 40 adjuster and tuning-style combinations, then stress-tests the best eight; **about 8 seconds**, so the page runs it only when asked). The experts a user adds are kept in the browser and sent with each request; the API stores nothing. It is reached from the "Month by month" tab on the What-If page. Each page's data is computed and cached separately, so a problem in one cannot break the other.

### Plain-language layer

The Overview is laid out as a product screen: a status strip, KPI tiles with sparklines, a trend chart with a metric switch, a needs-attention list, a change-at-a-glance view, year on year, the ranked drivers (cards, month scatter and strength bars), removed sales and the suggested actions. Detail sits in side panels and a Help panel. The Overview can be narrowed to 2017 or 2018, and a Year on year section sets the latest year against the one before, month by month and quarter by quarter. Only months present in both years inside the reliable period are compared (`KPIEngine.years_view`, formatted by `years_payload`), so a part year is never set against a full one. A month, a quarter or a key number opens in a side panel with every figure. The top bar takes a question and opens Ask. Changes in ratios are written in points (for example +6.3 points). Charts show only values the API sends; a likely range that includes zero gets no bar.

The Overview and Business Performance pages carry plain wording next to every technical item. `src/api/plain.py` holds it: a sentence for every KPI ("what this tells you"), a meaning for every label (evidence strength, impact level, finding type, recommendation firmness, link type), a short "how to read this page" intro and a glossary per page, and a sentence for each ranked factor built from its own measured numbers. Each page's response has a `guide` block and every KPI a `plain` field; ranked factors have `measure_plain`. No number or label changes. Tests fail if a KPI or a label shown on a page has no explanation. Bump `PLAIN_VERSION` whenever this wording or its fields change, so a cached page from before is rebuilt.

The data is computed in the background after start-up (a few seconds on a fast machine, longer on a slow one)
and cached in `data/outputs/api_cache/`, so later starts take about a second. `GET /api/status` reports
`preparing`, `ready` or `failed`; `GET /api/overview` returns 503 while preparing and 500 with a message if it fails.
The cache is keyed by the data files' sizes and modification times plus code versions, not by a content hash.
Set `BIZTWIN_CORS_ORIGINS` (comma-separated) to allow front-end origins other than `http://localhost:5173`.

## Web interface (React)

`python scripts/dev.py` starts everything. To run the parts yourself (Node 18 or newer): the interface reads everything from the API, so start that first.

```bash
python scripts/run_api.py            # terminal 1: the API on http://127.0.0.1:8000
cd web
npm install                          # first time only
npm run dev                          # terminal 2: http://localhost:5173 (proxies /api to the API)
```

If the API is not running, the page says so and shows the command to start it. Overview, Business Performance,
What-If Simulation (including the month-by-month view) is complete. The Business Components and Optimization pages have been removed; how the parts connect is shown by the Business Performance driver tree.
Business Performance also shows product and seller quality (`src/analysis/quality.py`): where 1-2 star reviews come from
(on-time vs late orders), complaint reasons from the review comments, sellers and categories with clearly more low reviews,
and a "Fix problem sellers" lever (assumption-sized). See `docs/driver_analysis_method.md`.
PI Control (`/control`, `src/api/control.py`, `src/control/autopilot.py`) shows the controller family (P, PI, PI-AW, PI-Velocity,
PI-2DOF, PI-FF, PI-GS, PI-Deadband, PID, PI with a Smith predictor, cascade PI) with gains tuned on the identified orders loop,
ranks every variant on the same target step and demand shock, and runs an Autopilot from the twin-clock month: orders are steered
with the discount, on-time delivery and review stars with delivery speed (an assumption; stars use the cascade). See
`docs/pi_control_method.md`.
Predictive Insights shows the next-month orders outlook (`src/predict/outlook.py`): three simple methods are tested on past
months, the best is used only if it beats "same as last month", and the page shows the test results, a likely range and the
limits. Late-delivery risk (`src/predict/late.py`) is below it: a logistic model on purchase-time facts (seller state, customer state,
product category, days promised) is fitted on the earliest months, its risk groups are anchored on the next two months, and
everything shown is measured on the latest three months. It is shown only if it ranks orders clearly better than a route
table; the page says plainly that it cannot give an exact chance when the late rate has moved too much between periods, and
adds rankings of routes, sellers and categories plus a "check an order" calculator. This needs `scikit-learn`
(`pip install -r requirements.txt`). The Optimization page has been removed; its engines stay behind Ask Your Business Twin. `src/optimize/late_actions.py` finds where to act on late deliveries: routes and sellers whose late rate in
the latest three months is clearly above the typical rate, with their extra late orders (the most a fix could remove). How much
a fix helps is not in the data, so the owner chooses it and the result is labelled an assumption-based scenario. `src/api/pricing.py` also compares four
pricing ideas (price +10%, 15% discount, half the delivery charge, a combined change) plus an owner-entered change (`src/api/pricing.py`). It reuses the What-If simulator
and break-even; each idea is judged on the commission the marketplace keeps at the two published average customer reactions (-1.76, -2.62), with the break-even
reaction, and no winner is picked. Labelled assumption-based simulation. Ask Your Business Twin (`src/api/ask.py`) takes a typed question, matches it by wording to one of 22 fixed questions and answers only with sentences and figures the other pages already hold,
with their evidence label and a link to the page. If no question matches clearly it says so and lists the closest ones; it never guesses and calls no outside AI service.

```bash
npm test                             # component and client tests (Vitest)
npm run typecheck                    # strict TypeScript
npm run build                        # production build into web/dist
```

The TypeScript types are generated from the API's schema. After changing the API, run
`python scripts/export_openapi.py`, then `npm run gen:api` in `web/`, and (if the Overview payload changed)
`python scripts/export_overview_fixture.py`. The Python tests fail until these are done, so the two sides cannot drift apart.
To also run the test that renders the real API's JSON: start the API, then in PowerShell
`$env:LIVE_API="1"; npm test` (macOS/Linux: `LIVE_API=1 npm test`).

## Data validation

```bash
PYTHONPATH=. python scripts/run_data_validation.py
```

Checks keys, relationships, duplicates, missing values, dates, coverage and
consistency; writes `data/outputs/validation_report.json` and regenerates
`docs/data_dictionary.md`, `docs/metric_availability.md` and
`docs/data_validation_report.md`. Trends and period comparisons use the reliable
window 2017-01 to 2018-08; the review rule is one score per order (mean).

## Driver analysis

```bash
python scripts/run_driver_analysis.py
```

Prints the two rankings (what moves net sales, what moves customer satisfaction) with
effect sizes and 95% intervals, and the chains of influence rated by their weakest link;
writes the full output to `data/outputs/driver_analysis.json`. Method and rules:
[`docs/driver_analysis_method.md`](docs/driver_analysis_method.md).

Health, insight and action rules: [`docs/business_assessment_method.md`](docs/business_assessment_method.md).

## Tests

```bash
pip install -r requirements-dev.txt
pytest -m "not slow"     # ~1 minute
pytest                    # everything; slow tests need several minutes
cd web && npm test        # the web app's tests
```

The retired Streamlit pages have their own tests, which the plain `pytest` does not run:
`PYTHONPATH=. python -m pytest legacy/tests` (after `pip install -r legacy/requirements-legacy.txt`).

Tests marked `known_issue` are currently failing for a documented reason and
appear in the pytest summary (none at the moment). Scenario tests that write the
Excel/PDF report take about two minutes each.

## Product redesign (all pages)
Every page now shows its numbers as tiles, charts and ranked bars, with detail in side panels and a Help/"How this works" drawer.
Shared parts live in `web/src/components/Product.tsx` (Panel, BarList, Stat, YearSwitch, Donut). The UI only filters and looks up values the API sends;
the API gained numeric fields (`avg_miss_value`, `recent_miss_value`, `rate`, `excess`, `avoided`, `cumulative`) so bars need no text parsing.
Page tests use `mockApi(routes)` from `web/src/test/helpers.tsx`.

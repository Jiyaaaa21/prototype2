# BizTwin: Commercial & Sales Digital Twin

A decision-support twin for the Olist Brazilian e-commerce dataset. It replays
the historical data month by month, runs what-if scenarios (price, discount,
freight, commission), and tests feedback controllers (PI family) in simulation.

Method, assumptions and limits: [`docs/method_and_assumptions.md`](docs/method_and_assumptions.md),
[`docs/dynamic_twin_method.md`](docs/dynamic_twin_method.md),
[`docs/component_interaction_matrix.md`](docs/component_interaction_matrix.md).

## Setup

Python 3.10 or newer (full test suite run on 3.12; app and data-governance tests also run on 3.10).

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
streamlit run app.py
```

The first start runs the full historical replay and takes about two minutes
(cached afterwards for the session).

## Layout

| Path | Contents |
|---|---|
| `app.py` | Streamlit entry point |
| `config/` | Paths, assumptions register, literature evidence |
| `src/data_pipeline.py` | Loads the CSVs and builds the monthly component states |
| `src/data_governance/` | Schema, data dictionary, metric availability catalogue, dataset validator |
| `web/` | New React + TypeScript interface (Vite). Overview is built; other sections show honest empty states until ported |
| `src/api/` | HTTP API (FastAPI): serves the Overview from the engines, with a disk cache |
| `src/kpi/` | KPI engine: the six essential KPIs, comparisons and monthly series |
| `src/assessment/` | Business health label, insights and recommended actions (rule-based) |
| `src/analysis/` | Driver analysis: measured effects, KPI dependency graph, top-KPI ranking |
| `src/components/` | Business components (customer, product, order/sales, seller, payment, delivery) |
| `src/simulation/` | Time, state and replay engine |
| `src/scenarios/` | What-if scenario engine, demand response, reports |
| `src/control/` | Plant model, controller family, tuning rules, closed loop |
| `src/insights/` | KPI/driver ranking, advisor, expert panel |
| `src/dashboard/` | Streamlit pages |
| `scripts/test_*.py` | Test scripts (also runnable directly: `PYTHONPATH=. python scripts/<name>.py`) |
| `tests/` | pytest entry point that runs every script test |

## API

```bash
python scripts/run_api.py        # http://127.0.0.1:8000  (interactive docs at /docs)
```

Endpoints: `GET /api/overview`, `GET /api/performance` (Business Performance: customers, categories, sellers, delivery, payments) and
`GET /api/status`. Each page's data is computed and cached separately, so a problem in one cannot break the other.

The data is computed in the background after start-up (a few seconds on a fast machine, longer on a slow one)
and cached in `data/outputs/api_cache/`, so later starts take about a second. `GET /api/status` reports
`preparing`, `ready` or `failed`; `GET /api/overview` returns 503 while preparing and 500 with a message if it fails.
The cache is keyed by the data files' sizes and modification times plus code versions, not by a content hash.
Set `BIZTWIN_CORS_ORIGINS` (comma-separated) to allow front-end origins other than `http://localhost:5173`.

## New web interface (React)

Needs Node 18 or newer. The interface reads everything from the API, so start that first.

```bash
python scripts/run_api.py            # terminal 1: the API on http://127.0.0.1:8000
cd web
npm install                          # first time only
npm run dev                          # terminal 2: http://localhost:5173 (proxies /api to the API)
```

If the API is not running, the page says so and shows the command to start it. The Overview is complete; Business
Performance, Business Components and What-If Simulation are still in the classic Streamlit app, and the Predictive,
Optimization and Ask sections say they are planned. Streamlit stays the primary app until What-If is ported.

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
```

Tests marked `known_issue` are currently failing for a documented reason and
appear in the pytest summary (none at the moment). Scenario tests that write the
Excel/PDF report take about two minutes each.

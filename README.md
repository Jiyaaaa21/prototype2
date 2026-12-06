# CostTwin: Commercial and Sales Digital Twin

CostTwin is a digital twin of an e-commerce marketplace, built on the public
[Olist Brazilian e-commerce dataset](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce).
It replays the marketplace month by month and shows what happened, why, what would happen
if you changed something, and what to expect next. It can also steer the business toward a target
with feedback controllers.

![CostTwin architecture and workflow](docs/architecture.png)

An interactive version of this diagram is in [`docs/architecture.html`](docs/architecture.html):
open it in a browser and hover over a block to see its path from data to pages.

## What it does

| Page | What you get |
|---|---|
| **Overview** | Business health, the key numbers against the previous period and last year, trends, what drives sales and satisfaction, how accurate the twin has been, and suggested actions. Click any month for its detail, or drag across months to compare two periods. |
| **Business Performance** | A driver tree (net sales = orders × completed share × order value) that you can change box by box and watch the effect, plus service and quality. Filter by category, customer state and seller state. |
| **What-If Simulation** | Whole-period scenarios for price, discount, delivery charge and commission, and a month-by-month simulation with PI controllers, a ranking of what matters most, and a comparison of controllers. |
| **Predictive Insights** | A six-month outlook for orders, net sales, on-time delivery and review stars, with a likely range, and the risk of late delivery by route, seller and category. |
| **PI Control** | An autopilot that steers orders (with the discount), on-time delivery or review stars (with delivery speed) toward a target, and a side-by-side test of the whole PI controller family. |
| **Ask Your Business Twin** | Plain questions answered from the twin's own numbers, with a link to the page that holds them. |

A **twin clock** at the top of every page replays the data one month at a time, so the twin only
knows what was known in that month. Every page follows it.

## How it works

1. **Data.** Nine Olist tables: orders, items, customers, sellers, payments, reviews, products and categories.
2. **Prepare.** The data is validated, joined, cached and fed to the twin month by month.
3. **Static twin.** A KPI engine, a driver tree, quality and delivery analysis and rule-based health and insights. Everything here is measured from the data.
4. **Dynamic twin.** A marketplace model in which orders react to price with a customer reaction of −2.19, taken from published research. PI controllers steer it, the twin re-fits itself as each month of actuals arrives, and a forward simulation runs the next six months.
5. **Predictive twin.** A six-month outlook with a likely range, and a logistic model of late-delivery risk.
6. **Serve.** A FastAPI service with a typed contract. The React app reads everything from it.

Method notes are in [`docs/`](docs): [method and assumptions](docs/method_and_assumptions.md),
[driver analysis](docs/driver_analysis_method.md), [business assessment](docs/business_assessment_method.md),
[dynamic twin](docs/dynamic_twin_method.md), [live twin](docs/live_twin_method.md) and
[PI control](docs/pi_control_method.md).

## Tech stack

- **Back end:** Python 3.10 or newer, pandas, NumPy, SciPy, scikit-learn, FastAPI, pydantic
- **Front end:** React 18, TypeScript, Vite, Recharts, TanStack Query
- **Tests:** pytest, Vitest and Testing Library

## Getting started

### 1. Get the code and install

```bash
git clone https://github.com/Jiyaaaa21/prototype2.git
cd prototype2
python -m venv venv
venv\Scripts\activate             # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
```

The web app needs Node 18 or newer.

### 2. Add the data

The dataset is not stored in the repository. Download it from
[Kaggle](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) and put the nine CSV files in `data/raw/olist/`:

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

### 3. Run

One command starts both the API and the web app:

```bash
python scripts/dev.py
```

Open http://localhost:5173. Press Ctrl+C to stop both.

On Windows you can also start them in two PowerShell windows:

```powershell
.\start-api.ps1      # API on http://127.0.0.1:8000 (interactive docs at /docs)
.\start-web.ps1      # web app on http://localhost:5173
```

The first start prepares the data in the background and caches it in `data/outputs/api_cache/`.
Pages show a loading state until they are ready. The lightest pages are ready first and the rest follow
within a minute or two. Later starts take a few seconds.

## Project layout

| Path | Contents |
|---|---|
| `src/api/` | FastAPI service: one module per page, typed schemas, staged start-up and caching |
| `src/kpi/` | KPI engine: key numbers, comparisons and monthly series |
| `src/analysis/` | Driver analysis, driver tree, product and seller quality |
| `src/assessment/` | Business health label, insights and actions (rule-based) |
| `src/twin/` | Twin clock and live feed, forward simulation, self-calibration, action log |
| `src/control/` | Marketplace plant model, PI controller family, tuning rules, autopilot |
| `src/predict/` | Six-month outlook and the late-delivery risk model |
| `src/insights/` | Driver ranking, advisor, expert panel |
| `src/optimize/` | Where to act on late deliveries |
| `src/scenarios/`, `src/simulation/`, `src/components/` | What-if scenario engine, replay engine and business components |
| `src/data_governance/` | Schema, data dictionary, metric catalogue and dataset validator |
| `src/data_pipeline.py` | Loads and joins the CSV files |
| `config/` | Paths, assumptions register and published evidence |
| `web/` | React and TypeScript front end |
| `scripts/` | Start-up, data validation, driver analysis and test-fixture export scripts |
| `tests/` | Python tests |
| `docs/` | Method notes and the architecture diagram |

## Tests

```bash
pip install -r requirements-dev.txt
pytest -m "not slow"          # about a minute
pytest                        # everything, including the slow scenario tests

cd web
npm install
npm test                      # front-end tests
npm run typecheck
npm run build
```

Tests that need the Olist data are skipped when `data/raw/olist/` is empty.
GitHub Actions runs the Python tests that need no data, plus the front-end tests, type check and build, on every push
(see [`.github/workflows/ci.yml`](.github/workflows/ci.yml)).

### Keeping the API and the web app in step

The front end's TypeScript types are generated from the API schema. After changing the API:

```bash
python scripts/export_openapi.py
cd web && npm run gen:api
```

`npm run check:api` and the Python contract tests fail if the two sides drift apart.
The test fixtures in `web/src/test/` are real API output; refresh them with the matching `scripts/export_*.py` script.

## Data validation and driver analysis

```bash
python scripts/run_data_validation.py    # checks keys, relationships, dates and coverage; regenerates the data docs
python scripts/run_driver_analysis.py    # ranks what moves net sales and customer satisfaction
```

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `BIZTWIN_CORS_ORIGINS` | `http://localhost:5173` | Comma-separated list of other front-end addresses allowed to call the API |

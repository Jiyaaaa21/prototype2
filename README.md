# BizTwin: Commercial & Sales Digital Twin

A decision-support twin for the Olist Brazilian e-commerce dataset. It replays
the historical data month by month, runs what-if scenarios (price, discount,
freight, commission), and tests feedback controllers (PI family) in simulation.

Method, assumptions and limits: [`docs/method_and_assumptions.md`](docs/method_and_assumptions.md),
[`docs/dynamic_twin_method.md`](docs/dynamic_twin_method.md),
[`docs/component_interaction_matrix.md`](docs/component_interaction_matrix.md).

## Setup

Python 3.10+ (developed and tested on 3.12).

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
| `src/components/` | Business components (customer, product, order/sales, seller, payment, delivery) |
| `src/simulation/` | Time, state and replay engine |
| `src/scenarios/` | What-if scenario engine, demand response, reports |
| `src/control/` | Plant model, controller family, tuning rules, closed loop |
| `src/insights/` | KPI/driver ranking, advisor, expert panel |
| `src/dashboard/` | Streamlit pages |
| `scripts/test_*.py` | Test scripts (run with `PYTHONPATH=. python scripts/<name>.py`) |

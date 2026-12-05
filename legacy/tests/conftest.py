"""Same data guard as tests/conftest.py: tests marked needs_data are skipped when the Olist CSVs are absent."""
from pathlib import Path

import pytest

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "raw" / "olist"


def pytest_collection_modifyitems(config, items):
    if (DATA_DIR / "olist_orders_dataset.csv").exists():
        return
    skip = pytest.mark.skip(reason=f"Olist data not found in {DATA_DIR}")
    for item in items:
        if item.get_closest_marker("needs_data"):
            item.add_marker(skip)

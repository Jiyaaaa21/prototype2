import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data" / "raw" / "olist"
REQUIRED_CSV = "olist_orders_dataset.csv"


def pytest_collection_modifyitems(config, items):
    if (DATA_DIR / REQUIRED_CSV).exists():
        return
    skip = pytest.mark.skip(reason=f"Olist data not found in {DATA_DIR}")
    for item in items:
        if item.get_closest_marker("needs_data"):
            item.add_marker(skip)


@pytest.fixture
def run_script():
    """Run a scripts/test_*.py file as a subprocess; fail on non-zero exit."""
    def _run(name: str, timeout: int):
        env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONIOENCODING="utf-8")
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / name)],
            cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout,
        )
        assert proc.returncode == 0, (
            f"{name} exited {proc.returncode}\n--- stdout (tail) ---\n"
            f"{proc.stdout[-2000:]}\n--- stderr (tail) ---\n{proc.stderr[-2000:]}"
        )
    return _run

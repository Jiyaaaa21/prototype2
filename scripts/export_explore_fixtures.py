"""
Write real Explore payloads (built from the Olist data) for the front-end tests:
explore.month.fixture.json (Jun 2018), explore.period.fixture.json (Mar to May 2018), explore.filters.fixture.json,
performance.slice.fixture.json and drivers.slice.fixture.json (health & beauty, customers in SP).

Usage:  python scripts/export_explore_fixtures.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.api.drivers import DriversService  # noqa: E402
from src.api.dynamic import default_elasticity  # noqa: E402
from src.api.explore import ExploreService  # noqa: E402
from src.api.schemas import Drivers, ExFilters, ExMonth, ExPeriod, Performance  # noqa: E402
from src.data_pipeline import load_datasets  # noqa: E402

SLICE = ("health_beauty", "SP", None)


def build() -> dict[str, dict]:
    e = ExploreService(load_datasets); e.start(); e.wait()
    d = DriversService(load_datasets, default_elasticity); d.start(); d.wait()
    dump = lambda model, payload: json.loads(model.model_validate(payload).model_dump_json())
    perf = dump(Performance, e.performance(*SLICE, "fixture"))
    perf["meta"]["generated_at"] = "fixture"
    return {"explore.month.fixture.json": dump(ExMonth, e.month("2018-06", None)),
            "explore.period.fixture.json": dump(ExPeriod, e.period("2018-03", "2018-05", None)),
            "explore.filters.fixture.json": dump(ExFilters, e.filters()),
            "performance.slice.fixture.json": perf,
            "drivers.slice.fixture.json": dump(Drivers, d.drivers(None, SLICE))}


if __name__ == "__main__":
    for name, payload in build().items():
        out = ROOT / "web" / "src" / "test" / name
        out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"Wrote {out} ({out.stat().st_size:,} bytes)")

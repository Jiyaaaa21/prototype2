"""
Write real "What drives sales" payloads (built from the Olist data) for the front-end tests:
web/src/test/drivers.fixture.json (latest), web/src/test/drivers.jan2018.fixture.json and
web/src/test/drivers.sim.fixture.json (latest, 10% lower prices and 3 days faster delivery).

Usage:  python scripts/export_drivers_fixtures.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.api.drivers import DriversService  # noqa: E402
from src.api.dynamic import default_elasticity  # noqa: E402
from src.api.schemas import Drivers, DriversSim, DriversSimRequest  # noqa: E402
from src.data_pipeline import load_datasets  # noqa: E402


def build() -> dict[str, dict]:
    s = DriversService(load_datasets, default_elasticity)
    s.start(); s.wait()
    dump = lambda model, payload: json.loads(model.model_validate(payload).model_dump_json())
    return {"drivers.fixture.json": dump(Drivers, s.drivers(None)),
            "drivers.jan2018.fixture.json": dump(Drivers, s.drivers("2018-01")),
            "drivers.sim.fixture.json": dump(DriversSim, s.simulate(DriversSimRequest(price_pct=-10, faster_days=3)))}


if __name__ == "__main__":
    for name, payload in build().items():
        out = ROOT / "web" / "src" / "test" / name
        out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"Wrote {out} ({out.stat().st_size:,} bytes)")

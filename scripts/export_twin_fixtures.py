"""
Write real live-twin payloads (built from the Olist data) for the front-end tests:
web/src/test/twin.fixture.json (latest) and web/src/test/twin.dec2017.fixture.json (Dec 2017, with drift alerts).

Usage:  python scripts/export_twin_fixtures.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.api.schemas import Twin  # noqa: E402
from src.api.twin import build_views, twin_payload  # noqa: E402
from src.data_pipeline import load_datasets  # noqa: E402
from src.twin import feed  # noqa: E402
from src.twin.ledger import build_ledger  # noqa: E402
from src.twin.calibration import calibrate, series  # noqa: E402

FIXTURES = {"latest": "twin.fixture.json", "2017-12": "twin.dec2017.fixture.json"}


def build(data=None) -> dict[str, dict]:
    data = load_datasets() if data is None else data
    views = build_views(data)
    ledger = build_ledger(views)
    stops = feed.clock_stops(data)
    cal = series({m: calibrate(data, m) for m in views})
    return {s: json.loads(Twin.model_validate(twin_payload(s, data, views, ledger, stops, "front-end-fixture", cal)).model_dump_json())
            for s in FIXTURES}


if __name__ == "__main__":
    for stop, payload in build().items():
        out = ROOT / "web" / "src" / "test" / FIXTURES[stop]
        out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"Wrote {out} ({out.stat().st_size:,} bytes)")

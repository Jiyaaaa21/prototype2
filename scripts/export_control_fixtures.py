"""
Write real PI Control payloads (built from the Olist data) for the front-end tests:
web/src/test/control.setup.fixture.json, web/src/test/control.compare.fixture.json,
web/src/test/control.autopilot.fixture.json (latest, default orders target) and
web/src/test/control.cascade.fixture.json (Jun 2018, review stars 4.4 with the cascade).

Usage:  python scripts/export_control_fixtures.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.api.control import ControlService  # noqa: E402
from src.api.dynamic import default_elasticity  # noqa: E402
from src.api.schemas import Autopilot, AutopilotRequest, ControlCompare, ControlCompareRequest, ControlSetup  # noqa: E402
from src.data_pipeline import load_datasets  # noqa: E402


def build() -> dict[str, dict]:
    s = ControlService(load_datasets, default_elasticity)
    s.start(); s.wait()
    dump = lambda model, payload: json.loads(model.model_validate(payload).model_dump_json())
    return {"control.setup.fixture.json": dump(ControlSetup, s.setup("SIMC")),
            "control.compare.fixture.json": dump(ControlCompare, s.compare(ControlCompareRequest())),
            "control.autopilot.fixture.json": dump(Autopilot, s.autopilot(AutopilotRequest())),
            "control.cascade.fixture.json": dump(Autopilot, s.autopilot(AutopilotRequest(
                goal="satisfaction", target=4.4, kind="PI-Cascade", as_of="2018-06")))}


if __name__ == "__main__":
    for name, payload in build().items():
        out = ROOT / "web" / "src" / "test" / name
        out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"Wrote {out} ({out.stat().st_size:,} bytes)")

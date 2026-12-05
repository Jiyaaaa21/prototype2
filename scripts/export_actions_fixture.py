"""
Write real "where to act on late deliveries" payloads (built from the Olist data) for the front-end tests:
web/src/test/actions.fixture.json (the page) and web/src/test/actions.scenario.fixture.json (one scenario).

Usage:  python scripts/export_actions_fixture.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.api import actions as X  # noqa: E402
from src.api.late import default_loader  # noqa: E402
from src.api.schemas import ActionsResult, ActionsSetup  # noqa: E402

SCENARIO = ("sellers", 0.5)


def build():
    c = X.compute(*default_loader())
    return (json.loads(ActionsSetup.model_validate(X.build_setup(c)).model_dump_json()),
            json.loads(ActionsResult.model_validate(X.run_scenario(c, *SCENARIO)).model_dump_json()))


if __name__ == "__main__":
    page, scenario = build()
    out = ROOT / "web" / "src" / "test"
    out.mkdir(parents=True, exist_ok=True)
    for name, body in (("actions.fixture.json", page), ("actions.scenario.fixture.json", scenario)):
        (out / name).write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"Wrote {out / name}")

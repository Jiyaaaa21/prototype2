"""
Write real action-log check payloads (built from the Olist data) for the front-end tests:
web/src/test/action.fixture.json (a 10% discount logged at Oct 2017, seen from Apr 2018) and
web/src/test/action.early.fixture.json (the same plan seen from Dec 2017: too early).

Usage:  python scripts/export_action_fixtures.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.api.dynamic import default_elasticity  # noqa: E402
from src.api.schemas import ActionCheck, ActionCheckRequest  # noqa: E402
from src.api.twin_forward import ForwardService  # noqa: E402
from src.data_pipeline import load_datasets  # noqa: E402

PLAN = {"made_at": "2017-10", "goal": "orders", "discount_pct": 10}
FIXTURES = {"action.fixture.json": {**PLAN, "as_of": "2018-04"}, "action.early.fixture.json": {**PLAN, "as_of": "2017-12"}}


def build() -> dict[str, dict]:
    s = ForwardService(load_datasets, default_elasticity)
    s.start(); s.wait()
    return {name: json.loads(ActionCheck.model_validate(s.check(ActionCheckRequest(**req))).model_dump_json()) for name, req in FIXTURES.items()}


if __name__ == "__main__":
    for name, payload in build().items():
        out = ROOT / "web" / "src" / "test" / name
        out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"Wrote {out} ({out.stat().st_size:,} bytes)")

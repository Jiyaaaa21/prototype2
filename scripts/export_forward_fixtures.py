"""
Write real forward-simulation payloads (built from the Olist data) for the front-end tests:
web/src/test/forward.fixture.json (latest, no changes) and web/src/test/forward.feb2018.fixture.json
(Feb 2018, deliver 5 days faster, published repeat link).

Usage:  python scripts/export_forward_fixtures.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.api.dynamic import default_elasticity  # noqa: E402
from src.api.schemas import TwinForward, TwinForwardRequest  # noqa: E402
from src.api.twin_forward import ForwardService  # noqa: E402
from src.data_pipeline import load_datasets  # noqa: E402

FIXTURES = {"forward.fixture.json": {}, "forward.feb2018.fixture.json": {"as_of": "2018-02", "faster_days": 5, "repeat_link": "literature"}}


def build() -> dict[str, dict]:
    s = ForwardService(load_datasets, default_elasticity)
    s.start(); s.wait()
    return {name: json.loads(TwinForward.model_validate(s.run(TwinForwardRequest(**req))).model_dump_json()) for name, req in FIXTURES.items()}


if __name__ == "__main__":
    for name, payload in build().items():
        out = ROOT / "web" / "src" / "test" / name
        out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"Wrote {out} ({out.stat().st_size:,} bytes)")

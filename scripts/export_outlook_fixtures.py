"""
Write real detailed-outlook payloads (built from the Olist data) for the front-end tests:
web/src/test/outlook.fixture.json (latest) and web/src/test/outlook.feb2018.fixture.json.

Usage:  python scripts/export_outlook_fixtures.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.api.dynamic import default_elasticity  # noqa: E402
from src.api.schemas import OutlookDetail  # noqa: E402
from src.api.twin_forward import ForwardService  # noqa: E402
from src.data_pipeline import load_datasets  # noqa: E402


def build() -> dict[str, dict]:
    s = ForwardService(load_datasets, default_elasticity)
    s.start(); s.wait()
    dump = lambda payload: json.loads(OutlookDetail.model_validate(payload).model_dump_json())
    return {"outlook.fixture.json": dump(s.outlook(None)), "outlook.feb2018.fixture.json": dump(s.outlook("2018-02"))}


if __name__ == "__main__":
    for name, payload in build().items():
        out = ROOT / "web" / "src" / "test" / name
        out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"Wrote {out} ({out.stat().st_size:,} bytes)")

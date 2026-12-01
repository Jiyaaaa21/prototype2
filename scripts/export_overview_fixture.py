"""
Write a real Overview payload (built from the Olist data) for the front-end tests:
web/src/test/overview.fixture.json. The front-end tests use real numbers, not invented ones.

Usage:  python scripts/export_overview_fixture.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.api.overview import build_overview_payload  # noqa: E402
from src.api.schemas import Overview  # noqa: E402
from src.data_pipeline import load_datasets  # noqa: E402

if __name__ == "__main__":
    payload = build_overview_payload(load_datasets(), "front-end-fixture")
    Overview.model_validate(payload)
    # API responses include declared optional fields as null; mirror that so tests see the real shape
    shaped = json.loads(Overview.model_validate(payload).model_dump_json())
    out = ROOT / "web" / "src" / "test" / "overview.fixture.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(shaped, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"Wrote {out} ({out.stat().st_size:,} bytes)")

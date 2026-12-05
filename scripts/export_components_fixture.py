"""
Write a real Business Components payload (built from the Olist data) for the front-end tests:
web/src/test/components.fixture.json.

Usage:  python scripts/export_components_fixture.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.api.components import build_components_payload  # noqa: E402
from src.api.schemas import Components  # noqa: E402
from src.data_pipeline import load_datasets  # noqa: E402

if __name__ == "__main__":
    payload = build_components_payload(load_datasets(), "front-end-fixture")
    shaped = json.loads(Components.model_validate(payload).model_dump_json())
    out = ROOT / "web" / "src" / "test" / "components.fixture.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(shaped, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"Wrote {out} ({out.stat().st_size:,} bytes)")

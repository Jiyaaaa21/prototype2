"""
Write real late-delivery payloads (built from the Olist data) for the front-end tests:
web/src/test/late.fixture.json (the page) and web/src/test/late.check.fixture.json (one checked order).

Usage:  python scripts/export_late_fixture.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.api import late as A  # noqa: E402
from src.api.schemas import Late, LateCheckRequest, LateCheckResult  # noqa: E402
from src.data_governance import schema as sc  # noqa: E402
from src.predict import late as L  # noqa: E402

CHECK = {"seller_state": "SP", "customer_state": "BA", "category": "bed_bath_table", "promised_days": 12}


def build():
    table, items, sellers = A.default_loader()
    res = L.evaluate(table)
    page = A.build_late_payload(res, A.compute_rankings(table, items, sellers), (sc.RELIABLE_WINDOW_START, sc.RELIABLE_WINDOW_END))
    check = A.check_order(res, LateCheckRequest(**CHECK))
    return (json.loads(Late.model_validate(page).model_dump_json()),
            json.loads(LateCheckResult.model_validate(check).model_dump_json()))


if __name__ == "__main__":
    page, check = build()
    out = ROOT / "web" / "src" / "test"
    out.mkdir(parents=True, exist_ok=True)
    for name, body in (("late.fixture.json", page), ("late.check.fixture.json", check)):
        (out / name).write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"Wrote {out / name}")

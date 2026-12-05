"""
Write real pricing-ideas payloads (built from the Olist data) for the front-end tests:
web/src/test/pricing.fixture.json (the page) and web/src/test/pricing.check.fixture.json (one "your own change" result).

Usage:  python scripts/export_pricing_fixture.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.api import pricing as P  # noqa: E402
from src.api.app import default_whatif_service  # noqa: E402
from src.api.schemas import PricingIdea, PricingRequest, PricingSetup  # noqa: E402

CHECK = PricingRequest(price_change_pct=-5.0)


def build():
    wi = default_whatif_service()
    wi.start()
    wi.wait()
    data = wi.business_data()
    return (json.loads(PricingSetup.model_validate(P.build_setup(data, P.compute_ideas(data))).model_dump_json()),
            json.loads(PricingIdea.model_validate(P.check(data, CHECK)).model_dump_json()))


if __name__ == "__main__":
    page, check = build()
    out = ROOT / "web" / "src" / "test"
    out.mkdir(parents=True, exist_ok=True)
    for name, body in (("pricing.fixture.json", page), ("pricing.check.fixture.json", check)):
        (out / name).write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"Wrote {out / name}")

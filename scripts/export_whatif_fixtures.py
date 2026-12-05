"""
Write real What-If payloads (built from the Olist data) for the front-end tests, in web/src/test/:
whatif.setup.fixture.json, whatif.product.fixture.json, whatif.result.fixture.json (one product, price +10%, a published
average reaction), whatif.business.fixture.json (whole business, 15% discount, no assumed reaction) and
whatif.portfolio.fixture.json.

Usage:  python scripts/export_whatif_fixtures.py
"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.assumptions import get_baseline_parameters  # noqa: E402
from config.evidence import TELLIS_1988  # noqa: E402
from src.api.schemas import (WhatIfPortfolio, WhatIfProduct, WhatIfRequest, WhatIfResult, WhatIfSetup)  # noqa: E402
from src.api.whatif import WhatIfService  # noqa: E402
from src.data_pipeline import load_datasets  # noqa: E402


def build() -> dict:
    s = WhatIfService(load_datasets, Path(tempfile.mkdtemp()))
    s.start()
    if not s.wait(300) or s.status()["state"] != "ready":
        raise SystemExit(f"What-If service not ready: {s.status()}")
    setup = s.setup()
    pid = setup["default_product_id"]
    cost = round(get_baseline_parameters()["seller_cost_rate"] * 100, 2)
    base = {"commission_pct": 20.0, "seller_cost_pct": cost}
    one = WhatIfRequest(**base, focus="product", product_id=pid, price_change_pct=10.0, elasticity=TELLIS_1988, name="Price +10%")
    biz = WhatIfRequest(**base, focus="business", discount_pct=15.0, name="15% discount")
    return {"setup": (setup, WhatIfSetup), "product": (s.product(pid), WhatIfProduct), "result": (s.run(one), WhatIfResult),
            "business": (s.run(biz), WhatIfResult), "portfolio": (s.portfolio(one), WhatIfPortfolio)}


if __name__ == "__main__":
    out = ROOT / "web" / "src" / "test"
    out.mkdir(parents=True, exist_ok=True)
    for name, (payload, model) in build().items():
        shaped = json.loads(model.model_validate(payload).model_dump_json())
        path = out / f"whatif.{name}.fixture.json"
        path.write_text(json.dumps(shaped, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"Wrote {path} ({path.stat().st_size:,} bytes)")

"""
Write real Dynamic Twin payloads (built from the Olist data) for the front-end tests, in web/src/test/:
dynamic.setup / result (the default scenario) / impact (ranked by combined effect) / compare (short list) / robust (default scenario) / experts (one added expert) / advice (default scenario)
.fixture.json.

Usage:  python scripts/export_dynamic_fixtures.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.api.dynamic import DynamicService  # noqa: E402
from src.api.schemas import (AdviceRequest, AdviceResult, CompareRequest, CompareResult, RobustResult, DynamicRequest, DynamicResult, DynSetup, ExpertsRequest, ExpertsResult,  # noqa: E402
                             ImpactRequest, ImpactResult)
from src.control.plant import monthly_baseline  # noqa: E402
from src.insights.kpi_ranking import monthly_operational_kpis  # noqa: E402
from src.data_pipeline import load_datasets  # noqa: E402


def build() -> dict:
    def load():
        data = load_datasets()
        return monthly_baseline(data), monthly_operational_kpis(data)
    s = DynamicService(load)
    s.start()
    if not s.wait(300) or s.status()["state"] != "ready":
        raise SystemExit(f"Dynamic twin not ready: {s.status()}")
    mine = [{"name": "Our category buyer", "elasticity": -1.2, "confidence": 0.7}]
    return {"setup": (s.setup(), DynSetup), "result": (s.run(DynamicRequest(name="Default scenario")), DynamicResult),
            "impact": (s.impact(ImpactRequest()), ImpactResult), "experts": (s.experts(ExpertsRequest(experts=mine)), ExpertsResult),
            "advice": (s.advice(AdviceRequest(experts=mine)), AdviceResult),
            "compare": (s.compare(CompareRequest()), CompareResult), "robust": (s.robust(AdviceRequest()), RobustResult)}


if __name__ == "__main__":
    out = ROOT / "web" / "src" / "test"
    out.mkdir(parents=True, exist_ok=True)
    for name, (payload, model) in build().items():
        shaped = json.loads(model.model_validate(payload).model_dump_json())
        path = out / f"dynamic.{name}.fixture.json"
        path.write_text(json.dumps(shaped, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"Wrote {path} ({path.stat().st_size:,} bytes)")

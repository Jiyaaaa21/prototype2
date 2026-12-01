"""
Run the Phase 5 driver analysis and print the results.

Usage:  python scripts/run_driver_analysis.py
Writes: data/outputs/driver_analysis.json (full output, including every effect and dependency)
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.analysis.drivers import build_order_frame  # noqa: E402
from src.analysis.ranking import analyse  # noqa: E402
from src.data_governance import schema as sc  # noqa: E402
from src.data_pipeline import load_datasets  # noqa: E402

N_BOOT = 2000


def main() -> int:
    d = load_datasets()
    frame = build_order_frame(d["orders"], d["items"], d["reviews"], d["customers"])
    out = analyse(frame, d["items"], n_boot=N_BOOT, provenance={
        "analysis_version": "drivers-1.0", "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "window": [sc.RELIABLE_WINDOW_START, sc.RELIABLE_WINDOW_END], "bootstrap_resamples": N_BOOT, "seed": 11})
    path = ROOT / "data" / "outputs" / "driver_analysis.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")

    for lens, title in (("overall", "WHAT MOVES NET SALES"), ("satisfaction", "WHAT MOVES CUSTOMER SATISFACTION")):
        print(f"\n=== {title} ===")
        for r in out["rankings"][lens]:
            lo, hi = r["measure"]["ci"]
            print(f"{r['rank']}. {r['name']:<28} {r['impact_level']:<20} {r['measure']['estimate']:+.3f} "
                  f"[{lo:+.3f}, {hi:+.3f}]  ({r['evidence']})")
    print("\n=== INDIRECT LINKS TO NET SALES ===")
    for p in out["indirect_paths"]:
        print(("supported   " if p["supported"] else "UNSUPPORTED ") + " -> ".join(p["chain"])
              + ("" if p["supported"] else f"   (weakest link: {p['weakest_link']}, {p['weakest_kind']})"))
    print(f"\nFull output: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

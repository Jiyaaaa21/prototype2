"""
Write the Ask Your Business Twin fixtures for the front-end tests. The answers are built from the real page fixtures
(the same payloads the other pages show), so no data files are needed.

Usage:  python scripts/export_ask_fixture.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.api.ask import AskService  # noqa: E402

TEST = ROOT / "web" / "src" / "test"
SOURCE_FILES = {"overview": "overview", "performance": "performance", "components": "components", "predictive": "predictive",
                "late": "late", "actions": "actions", "pricing": "pricing"}


def service() -> AskService:
    return AskService({k: (lambda f=f: json.loads((TEST / f"{f}.fixture.json").read_text(encoding="utf-8"))) for k, f in SOURCE_FILES.items()})


def build():
    s = service()
    return {"ask.catalog.fixture.json": s.catalog(),
            "ask.answer.fixture.json": s.ask("Why did sales drop?", None),
            "ask.notsure.fixture.json": s.ask("What is the weather like?", None)}


if __name__ == "__main__":
    for name, body in build().items():
        (TEST / name).write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"Wrote {TEST / name}")

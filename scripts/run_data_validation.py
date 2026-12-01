"""
Validate the Olist data and regenerate the governance docs.

Usage:  python scripts/run_data_validation.py
Writes: data/outputs/validation_report.json
        docs/data_dictionary.md, docs/metric_availability.md, docs/data_validation_report.md
"""
import sys
from pathlib import Path

# Allow running directly (python scripts/run_data_validation.py) without PYTHONPATH.
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.settings import DATA_DIR  # noqa: E402
from src.data_governance import docs  # noqa: E402
from src.data_governance.validator import DatasetValidator  # noqa: E402


def write(path: Path, text: str) -> None:
    """UTF-8 with LF line endings on every platform (the docs contain non-ASCII characters)."""
    path.write_text(text, encoding="utf-8", newline="\n")


def main() -> int:
    report = DatasetValidator.from_directory(DATA_DIR).validate()
    report.to_json(ROOT / "data" / "outputs" / "validation_report.json")
    write(ROOT / "docs" / "data_dictionary.md", docs.render_data_dictionary())
    write(ROOT / "docs" / "metric_availability.md", docs.render_metric_catalog())
    write(ROOT / "docs" / "data_validation_report.md", docs.render_validation_report(report))
    print(f"Validation {'PASSED' if report.passed else 'FAILED'}: {report.summary()}")
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""
Start the CostTwin API.

Usage:  python scripts/run_api.py            (http://127.0.0.1:8000, docs at /docs)
The overview is computed in the background after start-up; /api/status shows progress.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import uvicorn  # noqa: E402

if __name__ == "__main__":
    uvicorn.run("src.api.app:app", host="127.0.0.1", port=8000, log_level="info")

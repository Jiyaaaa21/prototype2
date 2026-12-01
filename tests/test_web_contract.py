"""
Keeps the front end and the API in step:
  * web/openapi.json must equal the schema the API serves right now
    (regenerate with `python scripts/export_openapi.py`, then `npm run gen:api` in web/);
  * the front-end test fixture must satisfy the API's response model and, with the data
    present, equal what the API would build today (regenerate with
    `python scripts/export_overview_fixture.py`).
"""
import json
from pathlib import Path

import pytest

from scripts.export_openapi import schema_text
from src.api.schemas import Overview

WEB = Path(__file__).resolve().parent.parent / "web"
FIXTURE = WEB / "src" / "test" / "overview.fixture.json"


def test_openapi_file_matches_the_api():
    committed = (WEB / "openapi.json").read_text(encoding="utf-8")
    assert committed == schema_text(), "web/openapi.json is stale: run python scripts/export_openapi.py, then npm run gen:api"


def test_generated_typescript_mentions_every_model():
    ts = (WEB / "src" / "api" / "schema.d.ts").read_text(encoding="utf-8")
    spec = json.loads((WEB / "openapi.json").read_text(encoding="utf-8"))
    missing = [name for name in spec["components"]["schemas"] if f"{name}:" not in ts]
    assert not missing, f"web/src/api/schema.d.ts is stale (missing {missing}): run npm run gen:api in web/"


def test_fixture_satisfies_the_response_model():
    Overview.model_validate(json.loads(FIXTURE.read_text(encoding="utf-8")))


@pytest.mark.needs_data
def test_fixture_equals_what_the_api_builds_today():
    from src.api.overview import build_overview_payload
    from src.data_pipeline import load_datasets
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    fresh = json.loads(Overview.model_validate(build_overview_payload(load_datasets(), "x")).model_dump_json())
    for payload in (fixture, fresh):                       # fields that legitimately differ between runs
        payload["meta"].pop("generated_at"); payload["meta"].pop("dataset_fingerprint")
    assert fixture == fresh, "the front-end fixture is stale: run python scripts/export_overview_fixture.py"

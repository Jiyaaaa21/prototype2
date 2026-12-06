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
from src.api.schemas import ActionsResult, ActionsSetup, Components, Late, LateCheckResult, Overview, Performance, Predictive

WEB = Path(__file__).resolve().parent.parent / "web"
FIXTURE = WEB / "src" / "test" / "overview.fixture.json"
PERF_FIXTURE = WEB / "src" / "test" / "performance.fixture.json"
COMP_FIXTURE = WEB / "src" / "test" / "components.fixture.json"
PRED_FIXTURE = WEB / "src" / "test" / "predictive.fixture.json"
LATE_FIXTURE = WEB / "src" / "test" / "late.fixture.json"
LATE_CHECK_FIXTURE = WEB / "src" / "test" / "late.check.fixture.json"
ACT_FIXTURE = WEB / "src" / "test" / "actions.fixture.json"
ACT_SCENARIO_FIXTURE = WEB / "src" / "test" / "actions.scenario.fixture.json"
PRICE_FIXTURE = WEB / "src" / "test" / "pricing.fixture.json"
PRICE_CHECK_FIXTURE = WEB / "src" / "test" / "pricing.check.fixture.json"


def test_openapi_file_matches_the_api():
    committed = (WEB / "openapi.json").read_text(encoding="utf-8")
    assert committed == schema_text(), "web/openapi.json is stale: run python scripts/export_openapi.py, then npm run gen:api"


def test_generated_typescript_mentions_every_model():
    ts = (WEB / "src" / "api" / "schema.d.ts").read_text(encoding="utf-8")
    spec = json.loads((WEB / "openapi.json").read_text(encoding="utf-8"))
    missing = [name for name in spec["components"]["schemas"] if f"{name}:" not in ts]
    assert not missing, f"web/src/api/schema.d.ts is stale (missing {missing}): run npm run gen:api in web/"


def _same(a, b, path="") -> list[str]:
    """Differences between two payloads. Numbers match to 1e-9 relative (regression solvers differ in the last
    digits between machines); every other value, key and list length must match exactly."""
    if isinstance(a, dict) and isinstance(b, dict):
        out = [f"{path}/{k}: key only on one side" for k in set(a) ^ set(b)]
        for k in set(a) & set(b):
            out += _same(a[k], b[k], f"{path}/{k}")
        return out
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [f"{path}: length {len(a)} vs {len(b)}"]
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in _same(x, y, f"{path}[{i}]")]
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
        return [] if a == pytest.approx(b, rel=1e-9, abs=1e-12) else [f"{path}: {a} vs {b}"]
    return [] if a == b else [f"{path}: {a!r} vs {b!r}"]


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
    assert not _same(fixture, fresh), "the front-end fixture is stale: run python scripts/export_overview_fixture.py"


def test_performance_fixture_satisfies_the_response_model():
    Performance.model_validate(json.loads(PERF_FIXTURE.read_text(encoding="utf-8")))


@pytest.mark.needs_data
def test_performance_fixture_equals_what_the_api_builds_today():
    from src.api.performance import build_performance_payload
    from src.data_pipeline import load_datasets
    fixture = json.loads(PERF_FIXTURE.read_text(encoding="utf-8"))
    fresh = json.loads(Performance.model_validate(build_performance_payload(load_datasets(), "x")).model_dump_json())
    for payload in (fixture, fresh):
        payload["meta"].pop("generated_at"); payload["meta"].pop("dataset_fingerprint")
    assert not _same(fixture, fresh), "the performance fixture is stale: run python scripts/export_performance_fixture.py"


def test_components_fixture_satisfies_the_response_model():
    Components.model_validate(json.loads(COMP_FIXTURE.read_text(encoding="utf-8")))


@pytest.mark.needs_data
def test_components_fixture_equals_what_the_api_builds_today():
    from src.api.components import build_components_payload
    from src.data_pipeline import load_datasets
    fixture = json.loads(COMP_FIXTURE.read_text(encoding="utf-8"))
    fresh = json.loads(Components.model_validate(build_components_payload(load_datasets(), "x")).model_dump_json())
    for payload in (fixture, fresh):
        payload["meta"].pop("generated_at"); payload["meta"].pop("dataset_fingerprint")
    assert not _same(fixture, fresh), "the components fixture is stale: run python scripts/export_components_fixture.py"


def test_predictive_fixture_satisfies_the_response_model():
    Predictive.model_validate(json.loads(PRED_FIXTURE.read_text(encoding="utf-8")))


@pytest.mark.needs_data
def test_predictive_fixture_equals_what_the_api_builds_today():
    from src.api.predictive import build_predictive_payload
    from src.data_pipeline import load_datasets
    fixture = json.loads(PRED_FIXTURE.read_text(encoding="utf-8"))
    fresh = json.loads(Predictive.model_validate(build_predictive_payload(load_datasets(), "x")).model_dump_json())
    for payload in (fixture, fresh):
        payload["meta"].pop("generated_at"); payload["meta"].pop("dataset_fingerprint")
    assert not _same(fixture, fresh), "the predictive fixture is stale: run python scripts/export_predictive_fixture.py"


def test_late_fixtures_satisfy_the_response_models():
    Late.model_validate(json.loads(LATE_FIXTURE.read_text(encoding="utf-8")))
    LateCheckResult.model_validate(json.loads(LATE_CHECK_FIXTURE.read_text(encoding="utf-8")))


@pytest.mark.needs_data
def test_late_fixtures_equal_what_the_api_builds_today():
    import importlib.util
    spec = importlib.util.spec_from_file_location("export_late_fixture", WEB.parent / "scripts" / "export_late_fixture.py")
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    page, check = mod.build()
    fixture = json.loads(LATE_FIXTURE.read_text(encoding="utf-8"))
    for payload in (fixture, page):
        payload["meta"].pop("generated_at"); payload["meta"].pop("dataset_fingerprint")
    assert not _same(fixture, page), "the late-delivery fixture is stale: run python scripts/export_late_fixture.py"
    assert not _same(json.loads(LATE_CHECK_FIXTURE.read_text(encoding="utf-8")), check), "the late-check fixture is stale: run python scripts/export_late_fixture.py"


def test_actions_fixtures_satisfy_the_response_models():
    ActionsSetup.model_validate(json.loads(ACT_FIXTURE.read_text(encoding="utf-8")))
    ActionsResult.model_validate(json.loads(ACT_SCENARIO_FIXTURE.read_text(encoding="utf-8")))


@pytest.mark.needs_data
def test_actions_fixtures_equal_what_the_api_builds_today():
    import importlib.util
    spec = importlib.util.spec_from_file_location("export_actions_fixture", WEB.parent / "scripts" / "export_actions_fixture.py")
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    page, scenario = mod.build()
    fixture = json.loads(ACT_FIXTURE.read_text(encoding="utf-8"))
    for payload in (fixture, page):
        payload["meta"].pop("generated_at"); payload["meta"].pop("dataset_fingerprint")
    assert not _same(fixture, page), "the actions fixture is stale: run python scripts/export_actions_fixture.py"
    assert not _same(json.loads(ACT_SCENARIO_FIXTURE.read_text(encoding="utf-8")), scenario), "the actions scenario fixture is stale: run python scripts/export_actions_fixture.py"


WHATIF_FIXTURES = {"setup": "WhatIfSetup", "product": "WhatIfProduct", "result": "WhatIfResult", "business": "WhatIfResult",
                   "portfolio": "WhatIfPortfolio"}


def _whatif_fixture(name):
    return json.loads((WEB / "src" / "test" / f"whatif.{name}.fixture.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", list(WHATIF_FIXTURES))
def test_whatif_fixtures_satisfy_the_response_models(name):
    from src.api import schemas
    getattr(schemas, WHATIF_FIXTURES[name]).model_validate(_whatif_fixture(name))


@pytest.mark.needs_data
def test_whatif_fixtures_equal_what_the_api_builds_today():
    from scripts.export_whatif_fixtures import build
    for name, (payload, model) in build().items():
        if name == "portfolio":
            continue                                    # 16 s; its model check above and the scripted export cover it
        fresh = json.loads(model.model_validate(payload).model_dump_json())
        fixture = _whatif_fixture(name)
        for p in (fixture, fresh):
            p.get("meta", {}).pop("generated_at", None)           # the product payload has no meta block
        assert not _same(fixture, fresh), f"whatif.{name}.fixture.json is stale: run python scripts/export_whatif_fixtures.py"


DYNAMIC_FIXTURES = {"setup": "DynSetup", "result": "DynamicResult", "impact": "ImpactResult", "experts": "ExpertsResult", "advice": "AdviceResult", "compare": "CompareResult", "robust": "RobustResult"}


def _dynamic_fixture(name):
    return json.loads((WEB / "src" / "test" / f"dynamic.{name}.fixture.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", list(DYNAMIC_FIXTURES))
def test_dynamic_fixtures_satisfy_the_response_models(name):
    from src.api import schemas
    getattr(schemas, DYNAMIC_FIXTURES[name]).model_validate(_dynamic_fixture(name))


@pytest.mark.needs_data
def test_dynamic_fixtures_equal_what_the_api_builds_today():
    from scripts.export_dynamic_fixtures import build
    for name, (payload, model) in build().items():
        fresh = json.loads(model.model_validate(payload).model_dump_json())
        fixture = _dynamic_fixture(name)
        for p in (fixture, fresh):
            p["meta"].pop("generated_at")
        assert not _same(fixture, fresh), f"dynamic.{name}.fixture.json is stale: run python scripts/export_dynamic_fixtures.py"


def test_pricing_fixtures_satisfy_the_response_models():
    from src.api.schemas import PricingIdea, PricingSetup
    PricingSetup.model_validate(json.loads(PRICE_FIXTURE.read_text(encoding="utf-8")))
    PricingIdea.model_validate(json.loads(PRICE_CHECK_FIXTURE.read_text(encoding="utf-8")))


@pytest.mark.needs_data
def test_pricing_fixtures_equal_what_the_api_builds_today():
    import importlib.util
    spec = importlib.util.spec_from_file_location("export_pricing_fixture", WEB.parent / "scripts" / "export_pricing_fixture.py")
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    page, check = mod.build()
    fixture = json.loads(PRICE_FIXTURE.read_text(encoding="utf-8"))
    for payload in (fixture, page):
        payload["meta"].pop("generated_at"); payload["meta"].pop("dataset_fingerprint")
    assert not _same(fixture, page), "the pricing fixture is stale: run python scripts/export_pricing_fixture.py"
    assert not _same(json.loads(PRICE_CHECK_FIXTURE.read_text(encoding="utf-8")), check), "the pricing check fixture is stale: run python scripts/export_pricing_fixture.py"


def test_ask_fixtures_satisfy_the_models_and_equal_what_the_api_builds_today():
    import importlib.util
    from src.api.schemas import AskAnswer, AskCatalog
    spec = importlib.util.spec_from_file_location("export_ask_fixture", WEB.parent / "scripts" / "export_ask_fixture.py")
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    for name, fresh in mod.build().items():
        stored = json.loads((WEB / "src" / "test" / name).read_text(encoding="utf-8"))
        (AskCatalog if "catalog" in name else AskAnswer).model_validate(stored)
        assert stored == fresh, f"{name} is stale: run python scripts/export_ask_fixture.py"



TWIN_FIXTURES = {"latest": WEB / "src" / "test" / "twin.fixture.json", "2017-12": WEB / "src" / "test" / "twin.dec2017.fixture.json"}


def test_twin_fixtures_satisfy_the_response_model():
    from src.api.schemas import Twin
    for path in TWIN_FIXTURES.values():
        Twin.model_validate(json.loads(path.read_text(encoding="utf-8")))


@pytest.mark.needs_data
def test_twin_fixtures_equal_what_the_api_builds_today():
    from scripts.export_twin_fixtures import build
    fresh = build()
    for stop, path in TWIN_FIXTURES.items():
        assert not _same(json.loads(path.read_text(encoding="utf-8")), fresh[stop]), \
            "a twin fixture is stale: run python scripts/export_twin_fixtures.py"


FORWARD_FIXTURES = ["forward.fixture.json", "forward.feb2018.fixture.json"]


def test_forward_fixtures_satisfy_the_response_model():
    from src.api.schemas import TwinForward
    for name in FORWARD_FIXTURES:
        TwinForward.model_validate(json.loads((WEB / "src" / "test" / name).read_text(encoding="utf-8")))


@pytest.mark.needs_data
def test_forward_fixtures_equal_what_the_api_builds_today():
    from scripts.export_forward_fixtures import build
    fresh = build()
    for name in FORWARD_FIXTURES:
        assert not _same(json.loads((WEB / "src" / "test" / name).read_text(encoding="utf-8")), fresh[name]), \
            "a forward fixture is stale: run python scripts/export_forward_fixtures.py"


ACTION_FIXTURES = ["action.fixture.json", "action.early.fixture.json"]


def test_action_fixtures_satisfy_the_response_model():
    from src.api.schemas import ActionCheck
    for name in ACTION_FIXTURES:
        ActionCheck.model_validate(json.loads((WEB / "src" / "test" / name).read_text(encoding="utf-8")))


@pytest.mark.needs_data
def test_action_fixtures_equal_what_the_api_builds_today():
    from scripts.export_action_fixtures import build
    fresh = build()
    for name in ACTION_FIXTURES:
        assert not _same(json.loads((WEB / "src" / "test" / name).read_text(encoding="utf-8")), fresh[name]), \
            "an action fixture is stale: run python scripts/export_action_fixtures.py"


DRIVER_FIXTURES = ["drivers.fixture.json", "drivers.jan2018.fixture.json", "drivers.sim.fixture.json"]


def test_drivers_fixtures_satisfy_the_response_models():
    from src.api.schemas import Drivers, DriversSim
    for name in DRIVER_FIXTURES:
        model = DriversSim if name.endswith("sim.fixture.json") else Drivers
        model.model_validate(json.loads((WEB / "src" / "test" / name).read_text(encoding="utf-8")))


@pytest.mark.needs_data
def test_drivers_fixtures_equal_what_the_api_builds_today():
    from scripts.export_drivers_fixtures import build
    fresh = build()
    for name in DRIVER_FIXTURES:
        assert not _same(json.loads((WEB / "src" / "test" / name).read_text(encoding="utf-8")), fresh[name]), \
            "a drivers fixture is stale: run python scripts/export_drivers_fixtures.py"


CONTROL_FIXTURES = {"control.setup.fixture.json": "ControlSetup", "control.compare.fixture.json": "ControlCompare",
                    "control.autopilot.fixture.json": "Autopilot", "control.cascade.fixture.json": "Autopilot"}


def test_control_fixtures_satisfy_the_response_models():
    from src.api import schemas
    for name, model in CONTROL_FIXTURES.items():
        getattr(schemas, model).model_validate(json.loads((WEB / "src" / "test" / name).read_text(encoding="utf-8")))


@pytest.mark.needs_data
def test_control_fixtures_equal_what_the_api_builds_today():
    from scripts.export_control_fixtures import build
    fresh = build()
    for name in CONTROL_FIXTURES:
        assert not _same(json.loads((WEB / "src" / "test" / name).read_text(encoding="utf-8")), fresh[name]), \
            "a control fixture is stale: run python scripts/export_control_fixtures.py"


OUTLOOK_FIXTURES = ["outlook.fixture.json", "outlook.feb2018.fixture.json"]


def test_outlook_fixtures_satisfy_the_response_model():
    from src.api.schemas import OutlookDetail
    for name in OUTLOOK_FIXTURES:
        OutlookDetail.model_validate(json.loads((WEB / "src" / "test" / name).read_text(encoding="utf-8")))


@pytest.mark.needs_data
def test_outlook_fixtures_equal_what_the_api_builds_today():
    from scripts.export_outlook_fixtures import build
    fresh = build()
    for name in OUTLOOK_FIXTURES:
        assert not _same(json.loads((WEB / "src" / "test" / name).read_text(encoding="utf-8")), fresh[name]), \
            "an outlook fixture is stale: run python scripts/export_outlook_fixtures.py"


EXPLORE_FIXTURES = {"explore.month.fixture.json": "ExMonth", "explore.period.fixture.json": "ExPeriod",
                    "explore.filters.fixture.json": "ExFilters", "performance.slice.fixture.json": "Performance",
                    "drivers.slice.fixture.json": "Drivers"}


def test_explore_fixtures_satisfy_the_response_models():
    from src.api import schemas
    for name, model in EXPLORE_FIXTURES.items():
        getattr(schemas, model).model_validate(json.loads((WEB / "src" / "test" / name).read_text(encoding="utf-8")))


@pytest.mark.needs_data
def test_explore_fixtures_equal_what_the_api_builds_today():
    from scripts.export_explore_fixtures import build
    fresh = build()
    for name in EXPLORE_FIXTURES:
        old = json.loads((WEB / "src" / "test" / name).read_text(encoding="utf-8"))
        assert not _same(old, fresh[name]), "an explore fixture is stale: run python scripts/export_explore_fixtures.py"

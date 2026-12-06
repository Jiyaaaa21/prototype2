"""FastAPI application. Run with:  python scripts/run_api.py"""
from __future__ import annotations

import logging
import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from config.settings import DATA_DIR
from src.api.overview import API_VERSION, DRIVERS_VERSION, build_overview_payload
from src.api.components import build_components_payload
from src.api.actions import ActionsService
from src.api.pricing import IdeasService
from src.api.ask import AskService
from src.api.late import LateService, default_loader as late_loader
from src.api.performance import build_performance_payload
from src.api.predictive import build_predictive_payload
from src.api.schemas import (AskAnswer, AskCatalog, Autopilot, OutlookDetail, ExFilters, ExMonth, ExPeriod, AutopilotRequest, ControlCompare, ControlCompareRequest, ControlSetup, Drivers, DriversSim, DriversSimRequest, Twin, TwinForward, TwinForwardRequest, ActionCheck, ActionCheckRequest, AskRequest, PricingIdea, PricingRequest, PricingSetup, ActionsRequest, ActionsResult, ActionsSetup, Components, Overview, Late, LateCheckRequest, LateCheckResult, Performance, Predictive, Status, CompareRequest, CompareResult, RobustResult, AdviceRequest, AdviceResult, DynamicRequest, DynamicResult, DynSetup, ExpertsRequest, ExpertsResult, ImpactRequest, ImpactResult, WhatIfPortfolio, WhatIfProduct, WhatIfReport,
                             WhatIfRequest, WhatIfResult, WhatIfSetup)
from src.api.service import NotReady, OverviewService, dataset_fingerprint
from src.api.plain import PLAIN_VERSION
from src.api.dynamic import DYNAMIC_VERSION, BadInput, DynamicService
from src.api.twin import TWIN_VERSION, TwinService, build_twin_bundle, build_twin_core, build_clock_overviews
from src.api.twin_forward import BadForward, ForwardService
from src.api.drivers import DriversService
from src.api.control import BadControl, ControlService
from src.api.explore import BadExplore, ExploreService
from src.api.whatif import WHATIF_VERSION, WhatIfService
from src.assessment.rules import RULES_VERSION
from src.kpi.engine import FORMULA_VERSION
from src.kpi.performance import PERFORMANCE_VERSION
from src.predict.outlook import OUTLOOK_VERSION

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]
VERSIONS = {"api": API_VERSION, "kpi": FORMULA_VERSION, "health": RULES_VERSION, "drivers": DRIVERS_VERSION,
            "performance": PERFORMANCE_VERSION, "components": "comp-1.1", "whatif": WHATIF_VERSION, "dynamic": DYNAMIC_VERSION, "plain": PLAIN_VERSION,
            "predict": OUTLOOK_VERSION, "predict_page": "pred-1.3", "twin": TWIN_VERSION}


log = logging.getLogger(__name__)
STEP_WAIT = 120          # seconds each later service gets before the next one starts
FIRST_WAIT = 600          # seconds the other services wait for the twin and Overview before starting anyway


def _service(builder, cache_name: str) -> OverviewService:
    def build(fingerprint: str) -> dict:
        from src.data_pipeline import load_shared as load_datasets       # lazily; one read shared by every service
        return builder(load_datasets(), fingerprint)

    return OverviewService(build=build, fingerprint=lambda: dataset_fingerprint(Path(DATA_DIR), VERSIONS),
                           cache_path=ROOT / "data" / "outputs" / "api_cache" / cache_name)


def default_service() -> OverviewService:
    return _service(build_overview_payload, "overview.json")


def default_performance_service() -> OverviewService:
    return _service(build_performance_payload, "performance.json")


def default_components_service() -> OverviewService:
    return _service(build_components_payload, "components.json")


def default_predictive_service() -> OverviewService:
    return _service(build_predictive_payload, "predictive.json")


def default_late_service() -> LateService:
    return LateService(late_loader)


def default_actions_service() -> ActionsService:
    return ActionsService(late_loader)


def default_whatif_service() -> WhatIfService:
    from config.settings import REPORT_DIR

    def load() -> dict:
        from src.data_pipeline import load_shared as load_datasets
        return load_datasets()
    return WhatIfService(load, REPORT_DIR)


def default_twin_service() -> TwinService:
    return TwinService(_service(build_twin_core, "twin.json"), _service(build_clock_overviews, "twin_overviews.json"))


def default_forward_service() -> ForwardService:
    def load() -> dict:
        from src.data_pipeline import load_shared as load_datasets
        return load_datasets()
    from src.api.dynamic import default_elasticity
    return ForwardService(load, default_elasticity)


def default_drivers_service() -> DriversService:
    def load() -> dict:
        from src.data_pipeline import load_shared as load_datasets
        return load_datasets()
    from src.api.dynamic import default_elasticity
    return DriversService(load, default_elasticity)


def default_control_service() -> ControlService:
    def load() -> dict:
        from src.data_pipeline import load_shared as load_datasets
        return load_datasets()
    from src.api.dynamic import default_elasticity
    return ControlService(load, default_elasticity)


def default_explore_service() -> ExploreService:
    def load() -> dict:
        from src.data_pipeline import load_shared
        return load_shared()
    return ExploreService(load)


def default_dynamic_service() -> DynamicService:
    def load():
        from src.control.plant import monthly_baseline
        from src.data_pipeline import load_shared as load_datasets
        from src.insights.kpi_ranking import monthly_operational_kpis
        data = load_datasets()
        return monthly_baseline(data), monthly_operational_kpis(data)
    return DynamicService(load)


def create_app(service: OverviewService | None = None, cors_origins: list[str] | None = None,
               performance_service: OverviewService | None = None,
               components_service: OverviewService | None = None,
               predictive_service: OverviewService | None = None,
               late_service: LateService | None = None,
               actions_service: ActionsService | None = None,
               ideas_service: IdeasService | None = None,
               ask_service: AskService | None = None,
               whatif_service: WhatIfService | None = None,
               dynamic_service: DynamicService | None = None,
               twin_service: TwinService | None = None,
               forward_service: ForwardService | None = None,
               drivers_service: DriversService | None = None,
               control_service: ControlService | None = None,
               explore_service: ExploreService | None = None) -> FastAPI:
    svc = service or default_service()
    # With an injected overview service (tests) the performance service is only built if given, so nothing runs unasked.
    perf = performance_service if performance_service is not None else (default_performance_service() if service is None else None)
    comps = components_service if components_service is not None else (default_components_service() if service is None else None)
    pred = predictive_service if predictive_service is not None else (default_predictive_service() if service is None else None)
    late = late_service if late_service is not None else (default_late_service() if service is None else None)
    acts = actions_service if actions_service is not None else (default_actions_service() if service is None else None)
    wi = whatif_service if whatif_service is not None else (default_whatif_service() if service is None else None)
    dyn = dynamic_service if dynamic_service is not None else (default_dynamic_service() if service is None else None)
    twin = twin_service if twin_service is not None else (default_twin_service() if service is None else None)
    fwd = forward_service if forward_service is not None else (default_forward_service() if service is None else None)
    drv = drivers_service if drivers_service is not None else (default_drivers_service() if service is None else None)
    ctl = control_service if control_service is not None else (default_control_service() if service is None else None)
    exp = explore_service if explore_service is not None else (default_explore_service() if service is None else None)
    ideas = ideas_service if ideas_service is not None else (IdeasService(wi) if wi is not None and service is None else None)
    sources = {"overview": svc.overview, **{k: fn for k, fn in (("performance", perf and perf.overview), ("components", comps and comps.overview),
               ("predictive", pred and pred.overview), ("late", late and late.late), ("actions", acts and acts.setup),
               ("pricing", ideas and ideas.setup)) if fn}}
    ask = ask_service if ask_service is not None else AskService(sources)
    origins = cors_origins if cors_origins is not None else (
        [o.strip() for o in os.environ["BIZTWIN_CORS_ORIGINS"].split(",") if o.strip()]
        if os.environ.get("BIZTWIN_CORS_ORIGINS") else DEFAULT_ORIGINS)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        # The twin clock and the Overview gate the first screen: build them first, alone, then start the rest.
        # On a laptop every build at once fights for the same cores and nothing is ready for minutes.
        first = [x for x in (twin, svc) if x is not None]
        # The rest start one at a time, quickest pages first. Started together they share the same cores and the
        # light pages (month by month, PI Control) wait behind the heavy builds for minutes on a laptop.
        rest = [x for x in (dyn, ctl, exp, fwd, drv, perf, pred, late, acts, wi, ideas, comps) if x is not None]
        for x in first:
            x.start()

        def wait_for(x, seconds: float) -> None:
            ready = getattr(x, "wait_ready", None) or getattr(x, "wait", None)
            if ready is not None:
                ready(seconds)

        def later() -> None:
            for x in first:
                wait_for(x, FIRST_WAIT)
            for x in rest:
                try:
                    x.start()
                    wait_for(x, STEP_WAIT)        # a slow build keeps going; the next one starts after this cap
                except Exception:
                    log.exception("starting %s failed", type(x).__name__)
            if twin is not None and hasattr(twin, "start_history"):
                twin.start_history()
        threading.Thread(target=later, name="staged-start", daemon=True).start()
        yield

    app = FastAPI(title="CostTwin API", version=API_VERSION, lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET"], allow_headers=["*"])
    app.state.service = svc
    app.state.performance_service = perf
    app.state.components_service = comps
    app.state.predictive_service = pred
    app.state.late_service = late
    app.state.actions_service = acts
    app.state.ideas_service = ideas
    app.state.ask_service = ask
    app.state.whatif_service = wi
    app.state.dynamic_service = dyn
    app.state.twin_service = twin
    app.state.forward_service = fwd
    app.state.drivers_service = drv
    app.state.control_service = ctl
    app.state.explore_service = exp

    @app.get("/api/status", response_model=Status, tags=["system"])
    def status() -> Status:
        return Status(api_version=API_VERSION, **svc.status())

    @app.get("/api/overview", response_model=Overview, tags=["overview"],
             responses={503: {"model": Status, "description": "Still preparing"},
                        500: {"model": Status, "description": "Preparation failed"}})
    def overview(as_of: str | None = Query(None, pattern=r"^(\d{4}-\d{2}|latest)$",
                                           description="Twin clock month (YYYY-MM). Omit, or 'latest', for everything known.")):
        if as_of not in (None, "latest"):
            return service_call(twin, "live twin", lambda s: s.overview(as_of))
        try:
            return svc.overview()
        except NotReady as nr:
            body = Status(state=nr.state, detail=nr.detail, api_version=API_VERSION).model_dump()
            return JSONResponse(status_code=503 if nr.state == "preparing" else 500, content=body)

    @app.get("/api/performance", response_model=Performance, tags=["performance"],
             responses={503: {"model": Status, "description": "Still preparing"},
                        500: {"model": Status, "description": "Preparation failed"}})
    def performance(category: str | None = Query(None, max_length=80), customer_state: str | None = Query(None, max_length=2),
                    seller_state: str | None = Query(None, max_length=2)):
        if category or customer_state or seller_state:
            fp = dataset_fingerprint(Path(DATA_DIR), VERSIONS)
            return service_call(exp, "explore", lambda s: s.performance(category, customer_state, seller_state, fp))
        if perf is None:
            body = Status(state="failed", detail="The performance service is not configured.", api_version=API_VERSION)
            return JSONResponse(status_code=500, content=body.model_dump())
        try:
            return perf.overview()
        except NotReady as nr:
            body = Status(state=nr.state, detail=nr.detail, api_version=API_VERSION).model_dump()
            return JSONResponse(status_code=503 if nr.state == "preparing" else 500, content=body)

    @app.get("/api/components", response_model=Components, tags=["components"],
             responses={503: {"model": Status, "description": "Still preparing"},
                        500: {"model": Status, "description": "Preparation failed"}})
    def components():
        if comps is None:
            body = Status(state="failed", detail="The components service is not configured.", api_version=API_VERSION)
            return JSONResponse(status_code=500, content=body.model_dump())
        try:
            return comps.overview()
        except NotReady as nr:
            body = Status(state=nr.state, detail=nr.detail, api_version=API_VERSION).model_dump()
            return JSONResponse(status_code=503 if nr.state == "preparing" else 500, content=body)

    @app.get("/api/predictive", response_model=Predictive, tags=["predictive"],
             responses={503: {"model": Status, "description": "Still preparing"},
                        500: {"model": Status, "description": "Preparation failed"}})
    def predictive():
        if pred is None:
            body = Status(state="failed", detail="The predictive service is not configured.", api_version=API_VERSION)
            return JSONResponse(status_code=500, content=body.model_dump())
        try:
            return pred.overview()
        except NotReady as nr:
            body = Status(state=nr.state, detail=nr.detail, api_version=API_VERSION).model_dump()
            return JSONResponse(status_code=503 if nr.state == "preparing" else 500, content=body)

    def service_call(svc_, label, fn):
        """Run one live action and translate its failure modes into plain JSON bodies."""
        if svc_ is None:
            return JSONResponse(status_code=500, content=Status(state="failed", detail=f"The {label} service is not configured.", api_version=API_VERSION).model_dump())
        try:
            return fn(svc_)
        except NotReady as nr:
            body = Status(state=nr.state, detail=nr.detail, api_version=API_VERSION).model_dump()
            return JSONResponse(status_code=503 if nr.state == "preparing" else 500, content=body)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc.args[0]))
        except (BadInput, BadForward, BadControl, BadExplore) as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        except RuntimeError as exc:
            raise HTTPException(status_code=500, detail=str(exc))

    def whatif_call(fn):
        return service_call(wi, "what-if", fn)

    def dynamic_call(fn):
        return service_call(dyn, "dynamic twin", fn)

    errors = {503: {"model": Status, "description": "Still preparing"}, 500: {"model": Status, "description": "Failed"}}

    @app.get("/api/twin", response_model=Twin, tags=["twin"], responses={**errors, 404: {"description": "Not a clock month"}})
    def twin_state(as_of: str | None = Query(None, pattern=r"^(\d{4}-\d{2}|latest)$",
                                             description="Twin clock month (YYYY-MM). Omit, or 'latest', for everything known.")):
        return service_call(twin, "live twin", lambda s: s.twin(as_of))

    @app.get("/api/predictive/outlook", response_model=OutlookDetail, tags=["predictive"], responses={**errors, 404: {"description": "Not a clock month"}})
    def predictive_outlook(as_of: str | None = Query(None, pattern=r"^(\d{4}-\d{2}|latest)$")):
        return service_call(fwd, "outlook", lambda s: s.outlook(as_of))

    @app.post("/api/twin/forward", response_model=TwinForward, tags=["twin"], responses={**errors, 404: {"description": "Not a clock month"}})
    def twin_forward(req: TwinForwardRequest):
        return service_call(fwd, "forward simulation", lambda s: s.run(req))

    @app.post("/api/twin/action-check", response_model=ActionCheck, tags=["twin"], responses={**errors, 404: {"description": "Not a clock month"}})
    def twin_action_check(req: ActionCheckRequest):
        return service_call(fwd, "forward simulation", lambda s: s.check(req))

    @app.get("/api/performance/drivers", response_model=Drivers, tags=["performance"], responses={**errors, 404: {"description": "Not a clock month"}})
    def performance_drivers(as_of: str | None = Query(None, pattern=r"^(\d{4}-\d{2}|latest)$"),
                            category: str | None = Query(None, max_length=80), customer_state: str | None = Query(None, max_length=2),
                            seller_state: str | None = Query(None, max_length=2)):
        return service_call(drv, "drivers", lambda s: s.drivers(as_of, (category, customer_state, seller_state)))

    @app.get("/api/explore/month", response_model=ExMonth, tags=["explore"], responses={**errors, 404: {"description": "Not a clock month"}})
    def explore_month(month: str = Query(..., pattern=r"^\d{4}-\d{2}$"), as_of: str | None = Query(None, pattern=r"^(\d{4}-\d{2}|latest)$")):
        return service_call(exp, "explore", lambda s: s.month(month, as_of))

    @app.get("/api/explore/period", response_model=ExPeriod, tags=["explore"], responses={**errors, 404: {"description": "Not a clock month"}})
    def explore_period(start: str = Query(..., pattern=r"^\d{4}-\d{2}$"), end: str = Query(..., pattern=r"^\d{4}-\d{2}$"),
                       as_of: str | None = Query(None, pattern=r"^(\d{4}-\d{2}|latest)$")):
        return service_call(exp, "explore", lambda s: s.period(start, end, as_of))

    @app.get("/api/explore/filters", response_model=ExFilters, tags=["explore"], responses=errors)
    def explore_filters():
        return service_call(exp, "explore", lambda s: s.filters())

    @app.post("/api/performance/drivers-sim", response_model=DriversSim, tags=["performance"], responses={**errors, 404: {"description": "Not a clock month"}})
    def performance_drivers_sim(req: DriversSimRequest):
        return service_call(drv, "drivers", lambda s: s.simulate(req))

    @app.get("/api/control/setup", response_model=ControlSetup, tags=["control"], responses={**errors, 404: {"description": "Unknown rule"}})
    def control_setup(rule: str = Query("SIMC")):
        return service_call(ctl, "PI control", lambda s: s.setup(rule))

    @app.post("/api/control/compare", response_model=ControlCompare, tags=["control"], responses={**errors, 404: {"description": "Unknown rule"}})
    def control_compare(req: ControlCompareRequest):
        return service_call(ctl, "PI control", lambda s: s.compare(req))

    @app.post("/api/control/autopilot", response_model=Autopilot, tags=["control"], responses={**errors, 404: {"description": "Unknown month, rule or controller"}})
    def control_autopilot(req: AutopilotRequest):
        return service_call(ctl, "PI control", lambda s: s.autopilot(req))

    @app.get("/api/predictive/late", response_model=Late, tags=["predictive"], responses=errors)
    def predictive_late():
        return service_call(late, "late-delivery", lambda s: s.late())

    @app.post("/api/predictive/late-check", response_model=LateCheckResult, tags=["predictive"], responses=errors)
    def predictive_late_check(req: LateCheckRequest):
        return service_call(late, "late-delivery", lambda s: s.check(req))

    @app.get("/api/optimization/late", response_model=ActionsSetup, tags=["optimization"], responses=errors)
    def optimization_late():
        return service_call(acts, "optimization", lambda s: s.setup())

    @app.post("/api/optimization/late-scenario", response_model=ActionsResult, tags=["optimization"], responses=errors)
    def optimization_late_scenario(req: ActionsRequest):
        return service_call(acts, "optimization", lambda s: s.run(req))

    @app.get("/api/ask", response_model=AskCatalog, tags=["ask"])
    def ask_catalog():
        return ask.catalog()

    @app.post("/api/ask", response_model=AskAnswer, tags=["ask"], responses={**errors, 404: {"description": "Unknown question"}})
    def ask_question(req: AskRequest):
        return service_call(ask, "ask", lambda s: s.ask(req.question, req.question_id))

    @app.get("/api/optimization/pricing", response_model=PricingSetup, tags=["optimization"], responses=errors)
    def optimization_pricing():
        return service_call(ideas, "pricing ideas", lambda s: s.setup())

    @app.post("/api/optimization/pricing-check", response_model=PricingIdea, tags=["optimization"], responses=errors)
    def optimization_pricing_check(req: PricingRequest):
        return service_call(ideas, "pricing ideas", lambda s: s.run(req))

    @app.get("/api/whatif/setup", response_model=WhatIfSetup, tags=["what-if"], responses=errors)
    def whatif_setup():
        return whatif_call(lambda s: s.setup())

    @app.get("/api/whatif/product/{product_id}", response_model=WhatIfProduct, tags=["what-if"], responses=errors)
    def whatif_product(product_id: str):
        return whatif_call(lambda s: s.product(product_id))

    @app.post("/api/whatif/run", response_model=WhatIfResult, tags=["what-if"], responses=errors)
    def whatif_run(req: WhatIfRequest):
        return whatif_call(lambda s: s.run(req))

    @app.post("/api/whatif/portfolio", response_model=WhatIfPortfolio, tags=["what-if"], responses=errors)
    def whatif_portfolio(req: WhatIfRequest):
        return whatif_call(lambda s: s.portfolio(req))

    @app.post("/api/whatif/report", response_model=WhatIfReport, tags=["what-if"], responses=errors)
    def whatif_report(req: WhatIfRequest):
        return whatif_call(lambda s: s.report(req))

    @app.get("/api/dynamic/setup", response_model=DynSetup, tags=["dynamic"], responses=errors)
    def dynamic_setup():
        return dynamic_call(lambda s: s.setup())

    @app.post("/api/dynamic/run", response_model=DynamicResult, tags=["dynamic"], responses=errors)
    def dynamic_run(req: DynamicRequest):
        return dynamic_call(lambda s: s.run(req))

    @app.post("/api/dynamic/impact", response_model=ImpactResult, tags=["dynamic"], responses=errors)
    def dynamic_impact(req: ImpactRequest):
        return dynamic_call(lambda s: s.impact(req))

    @app.post("/api/dynamic/experts", response_model=ExpertsResult, tags=["dynamic"], responses=errors)
    def dynamic_experts(req: ExpertsRequest):
        return dynamic_call(lambda s: s.experts(req))

    @app.post("/api/dynamic/advice", response_model=AdviceResult, tags=["dynamic"], responses=errors)
    def dynamic_advice(req: AdviceRequest):
        return dynamic_call(lambda s: s.advice(req))

    @app.post("/api/dynamic/compare", response_model=CompareResult, tags=["dynamic"], responses=errors)
    def dynamic_compare(req: CompareRequest):
        return dynamic_call(lambda s: s.compare(req))

    @app.post("/api/dynamic/robust", response_model=RobustResult, tags=["dynamic"], responses=errors)
    def dynamic_robust(req: AdviceRequest):
        return dynamic_call(lambda s: s.robust(req))

    @app.get("/api/whatif/report/{name}", tags=["what-if"])
    def whatif_report_file(name: str):
        if wi is None:
            raise HTTPException(status_code=404, detail="The what-if service is not configured.")
        try:
            path = wi.report_path(name)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc.args[0]))
        return FileResponse(path, filename=path.name)

    return app


app = create_app()

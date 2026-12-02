"""FastAPI application. Run with:  python scripts/run_api.py"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from config.settings import DATA_DIR
from src.api.overview import API_VERSION, DRIVERS_VERSION, build_overview_payload
from src.api.performance import build_performance_payload
from src.api.schemas import Overview, Performance, Status
from src.api.service import NotReady, OverviewService, dataset_fingerprint
from src.assessment.rules import RULES_VERSION
from src.kpi.engine import FORMULA_VERSION
from src.kpi.performance import PERFORMANCE_VERSION

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]
VERSIONS = {"api": API_VERSION, "kpi": FORMULA_VERSION, "health": RULES_VERSION, "drivers": DRIVERS_VERSION,
            "performance": PERFORMANCE_VERSION}


def _service(builder, cache_name: str) -> OverviewService:
    def build(fingerprint: str) -> dict:
        from src.data_pipeline import load_datasets       # imported lazily: loading is part of the background build
        return builder(load_datasets(), fingerprint)

    return OverviewService(build=build, fingerprint=lambda: dataset_fingerprint(Path(DATA_DIR), VERSIONS),
                           cache_path=ROOT / "data" / "outputs" / "api_cache" / cache_name)


def default_service() -> OverviewService:
    return _service(build_overview_payload, "overview.json")


def default_performance_service() -> OverviewService:
    return _service(build_performance_payload, "performance.json")


def create_app(service: OverviewService | None = None, cors_origins: list[str] | None = None,
               performance_service: OverviewService | None = None) -> FastAPI:
    svc = service or default_service()
    # With an injected overview service (tests) the performance service is only built if given, so nothing runs unasked.
    perf = performance_service if performance_service is not None else (default_performance_service() if service is None else None)
    origins = cors_origins if cors_origins is not None else (
        [o.strip() for o in os.environ["BIZTWIN_CORS_ORIGINS"].split(",") if o.strip()]
        if os.environ.get("BIZTWIN_CORS_ORIGINS") else DEFAULT_ORIGINS)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        for s in (svc, perf):
            if s is not None:
                s.start()
        yield

    app = FastAPI(title="BizTwin API", version=API_VERSION, lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET"], allow_headers=["*"])
    app.state.service = svc
    app.state.performance_service = perf

    @app.get("/api/status", response_model=Status, tags=["system"])
    def status() -> Status:
        return Status(api_version=API_VERSION, **svc.status())

    @app.get("/api/overview", response_model=Overview, tags=["overview"],
             responses={503: {"model": Status, "description": "Still preparing"},
                        500: {"model": Status, "description": "Preparation failed"}})
    def overview():
        try:
            return svc.overview()
        except NotReady as nr:
            body = Status(state=nr.state, detail=nr.detail, api_version=API_VERSION).model_dump()
            return JSONResponse(status_code=503 if nr.state == "preparing" else 500, content=body)

    @app.get("/api/performance", response_model=Performance, tags=["performance"],
             responses={503: {"model": Status, "description": "Still preparing"},
                        500: {"model": Status, "description": "Preparation failed"}})
    def performance():
        if perf is None:
            body = Status(state="failed", detail="The performance service is not configured.", api_version=API_VERSION)
            return JSONResponse(status_code=500, content=body.model_dump())
        try:
            return perf.overview()
        except NotReady as nr:
            body = Status(state=nr.state, detail=nr.detail, api_version=API_VERSION).model_dump()
            return JSONResponse(status_code=503 if nr.state == "preparing" else 500, content=body)

    return app


app = create_app()

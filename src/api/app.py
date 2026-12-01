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
from src.api.schemas import Overview, Status
from src.api.service import NotReady, OverviewService, dataset_fingerprint
from src.assessment.rules import RULES_VERSION
from src.kpi.engine import FORMULA_VERSION

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]
VERSIONS = {"api": API_VERSION, "kpi": FORMULA_VERSION, "health": RULES_VERSION, "drivers": DRIVERS_VERSION}


def default_service() -> OverviewService:
    def build(fingerprint: str) -> dict:
        from src.data_pipeline import load_datasets       # imported lazily: loading is part of the background build
        return build_overview_payload(load_datasets(), fingerprint)

    return OverviewService(build=build, fingerprint=lambda: dataset_fingerprint(Path(DATA_DIR), VERSIONS),
                           cache_path=ROOT / "data" / "outputs" / "api_cache" / "overview.json")


def create_app(service: OverviewService | None = None, cors_origins: list[str] | None = None) -> FastAPI:
    svc = service or default_service()
    origins = cors_origins if cors_origins is not None else (
        [o.strip() for o in os.environ["BIZTWIN_CORS_ORIGINS"].split(",") if o.strip()]
        if os.environ.get("BIZTWIN_CORS_ORIGINS") else DEFAULT_ORIGINS)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        svc.start()
        yield

    app = FastAPI(title="BizTwin API", version=API_VERSION, lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET"], allow_headers=["*"])
    app.state.service = svc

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

    return app


app = create_app()

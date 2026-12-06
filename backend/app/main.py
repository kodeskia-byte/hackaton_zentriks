"""Zentriks API. Local-first: do not expose this process to the public internet."""

import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.requests import Request

from app.config import get_settings
from app.db import get_sessionmaker, init_db
from app.routers.alerts import router as alerts_router
from app.routers.chaos_proxy import router as chaos_proxy_router
from app.routers.http import router
from app.routers.flows import purge_old_artifacts, router as flows_router
from app.routers.injection import router as injection_router
from app.services.runner import mark_interrupted
from app.services.seed import ensure_seed


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    if settings.database_url.startswith("sqlite"):
        raw = settings.database_url.split("///", 1)[-1]
        if raw and raw != ":memory:":
            Path(raw).parent.mkdir(parents=True, exist_ok=True)
    await init_db()
    async with get_sessionmaker()() as session:
        await ensure_seed(session, settings)
        await session.commit()
    await mark_interrupted()
    purge_old_artifacts()
    yield


app = FastAPI(title="Zentriks AI Reliability", version=get_settings().version, lifespan=lifespan)
settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)
app.include_router(chaos_proxy_router)
app.include_router(alerts_router)
app.include_router(injection_router)
app.include_router(flows_router)


@app.middleware("http")
async def guard_origin(request: Request, call_next):
    if request.method not in {"GET", "HEAD", "OPTIONS"} and request.url.path.startswith("/api"):
        origin = request.headers.get("origin")
        if origin and origin not in get_settings().cors_origin_list:
            return JSONResponse({"detail": "Origin no permitido"}, status_code=403)
        length = request.headers.get("content-length")
        # Los artefactos de flujos (capturas, trace.zip) tienen su propio tope de 10 MB en su endpoint.
        limit = 10 * 1024 * 1024 if request.url.path.startswith("/api/v1/ingest/flow-run/") else 262144
        if length and length.isdigit() and int(length) > limit:
            return JSONResponse({"detail": "Cuerpo demasiado grande"}, status_code=413)
    return await call_next(request)


@app.middleware("http")
async def require_api_token(request: Request, call_next):
    # Opcional: solo actúa si ZENTRIKS_API_TOKEN existe. /ingest/* ya se protege con X-Ingest-Secret.
    token = os.environ.get("ZENTRIKS_API_TOKEN", "").strip()
    if (
        token
        and request.method in {"POST", "PATCH", "DELETE"}
        and request.url.path.startswith("/api")
        and not request.url.path.startswith("/api/v1/ingest/")
    ):
        supplied = request.headers.get("authorization", "")
        expected = f"Bearer {token}"
        if not secrets.compare_digest(supplied.encode(), expected.encode()):
            return JSONResponse({"detail": "Token de API inválido o ausente"}, status_code=401)
    return await call_next(request)


@app.get("/health")
async def root_health():
    return {"status": "ok", "service": "zentriks-api"}

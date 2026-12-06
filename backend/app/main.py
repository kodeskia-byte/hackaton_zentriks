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


@app.middleware("http")
async def guard_origin(request: Request, call_next):
    if request.method not in {"GET", "HEAD", "OPTIONS"} and request.url.path.startswith("/api"):
        origin = request.headers.get("origin")
        if origin and origin not in get_settings().cors_origin_list:
            return JSONResponse({"detail": "Origin no permitido"}, status_code=403)
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > 262144:
            return JSONResponse({"detail": "Cuerpo demasiado grande"}, status_code=413)
    return await call_next(request)


@app.middleware("http")
async def require_api_token(request: Request, call_next):
    # Opcional: solo actúa si ZENTRIKS_API_TOKEN existe. Ingest ya se protege con X-Ingest-Secret.
    token = os.environ.get("ZENTRIKS_API_TOKEN", "").strip()
    if (
        token
        and request.method in {"POST", "PATCH", "DELETE"}
        and request.url.path.startswith("/api")
        and request.url.path != "/api/v1/ingest/spans"
    ):
        supplied = request.headers.get("authorization", "")
        expected = f"Bearer {token}"
        if not secrets.compare_digest(supplied.encode(), expected.encode()):
            return JSONResponse({"detail": "Token de API inválido o ausente"}, status_code=401)
    return await call_next(request)


@app.get("/health")
async def root_health():
    return {"status": "ok", "service": "zentriks-api"}

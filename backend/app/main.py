"""Zentral Agent API. Local-first: do not expose this process to the public internet."""

import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import select
from starlette.requests import Request

from app.config import get_settings
from app.db import get_sessionmaker, init_db
from app.models.entities import ApiKey, utcnow
from app.routers.alerts import router as alerts_router
from app.routers.chaos_proxy import router as chaos_proxy_router
from app.routers.http import router
from app.routers.flows import purge_old_artifacts, router as flows_router
from app.routers.injection import router as injection_router
from app.routers.meeting import router as meeting_router
from app.routers.integrations import router as integrations_router
from app.services.http_client import close_shared_client
from app.services.runner import mark_interrupted
from app.services import api_keys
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
    await close_shared_client()


app = FastAPI(
    title="Zentral Agent AI Reliability",
    version=get_settings().version,
    lifespan=lifespan,
    # Bajo /api para que queden accesibles detrás del nginx del frontend (que solo proxea /api).
    docs_url="/api/docs",
    openapi_url="/api/v1/openapi.json",
    openapi_tags=[
        {"name": "runs", "description": "Ejecuciones, métricas y resultados por tarea"},
        {"name": "gate", "description": "Veredictos PASS/FAIL/INCONCLUSIVE"},
        {"name": "metrics", "description": "Resúmenes por agente"},
        {"name": "export", "description": "Exportación JSON/CSV"},
        {"name": "webhooks", "description": "Eventos firmados con HMAC-SHA256"},
        {"name": "api-keys", "description": "Claves por cliente (scopes read/write/admin)"},
        {"name": "flows", "description": "Flujos web con Playwright"},
        {"name": "injection", "description": "Suite de inyección controlada"},
    ],
)
settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=[item for item in settings.cors_origin_list if "*" not in item],
    allow_origin_regex=settings.cors_origin_regex,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)
app.include_router(chaos_proxy_router)
app.include_router(alerts_router)
app.include_router(injection_router)
app.include_router(flows_router)
app.include_router(integrations_router)
app.include_router(meeting_router)


@app.middleware("http")
async def guard_origin(request: Request, call_next):
    if request.method not in {"GET", "HEAD", "OPTIONS"} and request.url.path.startswith("/api"):
        origin = request.headers.get("origin")
        if origin and not get_settings().origin_allowed(origin):
            return JSONResponse({"detail": "Origin no permitido"}, status_code=403)
        length = request.headers.get("content-length")
        # Los artefactos de flujos (capturas, trace.zip) tienen su propio tope de 10 MB en su endpoint.
        limit = 10 * 1024 * 1024 if request.url.path.startswith("/api/v1/ingest/flow-run/") else 262144
        if length and length.isdigit() and int(length) > limit:
            return JSONResponse({"detail": "Cuerpo demasiado grande"}, status_code=413)
    return await call_next(request)


# Rutas sin API key: salud, ingesta (usa X-Ingest-Secret), audio de alertas (uuid4) y documentación OpenAPI.
PUBLIC_API_PREFIXES = ("/api/v1/health", "/api/v1/ingest/", "/api/v1/alerts/audio/", "/api/docs", "/api/v1/openapi.json")
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _supplied_key(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.headers.get("x-api-key", "").strip()


@app.middleware("http")
async def require_api_token(request: Request, call_next):
    """API_AUTH=off|writes|all. ZENTRIKS_API_TOKEN sigue valiendo como clave admin (legacy)."""
    path = request.url.path
    if request.method == "OPTIONS" or not path.startswith("/api") or path.startswith(PUBLIC_API_PREFIXES):
        return await call_next(request)
    settings = get_settings()
    mode = settings.api_auth_mode
    legacy = os.environ.get("ZENTRIKS_API_TOKEN", "").strip()
    writing = request.method in WRITE_METHODS
    needed = "admin" if path.startswith("/api/v1/api-keys") else ("write" if writing else "read")
    required = mode == "all" or (mode == "writes" and (writing or needed == "admin")) or (mode == "off" and bool(legacy) and writing)
    if not required:
        return await call_next(request)
    supplied = _supplied_key(request)
    if legacy and supplied and secrets.compare_digest(supplied.encode(), legacy.encode()):
        return await call_next(request)
    if supplied.startswith(api_keys.PREFIX):
        async with get_sessionmaker()() as session:
            row = (await session.execute(select(ApiKey).where(ApiKey.key_hash == api_keys.hash_key(supplied, settings)))).scalars().first()
            if row is not None and not row.revoked:
                if not api_keys.grants(row.scopes or [], needed):
                    return JSONResponse({"detail": f"La API key no tiene el scope «{needed}»"}, status_code=403)
                if api_keys.rate_limited(row.id, settings.api_rate_limit_per_min):
                    return JSONResponse({"detail": "Demasiadas solicitudes para esta API key"}, status_code=429, headers={"Retry-After": "60"})
                row.last_used_at = utcnow()
                await session.commit()
                return await call_next(request)
    return JSONResponse({"detail": "API key inválida o ausente"}, status_code=401, headers={"WWW-Authenticate": "Bearer"})


@app.get("/docs", include_in_schema=False)
async def docs_redirect():
    return RedirectResponse("/api/docs")


@app.get("/openapi.json", include_in_schema=False)
async def openapi_redirect():
    return RedirectResponse("/api/v1/openapi.json")


@app.get("/health")
async def root_health():
    return {"status": "ok", "service": "zentriks-api"}

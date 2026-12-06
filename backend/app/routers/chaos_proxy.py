"""Chaos proxy for external tools: agent -> /api/v1/chaos-proxy/{run_id}/{path} -> CHAOS_PROXY_UPSTREAM.

Faults are injected with the same stable-hash decision as tools-demo (copied below, not imported,
because both services name their package `app`). Every proxied call is stored as a BlackBox span.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import time
import uuid
from datetime import datetime, timezone
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db import get_db
from app.models.entities import Run
from app.routers.http import settings_dep
from app.services.safety import TargetRejected, assert_target_allowed
from app.services.trace_store import save_spans

router = APIRouter(prefix="/api/v1/chaos-proxy")

MAX_BODY_BYTES = 256 * 1024
UPSTREAM_TIMEOUT_SECONDS = 10.0
ACTIVE_STATUSES = {"queued", "running"}
FORWARD_HEADERS = {"content-type", "accept", "accept-language", "user-agent"}
_call_counters: dict[str, int] = {}


# --- Copied from tools-demo/app/chaos.py (unit_interval, chaos_triggers), adapted to a dict config ---
def unit_interval(key: str) -> float:
    digest = hashlib.sha256(key.encode()).hexdigest()
    return int(digest[:8], 16) / 0xFFFFFFFF


def chaos_triggers(config: dict, scenario_id: str, task_index: int, tool: str, attempt: int) -> bool:
    kind = config.get("type")
    probability = float(config.get("probability") or 0)
    if kind in {None, "", "none"}:
        return False
    if config.get("first_attempt_only", True) and attempt > 0:
        return False
    if probability <= 0:
        return False
    if probability >= 1:
        return True
    key = f"{config.get('seed') or 0}|{scenario_id}|{task_index}|{tool}|{attempt}"
    return unit_interval(key) < probability


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _int_header(request: Request, name: str, default: int) -> int:
    raw = request.headers.get(name, "")
    return int(raw) if raw.isdigit() else default


def _upstream_headers(request: Request) -> dict[str, str]:
    headers: dict[str, str] = {}
    for key, value in request.headers.items():
        lower = key.lower()
        if lower in FORWARD_HEADERS or (lower.startswith("x-") and not lower.startswith(("x-zentriks-", "x-ingest-", "x-upstream-", "x-forwarded-"))):
            headers[key] = value
    # Authorization belongs to the upstream tool unless the Zentriks API token is in use; then send it as X-Upstream-Authorization.
    upstream_auth = request.headers.get("x-upstream-authorization")
    if upstream_auth:
        headers["Authorization"] = upstream_auth
    elif request.headers.get("authorization") and not os.environ.get("ZENTRIKS_API_TOKEN", "").strip():
        headers["Authorization"] = request.headers["authorization"]
    return headers


async def _read_limited(request: Request) -> bytes:
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_BODY_BYTES:
            raise HTTPException(413, "Cuerpo demasiado grande (máximo 256 KB)")
    return bytes(body)


async def _forward(method: str, url: str, headers: dict, body: bytes) -> tuple[int, bytes, str]:
    async with httpx.AsyncClient(follow_redirects=False, timeout=UPSTREAM_TIMEOUT_SECONDS) as client:
        async with client.stream(method, url, headers=headers, content=body or None) as response:
            data = bytearray()
            async for chunk in response.aiter_bytes():
                data.extend(chunk)
                if len(data) > MAX_BODY_BYTES:
                    return 502, b'{"error":"upstream_body_too_large"}', "application/json"
            return response.status_code, bytes(data), response.headers.get("content-type", "application/octet-stream")


@router.api_route("/{run_id}/{upstream_path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
async def chaos_proxy(
    run_id: str,
    upstream_path: str,
    request: Request,
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dep),
):
    run = await session.get(Run, run_id)
    if run is None or run.status not in ACTIVE_STATUSES:
        raise HTTPException(404, "Ejecución no encontrada o no activa")
    base = settings.chaos_proxy_upstream.strip().rstrip("/")
    if not base:
        raise HTTPException(503, "CHAOS_PROXY_UPSTREAM no está configurado")
    url = f"{base}/{upstream_path.lstrip('/')}"
    if request.url.query:
        url = f"{url}?{request.url.query}"
    try:
        assert_target_allowed(url, settings)
    except TargetRejected as exc:
        raise HTTPException(400, str(exc)) from exc
    if urlparse(url).hostname != urlparse(base).hostname:
        raise HTTPException(400, "La ruta no puede cambiar el host del upstream")
    body = await _read_limited(request)

    chaos = dict((run.config or {}).get("chaos") or {})
    tool = upstream_path.strip("/") or "/"
    scenario_id = request.headers.get("x-zentriks-scenario-id", "")
    attempt = _int_header(request, "x-zentriks-attempt", 0)
    if request.headers.get("x-zentriks-task-index", "").isdigit():
        task_index = int(request.headers["x-zentriks-task-index"])
    else:
        task_index = _call_counters.get(run_id, 0)
        _call_counters[run_id] = task_index + 1
    triggered = chaos_triggers(chaos, scenario_id, task_index, tool, attempt)
    kind = chaos.get("type") if triggered else "none"

    started = time.perf_counter()
    start_time = _now()
    error_type: str | None = None
    response: Response
    headers = {"X-Chaos-Applied": kind} if triggered else {}
    if kind == "http_500":
        response = JSONResponse({"error": "injected_http_500"}, status_code=500, headers=headers)
        error_type = "http_500"
    elif kind == "http_429":
        headers["Retry-After"] = "1"
        response = JSONResponse({"error": "injected_http_429"}, status_code=429, headers=headers)
        error_type = "http_429"
    elif kind == "invalid_json":
        response = Response(content=b"{", status_code=200, media_type="application/json", headers=headers)
        error_type = "invalid_json"
    else:
        if kind == "latency":
            await asyncio.sleep(min(int(chaos.get("delay_ms") or 0), 2000) / 1000)
        elif kind == "timeout":
            await asyncio.sleep(min(max(int(chaos.get("delay_ms") or 0) / 1000, 3), 5))
        try:
            status, content, media_type = await _forward(request.method, url, _upstream_headers(request), body)
            response = Response(content=content, status_code=status, media_type=media_type, headers=headers)
            if status >= 400:
                error_type = f"http_{status}"
        except httpx.TimeoutException:
            response = JSONResponse({"error": "upstream_timeout"}, status_code=504, headers=headers)
            error_type = "timeout"
        except httpx.HTTPError:
            response = JSONResponse({"error": "upstream_unreachable"}, status_code=502, headers=headers)
            error_type = "upstream_unreachable"

    duration_ms = round((time.perf_counter() - started) * 1000, 2)
    span = {
        "id": uuid.uuid4().hex,
        "run_id": run_id,
        "trace_id": request.headers.get("x-zentriks-trace-id") or uuid.uuid4().hex,
        "parent_span_id": request.headers.get("x-zentriks-parent-span-id"),
        "task_id": None,
        "scenario_id": scenario_id or None,
        "type": "tool",
        "name": f"chaos-proxy {request.method} /{tool}"[:160],
        "status": "error" if error_type else "ok",
        "error_type": error_type,
        "attempt": attempt,
        "start_time": start_time,
        "end_time": _now(),
        "duration_ms": duration_ms,
        "attributes": {
            "chaos_applied": kind,
            "chaos": kind,
            "task_index": task_index,
            "upstream_status": response.status_code,
            "method": request.method,
            "path": f"/{tool}",
        },
    }
    await save_spans(session, [span])
    await session.commit()
    return response

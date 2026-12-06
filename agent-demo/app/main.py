"""HTTP surface for the demo agent."""

import asyncio
import os
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app.agent import LLMNotConfigured, handle_invoke
from app.http_client import close_client, shared_client
from app.tools import ToolsClient

# Ingest en segundo plano: el runner ya recibe los spans en la respuesta, así que
# esperar al API solo sumaba latencia a cada tarea. Se guardan las tareas para que
# el GC no las corte a mitad de camino.
_pending: set[asyncio.Task] = set()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    yield
    if _pending:
        await asyncio.wait(_pending, timeout=2)
    await close_client()


app = FastAPI(title="Zentral Agent agent-demo", lifespan=lifespan)


@app.get("/health")
async def health():
    provider = os.environ.get("LLM_PROVIDER", "").strip()
    local = provider.lower() == "openai_compatible" and bool(os.environ.get("LLM_BASE_URL", "").strip())
    configured = bool(provider and (local or os.environ.get("LLM_API_KEY", "").strip()))
    return {"status": "ok", "service": "agent-demo", "llm_configured": configured}


@app.post("/invoke")
async def invoke(payload: dict):
    tools = ToolsClient(os.environ.get("DEMO_TOOLS_URL", "http://127.0.0.1:8082"))
    try:
        result = await handle_invoke(payload, tools)
    except LLMNotConfigured:
        return JSONResponse({"error": "LLM no configurado", "task_status": "failed"}, status_code=409)
    _schedule_ingest(result)
    return result


def _schedule_ingest(result: dict) -> None:
    if not os.environ.get("INGEST_URL", "").strip() or not os.environ.get("INGEST_SECRET", "").strip():
        return
    task = asyncio.create_task(_try_ingest(result))
    _pending.add(task)
    task.add_done_callback(_pending.discard)


async def _try_ingest(result: dict) -> None:
    url = os.environ.get("INGEST_URL", "").strip()
    secret = os.environ.get("INGEST_SECRET", "").strip()
    if not url or not secret:
        return
    try:
        response = await shared_client().post(
            url,
            json={"trace_id": result.get("trace_id"), "run_id": result.get("run_id"), "spans": result.get("spans") or []},
            headers={"X-Ingest-Secret": secret},
            timeout=5,
        )
        response.raise_for_status()
    except (httpx.HTTPError, ValueError):
        pass

"""HTTP surface for the demo agent."""

import os

import httpx
from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app.agent import LLMNotConfigured, handle_invoke
from app.tools import ToolsClient

app = FastAPI(title="Zentriks agent-demo")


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
    await _try_ingest(result)
    return result


async def _try_ingest(result: dict) -> None:
    url = os.environ.get("INGEST_URL", "").strip()
    secret = os.environ.get("INGEST_SECRET", "").strip()
    if not url or not secret:
        return
    try:
        async with httpx.AsyncClient(timeout=0.4, follow_redirects=False) as client:
            response = await client.post(
                url,
                json={"trace_id": result.get("trace_id"), "run_id": result.get("run_id"), "spans": result.get("spans") or []},
                headers={"X-Ingest-Secret": secret},
            )
            response.raise_for_status()
    except (httpx.HTTPError, ValueError):
        result["trace_incomplete"] = True

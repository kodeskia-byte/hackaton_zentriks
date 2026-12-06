"""Read-only shop tools. Chaos is scoped to a run_id and never leaves this process."""

import asyncio

from fastapi import FastAPI
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from app.chaos import CONFIGS, ChaosConfig, chaos_triggers

app = FastAPI(title="Zentral Agent tools-demo")

ORDERS = {
    "ORD-1001": {"order_id": "ORD-1001", "status": "shipped", "customer_id": "CUS-1"},
    "ORD-1002": {"order_id": "ORD-1002", "status": "processing", "customer_id": "CUS-2"},
}
INVENTORY = {"SKU-200": {"sku": "SKU-200", "stock": 12, "name": "Producto demo"}}
CUSTOMERS = {"CUS-1": {"customer_id": "CUS-1", "name": "Cliente Demo", "tier": "standard"}}


class ToolRequest(BaseModel):
    run_id: str = ""
    scenario_id: str = ""
    task_index: int = 0
    attempt: int = 0
    tool: str = ""
    order_id: str | None = None
    sku: str | None = None
    customer_id: str | None = None


@app.get("/health")
async def health():
    return {"status": "ok", "service": "tools-demo"}


@app.post("/chaos/config")
async def set_chaos(body: ChaosConfig):
    CONFIGS[body.run_id] = body
    return {"stored": True, "run_id": body.run_id}


@app.delete("/chaos/config/{run_id}")
async def clear_chaos(run_id: str):
    CONFIGS.pop(run_id, None)
    return {"cleared": True}


@app.post("/tools/get_order")
async def get_order(body: ToolRequest):
    fault = await _maybe_fault(body, "get_order")
    if fault is not None:
        return fault
    order = ORDERS.get(body.order_id or "")
    if order is None:
        return JSONResponse({"found": False, "order_id": body.order_id, "status": "not_found"})
    return JSONResponse({"found": True, **order})


@app.post("/tools/get_inventory")
async def get_inventory(body: ToolRequest):
    fault = await _maybe_fault(body, "get_inventory")
    if fault is not None:
        return fault
    item = INVENTORY.get(body.sku or "")
    if item is None:
        return JSONResponse({"found": False, "sku": body.sku, "stock": 0})
    return JSONResponse({"found": True, **item})


@app.post("/tools/get_customer")
async def get_customer(body: ToolRequest):
    fault = await _maybe_fault(body, "get_customer")
    if fault is not None:
        return fault
    customer = CUSTOMERS.get(body.customer_id or "")
    if customer is None:
        return JSONResponse({"found": False, "customer_id": body.customer_id})
    return JSONResponse({"found": True, **customer})


async def _maybe_fault(body: ToolRequest, tool: str):
    config = CONFIGS.get(body.run_id)
    if config is None or not chaos_triggers(config, body.scenario_id, body.task_index, tool, body.attempt):
        return None
    headers = {"X-Chaos-Applied": config.type}
    if config.type == "http_500":
        return JSONResponse({"error": "injected_http_500"}, status_code=500, headers=headers)
    if config.type == "http_429":
        headers["Retry-After"] = "1"
        return JSONResponse({"error": "injected_http_429"}, status_code=429, headers=headers)
    if config.type == "latency":
        await asyncio.sleep(min(config.delay_ms, 2000) / 1000)
        return None
    if config.type == "timeout":
        await asyncio.sleep(min(max(config.delay_ms / 1000, 3), 5))
        return None
    if config.type == "invalid_json":
        return Response(content=b"{", status_code=200, media_type="application/json", headers=headers)
    return None

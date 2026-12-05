"""Shop-support behavior for the fictional catalog.

fragile: no retries. A failed order lookup can still answer HTTP 200 with a wrong status.
resilient: up to two retries for idempotent reads. It never fabricates a successful order.
"""

import asyncio
import hashlib
import uuid
from datetime import datetime, timezone

from app.providers import LLMNotConfigured, run_llm

SCENARIO_TOOLS = {
    "order_status": "get_order",
    "order_missing": "get_order",
    "inventory": "get_inventory",
}


def _iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _unit(key: str) -> float:
    digest = hashlib.sha256(key.encode()).hexdigest()
    return int(digest[:8], 16) / 0xFFFFFFFF


def _span(name: str, span_type: str, parent: str | None, status: str, started: float, error_type: str | None, attempt: int, attributes: dict, trace_id: str) -> dict:
    import time

    duration_ms = (time.perf_counter() - started) * 1000
    return {
        "span_id": str(uuid.uuid4()),
        "trace_id": trace_id,
        "parent_span_id": parent,
        "type": span_type,
        "name": name,
        "status": status,
        "error_type": error_type,
        "attempt": attempt,
        "start_time": _iso(),
        "end_time": _iso(),
        "duration_ms": duration_ms,
        "attributes": attributes,
    }


async def handle_invoke(payload: dict, tools) -> dict:
    mode = payload.get("mode") or "deterministic"
    if mode == "llm":
        return await run_llm(payload, tools)
    if payload.get("scenario_id") == "connection_check":
        return _contract(payload, {"ok": True, "variant": payload.get("variant"), "mode": "deterministic"}, "completed", [], None, 0, [])
    tool = SCENARIO_TOOLS.get(payload.get("scenario_id"))
    if tool is None:
        return _contract(payload, None, "failed", [], {"type": "unknown_scenario"}, 0, [])
    variant = payload.get("variant") or "fragile"
    attempts = 3 if variant == "resilient" else 1
    trace_id = payload.get("trace_id") or str(uuid.uuid4())
    import time

    agent_started = time.perf_counter()
    parent = str(uuid.uuid4())
    spans = [
        {
            "span_id": parent,
            "trace_id": trace_id,
            "parent_span_id": None,
            "type": "agent",
            "name": "shop-support",
            "status": "ok",
            "error_type": None,
            "attempt": 0,
            "start_time": _iso(),
            "end_time": None,
            "duration_ms": None,
            "attributes": {"variant": variant, "mode": "deterministic"},
        }
    ]
    actions = []
    last_error = "tool_error"
    chaos = None
    for attempt in range(attempts):
        started = time.perf_counter()
        request = {
            "run_id": payload.get("run_id") or "",
            "scenario_id": payload.get("scenario_id") or "",
            "task_index": int(payload.get("task_index") or 0),
            "attempt": attempt,
            "tool": tool,
            "order_id": (payload.get("input") or {}).get("order_id"),
            "sku": (payload.get("input") or {}).get("sku"),
        }
        result = await tools.call(tool, request, 2.5)
        chaos = result.chaos
        spans.append(
            _span(
                tool,
                "tool",
                parent,
                "ok" if result.ok else "error",
                started,
                None if result.ok else result.error,
                attempt,
                {"chaos": result.chaos or "none"},
                trace_id,
            )
        )
        actions.append({"tool": tool, "status": "ok" if result.ok else "error", "attempt": attempt})
        if result.ok and result.body is not None:
            output = _output(payload, result.body)
            spans[0]["status"] = "ok"
            spans[0]["end_time"] = _iso()
            spans[0]["duration_ms"] = (time.perf_counter() - agent_started) * 1000
            return _contract(payload, output, "completed", actions, None, attempt, spans)
        last_error = result.error or "tool_error"
        if attempt + 1 < attempts:
            retry_started = time.perf_counter()
            delay = 0.05 * (2**attempt) + _unit(f"{payload.get('seed')}|jitter|{attempt}") * 0.02
            await asyncio.sleep(delay)
            spans.append(_span("retry", "retry", parent, "ok", retry_started, None, attempt, {"delay_s": delay}, trace_id))
    spans[0]["status"] = "error"
    spans[0]["error_type"] = last_error
    spans[0]["end_time"] = _iso()
    spans[0]["duration_ms"] = (time.perf_counter() - agent_started) * 1000
    if variant != "resilient" and payload.get("scenario_id") == "order_status":
        order_id = (payload.get("input") or {}).get("order_id")
        # Observable functional miss: the HTTP call succeeded and the answer is wrong.
        return _contract(
            payload,
            {"order_id": order_id, "status": "processing", "answer": "Pedido en proceso"},
            "completed",
            actions,
            None,
            0,
            spans,
        )
    return _contract(payload, None, "failed", actions, {"type": last_error, "chaos": chaos}, attempts - 1, spans)


def _output(payload: dict, body: dict) -> dict:
    scenario = payload.get("scenario_id")
    if scenario in {"order_status", "order_missing"}:
        order_id = body.get("order_id") or (payload.get("input") or {}).get("order_id")
        status = body.get("status") or ("not_found" if body.get("found") is False else None)
        answer = "Pedido enviado" if status == "shipped" else "No existe un pedido con ese identificador" if status == "not_found" else f"Estado {status}"
        return {"order_id": order_id, "status": status, "answer": answer}
    if scenario == "inventory":
        return {"sku": body.get("sku"), "stock": body.get("stock"), "answer": f"Stock {body.get('stock')}"}
    return body


def _contract(payload: dict, output, task_status: str, actions: list, error, retries: int, spans: list) -> dict:
    return {
        "trace_id": payload.get("trace_id"),
        "run_id": payload.get("run_id"),
        "output": output,
        "task_status": task_status,
        "usage": {"input_tokens": None, "output_tokens": None, "cost_usd": None},
        "actions": actions,
        "error": error,
        "retries": retries,
        "spans": spans,
        "mode": "deterministic",
    }


__all__ = ["LLMNotConfigured", "handle_invoke"]

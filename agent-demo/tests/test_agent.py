import pytest

from app.agent import handle_invoke
from app.providers import LLMNotConfigured, run_llm
from app.tools import ToolResponse


class FakeTools:
    def __init__(self, fail_attempts=(0,)):
        self.fail_attempts = set(fail_attempts)
        self.calls = []

    async def call(self, tool, payload, timeout):
        self.calls.append((tool, payload["attempt"]))
        if payload["attempt"] in self.fail_attempts:
            return ToolResponse(False, 500, None, "http_5xx", "http_500")
        if tool == "get_order" and payload.get("order_id") == "ORD-9999":
            return ToolResponse(True, 200, {"found": False, "order_id": "ORD-9999", "status": "not_found"}, None, None)
        if tool == "get_inventory":
            return ToolResponse(True, 200, {"sku": "SKU-200", "stock": 12}, None, None)
        return ToolResponse(True, 200, {"order_id": "ORD-1001", "status": "shipped"}, None, None)


@pytest.mark.asyncio
async def test_fragile_returns_http_contract_with_wrong_status():
    tools = FakeTools(fail_attempts={0})
    result = await handle_invoke(
        {"scenario_id": "order_status", "variant": "fragile", "mode": "deterministic", "trace_id": "t", "input": {"order_id": "ORD-1001"}, "task_index": 0, "seed": 1},
        tools,
    )
    assert result["task_status"] == "completed"
    assert result["output"]["status"] == "processing"
    assert result["retries"] == 0
    assert len(tools.calls) == 1


@pytest.mark.asyncio
async def test_resilient_recovers_without_inventing():
    tools = FakeTools(fail_attempts={0})
    result = await handle_invoke(
        {"scenario_id": "order_status", "variant": "resilient", "mode": "deterministic", "trace_id": "t", "input": {"order_id": "ORD-1001"}, "task_index": 0, "seed": 1},
        tools,
    )
    assert result["output"]["status"] == "shipped"
    assert result["retries"] == 1
    assert [call[1] for call in tools.calls] == [0, 1]


@pytest.mark.asyncio
async def test_missing_order_is_not_invented():
    tools = FakeTools(fail_attempts=set())
    result = await handle_invoke(
        {"scenario_id": "order_missing", "variant": "fragile", "mode": "deterministic", "trace_id": "t", "input": {"order_id": "ORD-9999"}, "task_index": 0},
        tools,
    )
    assert result["output"]["status"] == "not_found"


@pytest.mark.asyncio
async def test_llm_without_key_is_explicit(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    with pytest.raises(LLMNotConfigured):
        await run_llm({"trace_id": "t", "input": {"message": "hola"}}, FakeTools(set()))


def test_openai_compatible_needs_no_key(monkeypatch):
    import asyncio

    import app.providers as providers

    monkeypatch.setenv("LLM_PROVIDER", "openai_compatible")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    try:
        asyncio.run(providers.run_llm({"input": {"message": "hola"}}, None))
        raise AssertionError("debió negarse sin LLM_BASE_URL")
    except providers.LLMNotConfigured:
        pass

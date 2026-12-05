import pytest
from httpx import ASGITransport, AsyncClient

from app.chaos import ChaosConfig, chaos_triggers, unit_interval
from app.main import CONFIGS, app


def test_hash_is_stable_and_ignores_call_order():
    config = ChaosConfig(run_id="a", type="http_500", probability=0.5, seed=42, first_attempt_only=True)
    first = chaos_triggers(config, "order_status", 3, "get_order", 0)
    second = chaos_triggers(config, "order_status", 3, "get_order", 0)
    assert first is second
    assert chaos_triggers(config, "order_status", 3, "get_order", 1) is False
    assert 0 <= unit_interval("same") <= 1


@pytest.mark.asyncio
async def test_chaos_is_isolated_by_run():
    CONFIGS.clear()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://tools") as client:
        await client.post("/chaos/config", json={"run_id": "run-a", "type": "http_500", "probability": 1, "seed": 1, "delay_ms": 0, "first_attempt_only": True})
        await client.post("/chaos/config", json={"run_id": "run-b", "type": "none", "probability": 1, "seed": 1, "delay_ms": 0, "first_attempt_only": True})
        failed = await client.post("/tools/get_order", json={"run_id": "run-a", "scenario_id": "order_status", "task_index": 0, "attempt": 0, "order_id": "ORD-1001"})
        healthy = await client.post("/tools/get_order", json={"run_id": "run-b", "scenario_id": "order_status", "task_index": 0, "attempt": 0, "order_id": "ORD-1001"})
        retried = await client.post("/tools/get_order", json={"run_id": "run-a", "scenario_id": "order_status", "task_index": 0, "attempt": 1, "order_id": "ORD-1001"})
    assert failed.status_code == 500
    assert healthy.status_code == 200
    assert healthy.json()["status"] == "shipped"
    assert retried.status_code == 200
    missing = await _missing()
    assert missing["status"] == "not_found"


async def _missing():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://tools") as client:
        response = await client.post("/tools/get_order", json={"run_id": "none", "order_id": "ORD-9999", "scenario_id": "order_missing", "task_index": 0, "attempt": 0})
    return response.json()

"""End-to-end checks against the real runner, agent and tools."""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

ROOT = Path(__file__).resolve().parents[2]


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _spawn(service: str, port: int, extra: dict) -> tuple[subprocess.Popen, Path]:
    log_path = Path(os.environ["DATABASE_URL"].split("///", 1)[-1]).parent / f"{service}.log"
    log = open(log_path, "w", encoding="utf-8")
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / service)
    env.update(extra)
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
        cwd=ROOT / service,
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    return proc, log_path


def _wait_health(port: int, log_path: Path) -> None:
    deadline = time.time() + 30
    while time.time() < deadline:
        try:
            response = httpx.get(f"http://127.0.0.1:{port}/health", timeout=0.4)
            if response.status_code == 200:
                return
        except httpx.HTTPError:
            time.sleep(0.15)
    raise RuntimeError(f"service on {port} did not start\n{log_path.read_text()[-2000:]}")


async def _wait_run(client: AsyncClient, run_id: str, timeout: float = 90):
    deadline = time.time() + timeout
    last = {}
    while time.time() < deadline:
        response = await client.get(f"/api/v1/runs/{run_id}")
        last = response.json()
        if last["status"] in {"completed", "failed", "cancelled"}:
            return last
        await _sleep()
    raise TimeoutError(last)


async def _sleep():
    import asyncio

    await asyncio.sleep(0.15)


async def _start(client: AsyncClient, **overrides):
    payload = {
        "name": "vertical",
        "agent_id": "demo-fragile",
        "scenario_ids": ["order_status", "inventory", "order_missing"],
        "mode": "fixed_count",
        "virtual_users": 3,
        "ramp_up_seconds": 0,
        "duration_seconds": 30,
        "max_tasks": 10,
        "timeout_seconds": 5,
        "seed": 42,
        "chaos": {"type": "none", "probability": 0, "delay_ms": 0, "first_attempt_only": True, "seed": 42},
        "policy_id": None,
    }
    payload.update(overrides)
    response = await client.post("/api/v1/runs", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
async def api():
    from app.config import get_settings
    from app.db import get_sessionmaker, init_db, reset_engine
    from app.main import app
    from app.services.seed import ensure_seed

    tools_port = _free_port()
    agent_port = _free_port()
    tools, tools_log = _spawn("tools-demo", tools_port, {})
    agent, agent_log = _spawn(
        "agent-demo",
        agent_port,
        {"DEMO_TOOLS_URL": f"http://127.0.0.1:{tools_port}", "INGEST_URL": "", "INGEST_SECRET": ""},
    )
    try:
        _wait_health(tools_port, tools_log)
        _wait_health(agent_port, agent_log)
        os.environ["DEMO_AGENT_URL"] = f"http://127.0.0.1:{agent_port}/invoke"
        os.environ["DEMO_TOOLS_URL"] = f"http://127.0.0.1:{tools_port}"
        os.environ["MAX_ACTIVE_RUNS"] = "1"  # el test comprueba el 409 con un run activo
        get_settings.cache_clear()
        await reset_engine()
        await init_db()
        async with get_sessionmaker()() as session:
            await ensure_seed(session, get_settings())
            await session.commit()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            yield client
    finally:
        os.environ.pop("MAX_ACTIVE_RUNS", None)
        get_settings.cache_clear()
        agent.terminate()
        tools.terminate()
        agent.wait(timeout=5)
        tools.wait(timeout=5)


@pytest.mark.flaky(reruns=1, reruns_delay=1)
@pytest.mark.asyncio
async def test_vertical_flow(api: AsyncClient):
    health = await api.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["agent_demo"] == "ok"
    assert health.json()["tools_demo"] == "ok"
    assert health.json()["llm_configured"] is False

    check = await api.post("/api/v1/agents/demo-fragile/check")
    assert check.json()["ok"] is True

    blocked = await api.post(
        "/api/v1/agents",
        json={"name": "externo", "endpoint_url": "http://example.com/invoke", "mode": "deterministic"},
    )
    assert blocked.status_code == 400

    exact = await _wait_run(api, (await _start(api, name="exact", max_tasks=10, virtual_users=3))["id"])
    assert exact["status"] == "completed"
    assert exact["metrics"]["tasks_completed"] == 10
    assert exact["metrics"]["peak_concurrency"] <= 3
    assert exact["metrics"]["functional_success"] == 1

    concurrent = await _wait_run(
        api,
        (await _start(
            api,
            name="concurrency",
            agent_id="demo-resilient",
            max_tasks=8,
            virtual_users=4,
            chaos={"type": "latency", "probability": 1, "delay_ms": 200, "first_attempt_only": True, "seed": 3},
        ))["id"],
    )
    assert concurrent["status"] == "completed"
    assert concurrent["metrics"]["peak_concurrency"] <= 4
    assert concurrent["metrics"]["peak_concurrency"] >= 2
    assert concurrent["metrics"]["tasks_completed"] == 8

    slow = await _start(
        api,
        name="cancel-me",
        max_tasks=40,
        virtual_users=2,
        chaos={"type": "latency", "probability": 1, "delay_ms": 400, "first_attempt_only": True, "seed": 4},
    )
    await _sleep()
    duplicate = await api.post(
        "/api/v1/runs",
        json={"name": "second", "agent_id": "demo-fragile", "scenario_ids": ["inventory"], "mode": "fixed_count", "virtual_users": 1, "max_tasks": 1, "duration_seconds": 10, "seed": 1},
    )
    assert duplicate.status_code == 409
    await api.post(f"/api/v1/runs/{slow['id']}/cancel")
    cancelled = await _wait_run(api, slow["id"])
    assert cancelled["status"] == "cancelled"
    assert cancelled["metrics"]["tasks_completed"] < 40

    fragile = await _wait_run(
        api,
        (await _start(
            api,
            name="fragile",
            agent_id="demo-fragile",
            max_tasks=22,
            virtual_users=4,
            chaos={"type": "http_500", "probability": 1, "delay_ms": 0, "first_attempt_only": True, "seed": 9},
            policy_id="demo-policy",
        ))["id"],
    )
    assert fragile["metrics"]["functional_success"] == 0
    samples = (await api.get(f"/api/v1/runs/{fragile['id']}/samples", params={"limit": 50})).json()["items"]
    wrong = [item for item in samples if item["scenario_id"] == "order_status" and item["transport_ok"] and item["functional_pass"] is False and item["http_status"] == 200]
    assert wrong, samples
    trace_id = wrong[0]["trace_id"]
    trace = await api.get(f"/api/v1/traces/{trace_id}")
    assert trace.status_code == 200
    body = trace.json()
    assert any(span["type"] == "tool" and span["status"] == "error" for span in body["spans"])
    assert body["diagnosis"]["facts"]

    resilient = await _wait_run(
        api,
        (await _start(
            api,
            name="resilient",
            agent_id="demo-resilient",
            max_tasks=22,
            virtual_users=4,
            seed=9,
            chaos={"type": "http_500", "probability": 1, "delay_ms": 0, "first_attempt_only": True, "seed": 9},
            policy_id="demo-policy",
        ))["id"],
    )
    assert resilient["status"] == "completed"
    assert resilient["metrics"]["functional_success"] == 1
    assert resilient["metrics"]["functional_success"] > fragile["metrics"]["functional_success"]

    failed_gate = await api.get(f"/api/v1/runs/{fragile['id']}/gate")
    passed_gate = await api.get(f"/api/v1/runs/{resilient['id']}/gate")
    assert failed_gate.json()["result"] == "FAIL"
    assert passed_gate.json()["result"] == "PASS", [rule for rule in passed_gate.json()["rules"] if rule["status"] == "fail"]
    custom = await api.post(
        f"/api/v1/runs/{resilient['id']}/evaluate",
        json={"policy": {"id": "tight", "min_evaluated_tasks": 10, "min_evaluation_coverage": 0.95, "min_functional_success": 0.95, "max_p95_ms": 5000, "max_retries_per_task": 2, "max_cost_per_task_usd": None, "require_no_unauthorized_actions": False}},
    )
    assert custom.json()["result"] == "PASS"
    missing_cost = await api.post(
        f"/api/v1/runs/{resilient['id']}/evaluate",
        json={"policy": {"min_evaluated_tasks": 10, "min_functional_success": 0.5, "max_cost_per_task_usd": 0.01, "require_no_unauthorized_actions": False}},
    )
    assert missing_cost.json()["result"] == "INCONCLUSIVE"

    compared = await api.get("/api/v1/compare", params={"baseline": fragile["id"], "candidate": resilient["id"]})
    report = compared.json()
    assert report["deltas"]["functional_success"]["absolute"] == 1
    assert report["deltas"]["functional_success"]["relative"] is None
    assert report["warnings"]

    exported = await api.get(f"/api/v1/runs/{resilient['id']}/export", params={"format": "csv"})
    assert exported.status_code == 200
    assert "task_index" in exported.text
    replay = await api.post(f"/api/v1/traces/{trace_id}/replay")
    assert replay.status_code == 201, replay.text
    replayed = await _wait_run(api, replay.json()["id"])
    assert replayed["status"] == "completed"
    assert replayed["metrics"]["tasks_completed"] == 1
    assert replayed["config"]["replay_of"]["trace_id"] == trace_id

    listed = await api.get("/api/v1/scenarios", params={"limit": 1})
    assert listed.json()["total"] >= 3
    assert len(listed.json()["items"]) == 1

    denied = await api.post("/api/v1/ingest/spans", json={"trace_id": "ingest-1", "spans": [{"span_id": "span-1", "name": "sdk", "type": "tool", "status": "ok"}]}, headers={"X-Ingest-Secret": "wrong"})
    assert denied.status_code == 401
    stored = await api.post(
        "/api/v1/ingest/spans",
        json={"trace_id": "ingest-1", "run_id": resilient["id"], "spans": [{"span_id": "span-1", "name": "sdk", "type": "tool", "status": "ok", "attributes": {"token": "hide-me"}}]},
        headers={"X-Ingest-Secret": "test-ingest-secret"},
    )
    assert stored.status_code == 200
    ingested = await api.get("/api/v1/traces/ingest-1")
    assert ingested.json()["spans"][0]["attributes"]["token"] == "[redacted]"

    baseline = await _wait_run(api, (await api.post("/api/v1/demo/steps/baseline")).json()["id"])
    chaos = await _wait_run(api, (await api.post("/api/v1/demo/steps/chaos")).json()["id"])
    recovery = await _wait_run(api, (await api.post("/api/v1/demo/steps/recovery")).json()["id"])
    assert baseline["metrics"]["functional_success"] == 1
    assert chaos["metrics"]["functional_success"] < 1
    assert recovery["metrics"]["functional_success"] == 1
    reset = await api.post("/api/v1/demo/reset", json={"confirm": False})
    assert reset.status_code == 400
    reset = await api.post("/api/v1/demo/reset", json={"confirm": True})
    assert reset.json()["deleted_runs"] >= 3

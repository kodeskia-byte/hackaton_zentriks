"""P2: ingesta de flujos Playwright como runs (mode=flow), artefactos y Gate."""

import pytest
from httpx import ASGITransport, AsyncClient

SECRET = {"X-Ingest-Secret": "test-ingest-secret"}
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


@pytest.fixture
async def api():
    from app.config import get_settings
    from app.db import get_sessionmaker, init_db, reset_engine
    from app.main import app
    from app.services.seed import ensure_seed

    get_settings.cache_clear()
    await reset_engine()
    await init_db()
    async with get_sessionmaker()() as session:
        await ensure_seed(session, get_settings())
        await session.commit()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


def _flow(status_second: str = "passed") -> dict:
    return {
        "flow_id": "dummy_shop_checkout",
        "name": "Compra",
        "target": "http://127.0.0.1:3000",
        "status": "passed" if status_second == "passed" else "failed",
        "duration_ms": 900,
        "policy_id": "flows-policy",
        "steps": [
            {"index": 1, "name": "goto /", "action": "goto", "status": "passed", "duration_ms": 120},
            {"index": 2, "name": "screenshot carrito", "action": "screenshot", "status": status_second, "duration_ms": 80, "screenshot": "carrito.png",
             "error": None if status_second == "passed" else "Timeout"},
        ],
        "artifacts": ["carrito.png"],
    }


@pytest.mark.asyncio
async def test_flow_run_ingest_artifacts_and_gate(api: AsyncClient):
    assert (await api.post("/api/v1/ingest/flow-run", json=_flow())).status_code == 401
    created = await api.post("/api/v1/ingest/flow-run", json=_flow(), headers=SECRET)
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["gate"] == "PASS" and body["functional_success"] == 1.0
    run_id = body["run_id"]
    run = (await api.get(f"/api/v1/runs/{run_id}")).json()
    assert run["mode"] == "flow" and run["metrics"]["tasks_completed"] == 2
    samples = (await api.get(f"/api/v1/runs/{run_id}/samples")).json()["items"]
    assert {s["response"]["screenshot"] for s in samples} == {None, "carrito.png"}
    trace = (await api.get(f"/api/v1/traces/{samples[0]['trace_id']}")).json()
    assert {s["type"] for s in trace["spans"]} == {"flow", "browser_step"}

    up = await api.post(f"/api/v1/ingest/flow-run/{run_id}/artifacts/carrito.png", content=PNG, headers={**SECRET, "Content-Type": "image/png"})
    assert up.status_code == 201, up.text
    listing = (await api.get(f"/api/v1/runs/{run_id}/artifacts")).json()["items"]
    assert [item["name"] for item in listing] == ["carrito.png"]
    served = await api.get(f"/api/v1/runs/{run_id}/artifacts/carrito.png")
    assert served.status_code == 200 and served.content == PNG
    for bad in ("..%2F..%2Fsecret.png", "evil.exe", "a b.png"):
        response = await api.get(f"/api/v1/runs/{run_id}/artifacts/{bad}")
        assert response.status_code in {400, 404}
    gate = (await api.get(f"/api/v1/runs/{run_id}/gate")).json()
    assert gate["result"] == "PASS"
    flows = (await api.get("/api/v1/flows")).json()["items"]
    assert flows and flows[0]["flow"]["id"] == "dummy_shop_checkout"


@pytest.mark.asyncio
async def test_failed_step_fails_the_gate(api: AsyncClient):
    created = await api.post("/api/v1/ingest/flow-run", json=_flow("failed"), headers=SECRET)
    assert created.json()["gate"] == "FAIL"
    assert created.json()["functional_success"] == 0.5

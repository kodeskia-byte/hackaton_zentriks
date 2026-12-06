"""P3: API keys hasheadas, API_AUTH, scopes, paginación/filtros, CSV seguro, webhooks firmados y anti-SSRF."""

import asyncio
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from httpx import ASGITransport, AsyncClient

from app.services import api_keys, webhooks


@pytest.fixture
async def api(monkeypatch):
    from app.config import get_settings
    from app.db import get_sessionmaker, init_db, reset_engine
    from app.main import app
    from app.services.seed import ensure_seed

    monkeypatch.delenv("API_AUTH", raising=False)
    monkeypatch.delenv("ZENTRIKS_API_TOKEN", raising=False)
    get_settings.cache_clear()
    api_keys.reset_rate_limits()
    await reset_engine()
    await init_db()
    async with get_sessionmaker()() as session:
        await ensure_seed(session, get_settings())
        await session.commit()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
    get_settings.cache_clear()


def _set_auth(monkeypatch, mode: str, token: str | None = None):
    from app.config import get_settings

    monkeypatch.setenv("API_AUTH", mode)
    if token:
        monkeypatch.setenv("ZENTRIKS_API_TOKEN", token)
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_keys_are_hashed_and_shown_once(api: AsyncClient):
    created = await api.post("/api/v1/api-keys", json={"name": "ci", "scopes": ["read"]})
    assert created.status_code == 201, created.text
    key = created.json()["key"]
    assert key.startswith("zk_") and len(key) > 40
    listing = (await api.get("/api/v1/api-keys")).json()
    raw = json.dumps(listing)
    assert key not in raw and "hash" not in raw
    assert listing["items"][0]["prefix"] == key[:10]
    from app.config import get_settings

    assert api_keys.hash_key(key, get_settings()) != key


@pytest.mark.asyncio
async def test_api_auth_all_scopes_and_legacy_token(api: AsyncClient, monkeypatch):
    reader = (await api.post("/api/v1/api-keys", json={"name": "r", "scopes": ["read"]})).json()["key"]
    writer = (await api.post("/api/v1/api-keys", json={"name": "w", "scopes": ["write"]})).json()["key"]
    _set_auth(monkeypatch, "all", token="legacy-admin-token")
    assert (await api.get("/api/v1/runs")).status_code == 401
    assert (await api.get("/api/v1/health")).status_code == 200  # pública
    assert (await api.get("/api/v1/runs", headers={"X-API-Key": reader})).status_code == 200
    assert (await api.get("/api/v1/runs", headers={"Authorization": f"Bearer {reader}"})).status_code == 200
    denied = await api.post("/api/v1/scenarios", json={"name": "x"}, headers={"X-API-Key": reader})
    assert denied.status_code == 403
    allowed = await api.post("/api/v1/scenarios", json={"name": "x", "input": {}, "expected": {}}, headers={"X-API-Key": writer})
    assert allowed.status_code == 201, allowed.text
    assert (await api.post("/api/v1/api-keys", json={"name": "z"}, headers={"X-API-Key": writer})).status_code == 403
    assert (await api.post("/api/v1/api-keys", json={"name": "z"}, headers={"Authorization": "Bearer legacy-admin-token"})).status_code == 201
    assert (await api.get("/api/v1/runs", headers={"X-API-Key": "zk_falsa"})).status_code == 401


@pytest.mark.asyncio
async def test_revoked_key_and_writes_mode(api: AsyncClient, monkeypatch):
    created = (await api.post("/api/v1/api-keys", json={"name": "w", "scopes": ["write"]})).json()
    _set_auth(monkeypatch, "writes", token="adm")
    assert (await api.get("/api/v1/runs")).status_code == 200  # writes: GET abierto
    assert (await api.post("/api/v1/scenarios", json={"name": "x"})).status_code == 401
    await api.delete(f"/api/v1/api-keys/{created['id']}", headers={"Authorization": "Bearer adm"})
    assert (await api.post("/api/v1/scenarios", json={"name": "x"}, headers={"X-API-Key": created["key"]})).status_code == 401


@pytest.mark.asyncio
async def test_rate_limit_per_key(api: AsyncClient, monkeypatch):
    key = (await api.post("/api/v1/api-keys", json={"name": "r"})).json()["key"]
    monkeypatch.setenv("API_RATE_LIMIT_PER_MIN", "3")
    _set_auth(monkeypatch, "all")
    codes = [(await api.get("/api/v1/runs", headers={"X-API-Key": key})).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]


@pytest.mark.asyncio
async def test_off_mode_keeps_demo_open(api: AsyncClient):
    assert (await api.get("/api/v1/runs")).status_code == 200
    assert (await api.post("/api/v1/scenarios", json={"name": "abierto", "input": {}, "expected": {}})).status_code == 201


@pytest.mark.asyncio
async def test_pagination_filters_verdicts_and_csv_escape(api: AsyncClient):
    from app.db import get_sessionmaker
    from app.models.entities import GateResult, Run, utcnow

    await api.post("/api/v1/agents", json={"id": "p3-agent", "name": "P3", "endpoint_url": "http://127.0.0.1:9/invoke", "variant": "custom"})
    async with get_sessionmaker()() as session:
        for i, name in enumerate(["=HYPERLINK(\"http://x\")", "normal", "@SUM(A1)"]):
            session.add(Run(id=f"p3-run-{i}", name=name, agent_id="p3-agent", status="completed", mode="fixed_count", config={},
                            metrics={"functional_success": 0.5, "p95_ms": 100.0, "tasks_completed": 2}, series=[], created_at=utcnow(), updated_at=utcnow()))
        await session.flush()
        session.add(GateResult(id="p3-g-1", run_id="p3-run-0", result="FAIL", rules=[{"name": "min_functional_success", "status": "fail"}], policy_snapshot={}))
        await session.commit()
    page = (await api.get("/api/v1/runs?limit=2&offset=0&agent_id=p3-agent")).json()
    assert page["total"] == 3 and len(page["items"]) == 2
    assert (await api.get("/api/v1/runs?agent_id=p3-agent&from=2000-01-01&to=2000-01-02")).json()["total"] == 0
    assert (await api.get("/api/v1/runs?from=no-es-fecha")).status_code == 400
    verdicts = (await api.get("/api/v1/gate/verdicts?result=FAIL&agent_id=p3-agent")).json()
    assert verdicts["total"] == 1 and verdicts["items"][0]["failed_rules"][0]["name"] == "min_functional_success"
    summary = (await api.get("/api/v1/metrics/summary?window=7d")).json()
    mine = next(item for item in summary["items"] if item["agent_id"] == "p3-agent")
    assert mine["runs"] == 3 and mine["gate_fail_rate"] == 1.0
    csv_text = (await api.get("/api/v1/export/runs?format=csv&agent_id=p3-agent")).text
    lines = csv_text.strip().splitlines()
    assert lines[0].startswith("run_id,name,agent_id")
    assert "'=HYPERLINK" in csv_text and "'@SUM" in csv_text
    assert ",=HYPERLINK" not in csv_text
    results = (await api.get("/api/v1/runs/p3-run-0/results")).json()
    assert results["total"] == 0 and results["items"] == []


def test_signature_roundtrip():
    body = b'{"event":"gate.failed"}'
    header = webhooks.sign(body, "whsec_x")
    assert header.startswith("sha256=")
    assert webhooks.verify_signature(body, header, "whsec_x")
    assert not webhooks.verify_signature(body + b" ", header, "whsec_x")
    assert not webhooks.verify_signature(body, None, "whsec_x")


@pytest.mark.asyncio
async def test_webhook_ssrf_rejected(api: AsyncClient):
    for url in ("http://169.254.169.254/latest/meta-data", "http://evil.example.com/hook", "file:///etc/passwd"):
        response = await api.post("/api/v1/webhooks", json={"url": url, "events": ["gate.failed"]})
        assert response.status_code in {400, 422}, url


class _Receiver(BaseHTTPRequestHandler):
    received: list = []

    def do_POST(self):  # noqa: N802
        body = self.rfile.read(int(self.headers.get("content-length") or 0))
        _Receiver.received.append((body, self.headers.get("X-Zentriks-Signature")))
        self.send_response(204)
        self.end_headers()

    def log_message(self, *_):
        return


@pytest.mark.asyncio
async def test_webhook_test_delivery_is_signed(api: AsyncClient):
    server = HTTPServer(("127.0.0.1", 0), _Receiver)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    _Receiver.received = []
    try:
        created = await api.post("/api/v1/webhooks", json={"url": f"http://127.0.0.1:{server.server_address[1]}/hook", "events": ["run.finished"]})
        assert created.status_code == 201, created.text
        hook = created.json()
        assert hook["secret"].startswith("whsec_")
        assert "secret" not in json.dumps((await api.get("/api/v1/webhooks")).json())
        queued = await api.post(f"/api/v1/webhooks/{hook['id']}/test")
        assert queued.status_code == 202
        for _ in range(50):
            if _Receiver.received:
                break
            await asyncio.sleep(0.05)
        body, signature = _Receiver.received[0]
        assert webhooks.verify_signature(body, signature, hook["secret"])
        assert json.loads(body)["event"] == "run.finished"
        for _ in range(50):
            deliveries = (await api.get(f"/api/v1/webhooks/{hook['id']}/deliveries")).json()["items"]
            if deliveries and deliveries[0]["status"] == "delivered":
                break
            await asyncio.sleep(0.05)
        assert deliveries[0]["status"] == "delivered" and deliveries[0]["last_code"] == 204
    finally:
        server.shutdown()


@pytest.mark.asyncio
async def test_openapi_under_api_prefix(api: AsyncClient):
    spec = (await api.get("/api/v1/openapi.json")).json()
    assert "/api/v1/gate/verdicts" in spec["paths"] and "/api/v1/webhooks" in spec["paths"]
    assert (await api.get("/docs")).status_code in {302, 307}

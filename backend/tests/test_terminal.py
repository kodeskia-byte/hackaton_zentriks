"""Test del endpoint de terminal (/api/v1/flows/run)."""

import pytest
from httpx import ASGITransport, AsyncClient


@pytest.mark.asyncio
async def test_terminal_endpoint_returns_404_for_missing_flow():
    from app.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/v1/flows/run", json={"flow_id": "nonexistent-flow-xyz"})
        assert response.status_code == 404


@pytest.mark.asyncio
async def test_terminal_endpoint_runs_flow_and_returns_output():
    from app.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/api/v1/flows/run",
            json={"flow_id": "zentriks_demo_site", "base_url": "https://zentriks-demo-site.vercel.app", "headed": False, "no_upload": True},
            timeout=160,
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["flow_id"] == "zentriks_demo_site"
        assert "output" in body
        assert "status" in body
        assert body["status"] in {"passed", "failed"}


@pytest.mark.asyncio
async def test_terminal_rejects_path_traversal_flow_id():
    from app.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/v1/flows/run", json={"flow_id": "../../backend/app"})
        assert response.status_code == 422


def test_terminal_history_counts_and_limit(tmp_path):
    from app.routers import flows

    path = tmp_path / "history.json"
    assert flows.load_terminal_history(path) == []
    for i in range(flows.HISTORY_LIMIT + 5):
        flows.append_terminal_history({"flow_id": "a" if i % 2 else "b", "status": "passed", "n": i}, path)
    items = flows.load_terminal_history(path)
    assert len(items) == flows.HISTORY_LIMIT
    payload = flows.history_payload(items)
    assert payload["total"] == flows.HISTORY_LIMIT
    assert payload["items"][0]["n"] == flows.HISTORY_LIMIT + 4  # el más reciente primero
    assert sum(payload["counts"].values()) == flows.HISTORY_LIMIT
    path.write_text("no es json", encoding="utf-8")
    assert flows.load_terminal_history(path) == []


@pytest.mark.asyncio
async def test_terminal_run_records_history(tmp_path, monkeypatch):
    from app.main import app
    from app.routers import flows

    path = tmp_path / "history.json"
    monkeypatch.setattr(flows, "terminal_history_path", lambda: path)

    async def fake_execute(cmd, env, root, flow_id):
        return {"flow_id": flow_id, "returncode": 0, "output": "ok", "status": "passed", "run_id": None, "artifacts": []}

    monkeypatch.setattr(flows, "_execute_flow", fake_execute)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.post("/api/v1/flows/run", json={"flow_id": "zentriks_demo_site"})).status_code == 200
        assert (await client.post("/api/v1/flows/run", json={"flow_id": "zentriks_demo_search"})).status_code == 200
        history = (await client.get("/api/v1/flows/history")).json()
    assert history["total"] == 2
    assert history["counts"] == {"zentriks_demo_site": 1, "zentriks_demo_search": 1}
    assert history["items"][0]["flow_id"] == "zentriks_demo_search"
    assert history["items"][0]["duration_ms"] >= 0


@pytest.mark.asyncio
async def test_flow_definitions_lists_yaml_files():
    from app.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        items = (await client.get("/api/v1/flows/definitions")).json()["items"]
    by_id = {item["id"]: item for item in items}
    assert {"zentriks_demo_site", "zentriks_demo_search", "zentriks_demo_chat"} <= set(by_id)
    search = by_id["zentriks_demo_search"]
    assert search["steps"] == 8
    assert search["read_only"] is True
    assert search["own_test_target"] is True
    assert search["target"] == "${EXT_BASE_URL}"


@pytest.mark.asyncio
async def test_flow_run_stream_emits_lines_then_result(tmp_path, monkeypatch):
    import json

    from app.main import app
    from app.routers import flows

    monkeypatch.setattr(flows, "terminal_history_path", lambda: tmp_path / "history.json")

    def fake_stream(cmd, env, root, emit):
        assert env["PYTHONUNBUFFERED"] == "1"
        emit("zentriks_demo_search: 8 pasos")
        emit("  ✓  1. goto /buscar")
        return 0

    monkeypatch.setattr(flows, "_stream_process", fake_stream)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/v1/flows/run/stream", json={"flow_id": "zentriks_demo_search"})
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/x-ndjson")
        events = [json.loads(line) for line in response.text.splitlines() if line]
        history = (await client.get("/api/v1/flows/history")).json()
    assert [e["type"] for e in events] == ["line", "line", "result"]
    assert events[1]["text"].endswith("goto /buscar")
    assert events[-1]["status"] == "passed"
    assert "goto /buscar" in events[-1]["output"]
    assert history["counts"] == {"zentriks_demo_search": 1}


@pytest.mark.asyncio
async def test_flow_run_stream_404_for_missing_flow():
    from app.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/v1/flows/run/stream", json={"flow_id": "no-existe"})
    assert response.status_code == 404


def test_self_url_uses_listening_socket():
    from app.routers import flows

    class Fake:
        def __init__(self, server):
            self.scope = {"server": server}

    assert flows._self_url(Fake(("127.0.0.1", 8090))) == "http://127.0.0.1:8090"
    assert flows._self_url(Fake(("0.0.0.0", 8000))) == "http://127.0.0.1:8000"
    assert flows._self_url(None) == "http://127.0.0.1:8000"

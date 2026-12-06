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

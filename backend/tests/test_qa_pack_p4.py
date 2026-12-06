"""P4: CORS/origen para la LAN y LLM local compatible con OpenAI (sin clave)."""

from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import Settings

ROOT = Path(__file__).resolve().parents[2]


def test_lan_origins_exact_wildcard_and_public_origin():
    s = Settings(cors_origins="http://192.168.1.50:8080,http://*.local:8080", public_origin="http://10.0.0.7:8080/")
    assert s.origin_allowed("http://192.168.1.50:8080")
    assert s.origin_allowed("http://zentriks.local:8080")
    assert s.origin_allowed("http://qa.oficina.local:8080")
    assert s.origin_allowed("http://10.0.0.7:8080")
    assert not s.origin_allowed("http://evil.example:8080")
    assert not s.origin_allowed("http://zentriks.local:9999")
    assert not s.origin_allowed("http://zentriks.local.evil.com:8080")


def test_llm_openai_compatible_without_key():
    assert Settings(llm_provider="openai_compatible", llm_base_url="http://host.docker.internal:11434/v1").llm_configured
    assert not Settings(llm_provider="openai_compatible", llm_base_url="").llm_configured
    assert not Settings(llm_provider="openai", llm_api_key="").llm_configured
    assert Settings(llm_provider="openai", llm_api_key="x").llm_configured


def test_compose_files_propagate_llm_base_url():
    for path in (ROOT / "docker-compose.yml", ROOT / "deploy" / "intranet" / "docker-compose.intranet.yml"):
        text = path.read_text(encoding="utf-8")
        assert "LLM_BASE_URL" in text, path
    raw = (ROOT / "deploy" / "intranet" / "docker-compose.intranet.yml").read_text(encoding="utf-8")
    lines = [line.split("#", 1)[0].strip() for line in raw.splitlines()]
    assert '- "0.0.0.0:${ZENTRIKS_PORT:-8080}:80"' in lines
    assert not any(line.startswith("build:") for line in lines)  # imágenes locales, sin build (offline)
    assert not any("caddy" in line.lower() for line in lines)
    backend = raw.split("  backend:", 1)[1].split("  frontend:", 1)[0]
    assert "ports:" not in [line.split("#", 1)[0].strip() for line in backend.splitlines()]  # backend no expuesto


@pytest.mark.asyncio
async def test_guard_origin_accepts_listed_lan_origin(monkeypatch):
    from app.config import get_settings
    from app.main import app

    monkeypatch.setenv("CORS_ORIGINS", "http://192.168.1.50:8080")
    get_settings.cache_clear()
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            blocked = await client.post("/api/v1/demo/reset", json={"confirm": False}, headers={"Origin": "http://192.168.9.9:8080"})
            assert blocked.status_code == 403
            allowed = await client.post("/api/v1/demo/reset", json={"confirm": False}, headers={"Origin": "http://192.168.1.50:8080"})
            assert allowed.status_code == 400  # pasa el guard; el endpoint pide confirmación
    finally:
        get_settings.cache_clear()

"""Sala de reuniones de los agentes Z: análisis determinista, preguntas e informe PDF."""

import uuid

import pytest
from httpx import ASGITransport, AsyncClient

from app.services.meeting import AGENTS, answer, build_briefing


def _run(name, agent, success, p95, chaos="none", status="completed", errors=None, mode="fixed_count", created="2026-12-06T10:00:00+00:00"):
    return {
        "id": str(uuid.uuid4()),
        "name": name,
        "agent_id": agent,
        "status": status,
        "mode": mode,
        "created_at": created,
        "config": {"chaos": {"type": chaos, "probability": 1 if chaos != "none" else 0}, "agent": {"variant": agent.replace("demo-", "")}, "seed": 9},
        "metrics": {
            "tasks_completed": 22,
            "functional_success": success,
            "transport_success": 1.0,
            "p95_ms": p95,
            "throughput_per_s": 8.0,
            "peak_concurrency": 4,
            "errors": errors or {},
            "by_scenario": {"order_status": {"functional_success": success}},
            "cost_coverage": 0.0,
        },
    }


def _demo_runs():
    fragile = _run("fragile", "demo-fragile", 0.0, 2600, chaos="http_500", errors={"http_5xx": 22}, created="2026-12-06T10:02:00+00:00")
    resilient = _run("resilient", "demo-resilient", 1.0, 180, chaos="http_500", created="2026-12-06T10:03:00+00:00")
    baseline = _run("baseline", "demo-resilient", 1.0, 120, created="2026-12-06T10:01:00+00:00")
    gates = {
        fragile["id"]: {"result": "FAIL", "rules": [{"name": "min_functional_success", "status": "fail", "reason": "0.0 está bajo 0.95"}, {"name": "max_p95_ms", "status": "fail", "reason": "2600 supera 2000"}]},
        resilient["id"]: {"result": "PASS", "rules": []},
    }
    return [resilient, fragile, baseline], gates


def test_briefing_has_every_agent_with_measured_findings():
    runs, gates = _demo_runs()
    failures = [{"run_id": runs[1]["id"], "trace_id": "abcdef1234", "scenario_id": "order_status", "facts": ["El span get_order (tool) terminó en error con error http_5xx en el intento 0."]}]
    briefing = build_briefing(runs, gates, failures)
    assert [a["id"] for a in briefing["agents"]] == [a["id"] for a in AGENTS]
    by_id = {a["id"]: a for a in briefing["agents"]}
    assert "resilient" in by_id["chaos"]["headline"] and "fragile" in by_id["chaos"]["headline"]
    assert "http_5xx" in by_id["blackbox"]["headline"]
    assert any("abcdef12" in f for f in by_id["blackbox"]["findings"])
    assert by_id["gate"]["headline"].startswith("1 de 2")
    assert "2.6 s" in " ".join(by_id["stress"]["findings"])
    assert by_id["compare"]["metrics"]["delta_exito"] == pytest.approx(1.0)
    assert briefing["summary"]["runs_total"] == 3
    assert briefing["summary"]["gate"] == {"FAIL": 1, "PASS": 1}
    assert all(a["speech"].startswith(f"Soy {a['name']}") for a in briefing["agents"])
    priorities = [r["priority"] for r in briefing["recommendations"]]
    assert priorities == sorted(priorities, key=["alta", "media", "baja"].index)
    texts = " ".join(r["text"] for r in briefing["recommendations"])
    assert "reintentos" in texts and "fragile" in texts
    assert "No promover" in texts


def test_briefing_without_runs_says_so():
    briefing = build_briefing([], {}, [])
    assert briefing["summary"]["runs_total"] == 0
    assert "Todavía no hay ejecuciones" in briefing["overview"]
    assert all(a["status"] == "idle" for a in briefing["agents"])
    assert briefing["recommendations"][0]["text"].startswith("Ejecutar el Demo Lab")


def test_running_runs_are_ignored():
    runs, gates = _demo_runs()
    runs.append(_run("en curso", "demo-fragile", None, None, status="running"))
    assert build_briefing(runs, gates)["summary"]["runs_total"] == 3


def test_answer_routes_by_topic_and_accents():
    runs, gates = _demo_runs()
    briefing = build_briefing(runs, gates)
    assert answer("¿Cómo resistió el agente las fallas?", briefing)["agent"] == "Z-Chaos"
    assert answer("cual fue la latencia p95", briefing)["agent"] == "Z-Stress"
    assert answer("¿Aprueba la política para producción?", briefing)["agent"] == "Z-Gate"
    assert answer("¿Qué recomiendan?", briefing)["recommendations"]
    assert answer("compará el frágil contra el resiliente", briefing)["agent"] == "Z-Compare"
    run_reply = answer(f"explicame la ejecución {runs[1]['id'][:8]}", briefing)
    assert run_reply["agent"] == "Z-BlackBox" and "http_500" in run_reply["text"]
    assert "Revisamos 3 ejecuciones" in answer("hola", briefing)["text"]


def test_pdf_report_renders_all_sections():
    from app.services.report_pdf import build_report

    runs, gates = _demo_runs()
    pdf = build_report(build_briefing(runs, gates), [{"speaker": "Tú", "text": "¿Qué recomiendan?"}, {"speaker": "Z-Gate", "text": "No promover."}])
    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 20_000  # incluye las fotos de los agentes
    empty = build_report(build_briefing([], {}, []))
    assert empty.startswith(b"%PDF")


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


@pytest.mark.asyncio
async def test_meeting_endpoints(api: AsyncClient):
    agents = (await api.get("/api/v1/meeting/agents")).json()["items"]
    assert len(agents) == 5
    briefing = await api.get("/api/v1/meeting/briefing", params={"limit": 10})
    assert briefing.status_code == 200
    assert len(briefing.json()["agents"]) == 5
    reply = await api.post("/api/v1/meeting/ask", json={"question": "¿qué recomiendan?"})
    assert reply.status_code == 200 and reply.json()["text"]
    report = await api.post("/api/v1/meeting/report", json={"transcript": [{"speaker": "Tú", "text": "hola"}]})
    assert report.status_code == 200
    assert report.headers["content-type"] == "application/pdf"
    assert "informe-agentes-z-" in report.headers["content-disposition"]
    assert report.content.startswith(b"%PDF")


def test_briefing_includes_visuals_and_reply_chime():
    runs, gates = _demo_runs()
    briefing = build_briefing(runs, gates)
    visuals = {a["id"]: a["visual"] for a in briefing["agents"]}
    assert [i["label"] for i in visuals["chaos"]["items"]] == ["fragile", "resilient"]
    assert visuals["chaos"]["items"][0]["value"] == 0.0 and visuals["chaos"]["items"][1]["value"] == 100.0
    assert len(visuals["stress"]["items"]) == 3 and visuals["stress"]["target"] == 2000
    assert visuals["blackbox"]["items"][0] == {"label": "http_5xx", "value": 22}
    assert {i["label"]: i["value"] for i in visuals["gate"]["items"]} == {"PASS": 1, "FAIL": 1, "INCONCLUSIVE": 0}
    assert visuals["compare"]["items"][0]["candidate"] == 100.0
    reply = answer("¿cómo resistió las fallas?", briefing)
    assert reply["chime"]["agent"] == "Z-Compare"
    assert reply["followups"]


def test_agent_voices_need_a_key():
    from app.config import Settings
    from app.routers.meeting import agent_voices

    assert agent_voices(Settings(elevenlabs_api_key="", meeting_voices="stress=abc")) == {}
    voices = agent_voices(Settings(elevenlabs_api_key="k", elevenlabs_voice_id="base", meeting_voices="stress=abc, nadie=x"))
    assert voices["stress"] == "abc" and voices["gate"] == "base" and "nadie" not in voices
    # Solo con la clave: cada agente tiene su propia voz por defecto, todas distintas.
    defaults = agent_voices(Settings(elevenlabs_api_key="k", elevenlabs_voice_id="", meeting_voices=""))
    assert set(defaults) == {a["id"] for a in AGENTS} and len(set(defaults.values())) == len(AGENTS)


@pytest.mark.asyncio
async def test_tts_with_key_uses_agent_voice_and_reports_errors(api: AsyncClient, monkeypatch):
    import httpx

    from app.config import get_settings
    from app.routers import meeting as meeting_router

    calls = []

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def post(self, url, headers, json):
            calls.append(url)
            status = 401 if json["text"] == "falla" else 200
            return httpx.Response(status, content=b"ID3audio")

    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-key")
    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "")
    monkeypatch.setenv("MEETING_VOICES", "")
    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(meeting_router, "TTS_CACHE", {})
    get_settings.cache_clear()
    try:
        assert (await api.get("/api/v1/meeting/voice")).json()["provider"] == "elevenlabs"
        ok = await api.post("/api/v1/meeting/tts", json={"agent_id": "chaos", "text": "hola"})
        assert ok.status_code == 200 and ok.content == b"ID3audio"
        assert meeting_router.DEFAULT_VOICES["chaos"] in calls[0]
        bad = await api.post("/api/v1/meeting/tts", json={"agent_id": "gate", "text": "falla"})
        assert bad.status_code == 502 and "401" in bad.json()["detail"]
        assert "401" in (await api.get("/api/v1/meeting/voice")).json()["last_error"]
    finally:
        meeting_router.LAST_TTS_ERROR["detail"] = None
        monkeypatch.delenv("ELEVENLABS_API_KEY")
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_tts_without_voice_returns_409(api: AsyncClient, monkeypatch):
    from app.config import get_settings

    # Independiente de la clave real que haya en .env.
    monkeypatch.setenv("ELEVENLABS_API_KEY", "")
    get_settings.cache_clear()
    try:
        voice = (await api.get("/api/v1/meeting/voice")).json()
        assert voice["provider"] == "browser" and "ELEVENLABS_API_KEY" in voice["reason"]
        response = await api.post("/api/v1/meeting/tts", json={"agent_id": "stress", "text": "hola"})
        assert response.status_code == 409
    finally:
        get_settings.cache_clear()

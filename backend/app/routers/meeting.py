"""Sala de reuniones con los agentes Z: briefing, preguntas e informe PDF."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db import get_db
from app.models.entities import GateResult, Run, Span, TaskSample
from app.routers.http import run_dict, settings_dep, span_dict
from app.services.meeting import AGENTS, FINISHED, answer, build_briefing
from app.services.trace_store import diagnose

router = APIRouter(prefix="/api/v1/meeting", tags=["meeting"])
MAX_RUNS = 100
MAX_FAILURES = 3


async def load_briefing(session: AsyncSession, limit: int = 30, agent_id: str | None = None) -> dict:
    query = select(Run).where(Run.status.in_(FINISHED)).order_by(Run.created_at.desc()).limit(min(max(limit, 1), MAX_RUNS))
    if agent_id:
        query = query.where(Run.agent_id == agent_id)
    rows = (await session.execute(query)).scalars().all()
    runs = [run_dict(row) for row in rows]
    ids = [row.id for row in rows]
    gates: dict[str, dict] = {}
    if ids:
        for gate in (await session.execute(select(GateResult).where(GateResult.run_id.in_(ids)).order_by(GateResult.created_at.desc()))).scalars():
            gates.setdefault(gate.run_id, {"result": gate.result, "rules": gate.rules or [], "policy_id": gate.policy_id})
    failures = await _failures(session, ids)
    return build_briefing(runs, gates, failures, agent_id)


async def _failures(session: AsyncSession, run_ids: list[str]) -> list[dict]:
    """Algunas muestras fallidas (de runs distintos) con el diagnóstico de su traza."""
    if not run_ids:
        return []
    samples = (
        await session.execute(
            select(TaskSample)
            .where(TaskSample.run_id.in_(run_ids), TaskSample.functional_pass.is_(False))
            .order_by(TaskSample.started_at.desc())
            .limit(50)
        )
    ).scalars().all()
    picked, seen = [], set()
    for sample in samples:
        if sample.run_id in seen:
            continue
        seen.add(sample.run_id)
        spans = (await session.execute(select(Span).where(Span.trace_id == sample.trace_id).order_by(Span.start_time))).scalars().all()
        diagnosis = diagnose([span_dict(row) for row in spans])
        picked.append({"run_id": sample.run_id, "trace_id": sample.trace_id, "scenario_id": sample.scenario_id, "error_type": sample.error_type, "facts": diagnosis["facts"]})
        if len(picked) >= MAX_FAILURES:
            break
    return picked


@router.get("/agents")
async def meeting_agents():
    return {"items": AGENTS}


@router.get("/briefing")
async def meeting_briefing(session: AsyncSession = Depends(get_db), limit: int = Query(30, ge=1, le=MAX_RUNS), agent_id: str | None = None):
    """Lo que cada agente Z tiene para decir sobre las últimas ejecuciones."""
    return await load_briefing(session, limit, agent_id)


class AskIn(BaseModel):
    question: str = Field(max_length=500)
    limit: int = Field(30, ge=1, le=MAX_RUNS)
    agent_id: str | None = None


@router.post("/ask")
async def meeting_ask(body: AskIn, session: AsyncSession = Depends(get_db)):
    """Responde una pregunta (escrita o dictada) con el agente Z que corresponde al tema."""
    briefing = await load_briefing(session, body.limit, body.agent_id)
    return answer(body.question, briefing)


class TranscriptItem(BaseModel):
    speaker: str = Field(max_length=60)
    text: str = Field(max_length=2000)


class ReportIn(BaseModel):
    limit: int = Field(30, ge=1, le=MAX_RUNS)
    agent_id: str | None = None
    transcript: list[TranscriptItem] = Field(default_factory=list, max_length=200)


@router.post("/report")
async def meeting_report(body: ReportIn, session: AsyncSession = Depends(get_db)):
    """Informe PDF completo: resumen, análisis por agente, recomendaciones, ejecuciones y transcripción."""
    from app.services.report_pdf import build_report

    briefing = await load_briefing(session, body.limit, body.agent_id)
    pdf = await asyncio.to_thread(build_report, briefing, [item.model_dump() for item in body.transcript])
    name = f"informe-agentes-z-{datetime.now(timezone.utc):%Y%m%d-%H%M}.pdf"
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ---------------------------------------------------------------- voz (opcional, ElevenLabs)

TTS_CACHE: dict[tuple[str, str], bytes] = {}
TTS_CACHE_MAX = 60


# Voces prediseñadas de la biblioteca de ElevenLabs (hablan español con eleven_multilingual_v2).
# Con solo ELEVENLABS_API_KEY cada agente Z ya tiene su propia voz; MEETING_VOICES las reemplaza.
DEFAULT_VOICES = {
    "stress": "pNInz6obpgDQGcFmaJgB",  # Adam: grave, directo
    "chaos": "ErXwobaYiN019PkySvjV",  # Antoni: enérgico
    "blackbox": "TxGEqnHWrfWFTfGW9XjX",  # Josh: analítico
    "gate": "21m00Tcm4TlvDq8ikWAM",  # Rachel: moderadora
    "compare": "EXAVITQu4vr4xnSDxMaL",  # Sarah: comparativa
}
LAST_TTS_ERROR: dict[str, str | None] = {"detail": None}


def agent_voices(settings: Settings) -> dict[str, str]:
    """Voice id por agente: MEETING_VOICES > ELEVENLABS_VOICE_ID > voces por defecto. Vacío sin clave."""
    if not settings.elevenlabs_api_key.strip():
        return {}
    voices: dict[str, str] = {}
    for part in settings.meeting_voices.split(","):
        if "=" in part:
            agent, voice = (item.strip() for item in part.split("=", 1))
            if agent in {a["id"] for a in AGENTS} and voice:
                voices[agent] = voice
    fallback = settings.elevenlabs_voice_id.strip()
    for agent in AGENTS:
        voices.setdefault(agent["id"], fallback or DEFAULT_VOICES[agent["id"]])
    return voices


@router.get("/voice")
async def meeting_voice(settings: Settings = Depends(settings_dep)):
    voices = agent_voices(settings)
    return {
        "provider": "elevenlabs" if voices else "browser",
        "agents": sorted(voices),
        "reason": None if voices else "Falta ELEVENLABS_API_KEY en .env",
        "last_error": LAST_TTS_ERROR["detail"],
    }


def _tts_error(status: int) -> str:
    hints = {
        401: "clave inválida o sin permiso de text-to-speech",
        402: "sin créditos o plan sin acceso a esa voz",
        404: "voice id inexistente en la cuenta",
        422: "texto o modelo rechazado",
        429: "límite de uso alcanzado",
    }
    return f"ElevenLabs HTTP {status}: {hints.get(status, 'error del servicio')}"


class TtsIn(BaseModel):
    agent_id: str = Field(max_length=32)
    text: str = Field(min_length=1, max_length=600)


@router.post("/tts")
async def meeting_tts(body: TtsIn, settings: Settings = Depends(settings_dep)):
    """Audio mp3 con la voz del agente. 409 si no hay voz configurada (el navegador habla en su lugar)."""
    import httpx
    from urllib.parse import quote

    from app.services.alerts import ELEVENLABS_HOST, ELEVENLABS_KEY_HEADER

    voice = agent_voices(settings).get(body.agent_id)
    if not voice:
        raise HTTPException(409, "Voz no configurada")
    key = (voice, body.text)
    audio = TTS_CACHE.get(key)
    if audio is None:
        url = f"{ELEVENLABS_HOST}/v1/text-to-speech/{quote(voice, safe='')}?output_format=mp3_44100_64"
        try:
            async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
                response = await client.post(
                    url,
                    headers={ELEVENLABS_KEY_HEADER: settings.elevenlabs_api_key.strip(), "Accept": "audio/mpeg"},
                    json={"text": body.text, "model_id": settings.elevenlabs_tts_model},
                )
        except httpx.HTTPError as exc:
            LAST_TTS_ERROR["detail"] = f"ElevenLabs no respondió: {type(exc).__name__}"
            raise HTTPException(502, LAST_TTS_ERROR["detail"]) from exc
        if response.status_code != 200:
            LAST_TTS_ERROR["detail"] = _tts_error(response.status_code)
            raise HTTPException(502, LAST_TTS_ERROR["detail"])
        LAST_TTS_ERROR["detail"] = None
        audio = response.content
        if len(TTS_CACHE) >= TTS_CACHE_MAX:
            TTS_CACHE.pop(next(iter(TTS_CACHE)))
        TTS_CACHE[key] = audio
    return Response(audio, media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=3600"})

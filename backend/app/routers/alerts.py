"""Phone alert endpoints. No endpoint accepts a phone number: the destination is ALERT_TO_NUMBER only."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db import get_db
from app.models.entities import AlertEvent, Run, utcnow
from app.routers.http import settings_dep
from app.services import alerts

router = APIRouter(prefix="/api/v1")
FINISHED = {"completed", "failed", "cancelled"}


@router.get("/alerts/status")
async def alerts_status(session: AsyncSession = Depends(get_db), settings: Settings = Depends(settings_dep)):
    since = utcnow() - timedelta(seconds=settings.alert_cooldown_seconds)
    recent = (
        await session.execute(
            select(AlertEvent)
            .where(AlertEvent.created_at >= since, AlertEvent.status.not_in(["suppressed", "error"]))
            .order_by(AlertEvent.created_at.desc())
        )
    ).scalars().all()
    cooldowns: dict[str, dict] = {}
    for row in recent:
        key = f"{row.agent_id}:{row.trigger}"
        if key in cooldowns or row.trigger == "test":
            continue
        remaining = await alerts.cooldown_remaining(session, row.agent_id, row.trigger, settings)
        if remaining > 0:
            cooldowns[key] = {"agent_id": row.agent_id, "trigger": row.trigger, "remaining_seconds": remaining}
    last = (await session.execute(select(AlertEvent).order_by(AlertEvent.created_at.desc()).limit(10))).scalars().all()
    return {
        "requested_mode": settings.alert_requested_mode,
        "effective_mode": settings.alert_effective_mode,
        "ready": settings.alert_ready,
        "missing": settings.alert_missing,
        "fallback": settings.alert_effective_mode != settings.alert_requested_mode,
        "to": alerts.mask_number(settings.alert_to_number) if alerts.number_is_valid(settings) else None,
        "triggers": {
            "gate_fail": settings.alert_on_gate_fail,
            "error_rate_threshold": settings.alert_error_rate_threshold,
            "p95_ms_threshold": settings.alert_p95_ms_threshold,
            "run_failed": settings.alert_on_run_failed,
            "demo_runs": settings.alert_on_demo_runs,
        },
        "cooldown_seconds": settings.alert_cooldown_seconds,
        "cooldowns": list(cooldowns.values()),
        "calls_last_hour": await alerts.calls_last_hour(session),
        "max_calls_per_hour": settings.alert_max_calls_per_hour,
        "events": [alerts.event_dict(row, settings) for row in last],
    }


@router.post("/alerts/test-call")
async def alerts_test_call(session: AsyncSession = Depends(get_db), settings: Settings = Depends(settings_dep)):
    event = await alerts.alert_incident(session, alerts.sample_incident(), settings, ignore_cooldown=True)
    if event is None:
        raise HTTPException(422, "No se pudo preparar la llamada de prueba")
    if event["status"] == "suppressed":
        raise HTTPException(429, f"Llamada suprimida: {event['suppressed_reason']}")
    return event


@router.get("/alerts/events")
async def alerts_events(run_id: str | None = None, session: AsyncSession = Depends(get_db), settings: Settings = Depends(settings_dep)):
    query = select(AlertEvent).order_by(AlertEvent.created_at.desc()).limit(50)
    if run_id:
        query = query.where(AlertEvent.run_id == run_id)
    rows = (await session.execute(query)).scalars().all()
    return {"items": [alerts.event_dict(row, settings) for row in rows], "effective_mode": settings.alert_effective_mode}


@router.post("/runs/{run_id}/alert")
async def alert_run_again(run_id: str, session: AsyncSession = Depends(get_db)):
    run = await session.get(Run, run_id)
    if run is None:
        raise HTTPException(404, "Ejecución no encontrada")
    if run.status not in FINISHED:
        raise HTTPException(409, "La ejecución todavía no termina")
    event = await alerts.maybe_alert(run_id, ignore_cooldown=True)
    if event is None:
        raise HTTPException(422, "Esta ejecución no tiene motivo de alerta (gate PASS o INCONCLUSIVE, métricas bajo umbral)")
    return event


@router.get("/alerts/audio/{name}")
async def alerts_audio(name: str):
    # Único endpoint de la feature sin token: uuid4 imposible de adivinar, solo GET, borrado a los 15 min.
    path = alerts.audio_path(name)
    if path is None:
        raise HTTPException(404, "Audio no encontrado")
    return FileResponse(path, media_type="audio/mpeg")

"""On-call phone alerts when the agent under test fails.

Modes: mock (default, no network) | twilio_say | twilio_eleven_tts | eleven_agent.
Outbound HTTP goes only to the fixed hosts below. The destination number comes only from
ALERT_TO_NUMBER. Phone numbers, keys and tokens are never logged or stored in clear text.
A failure here never reaches the runner: every provider error ends as status "error".
"""

from __future__ import annotations

import asyncio
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote
from xml.sax.saxutils import escape

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import E164, Settings, get_settings
from app.db import get_sessionmaker
from app.models.entities import AlertEvent, GateResult, Run, utcnow
from app.services.event_bus import bus

log = logging.getLogger("zentriks.alerts")

TWILIO_HOST = "https://api.twilio.com"
ELEVENLABS_HOST = "https://api.elevenlabs.io"
ELEVENLABS_KEY_HEADER = "xi-" "api-key"  # nombre del header de autenticación de ElevenLabs (no es un secreto)
HTTP_TIMEOUT_SECONDS = 15.0
AUDIO_DIR = Path("data/alerts")
AUDIO_TTL_SECONDS = 15 * 60
SAY_VOICE = 'language="es-MX" voice="Polly.Mia-Neural"'
TEST_LABEL = "Esto es una prueba de Zentral Agent, no hay incidente real."
REAL_CALL_STATUSES = {"queued", "ringing", "completed"}
_tasks: set[asyncio.Task] = set()

CHAOS_SPOKEN = {
    "http_500": "HTTP 500",
    "http_429": "HTTP 429",
    "latency": "de latencia",
    "timeout": "de timeout",
    "invalid_json": "de JSON inválido",
}


# ---------- masking ----------
def mask_number(number: str | None) -> str | None:
    if not number:
        return None
    number = number.strip()
    if len(number) < 8:
        return "•" * len(number)
    return f"{number[:3]}•••••{number[-4:]}"


def sanitize(text: str, settings: Settings | None = None) -> str:
    """Remove secrets and full phone numbers from provider messages before storing them."""
    settings = settings or get_settings()
    for secret in (settings.twilio_auth_token, settings.twilio_account_sid, settings.elevenlabs_api_key):
        if secret and secret.strip():
            text = text.replace(secret.strip(), "[redacted]")
    text = re.sub(r"\+?\d[\d \-]{6,16}\d", lambda match: mask_number(re.sub(r"[ \-]", "", match.group(0))) or "", text)
    return text[:500]


# ---------- incident ----------
def build_incident(run: Run | dict, metrics: dict | None, gate_report: dict | None) -> dict:
    data = run if isinstance(run, dict) else {
        "id": run.id,
        "name": run.name,
        "agent_id": run.agent_id,
        "status": run.status,
        "demo": run.demo,
        "config": run.config or {},
    }
    config = data.get("config") or {}
    metrics = metrics or {}
    gate_report = gate_report or {}
    success = metrics.get("functional_success")
    chaos = config.get("chaos") or {}
    failed_rules = [
        {"name": rule.get("name"), "observed": rule.get("observed"), "threshold": rule.get("threshold")}
        for rule in gate_report.get("rules") or []
        if rule.get("status") == "fail"
    ]
    return {
        "run_id": data.get("id"),
        "run_name": data.get("name"),
        "agent_id": data.get("agent_id"),
        "agent_name": (config.get("agent") or {}).get("name") or data.get("agent_id"),
        "run_status": data.get("status"),
        "demo": bool(data.get("demo")),
        "error_rate": None if success is None else round(1 - float(success), 4),
        "p95_ms": metrics.get("p95_ms"),
        "p99_ms": metrics.get("p99_ms"),
        "tasks": metrics.get("tasks_completed"),
        "gate_result": gate_report.get("result"),
        "failed_rules": failed_rules,
        "chaos": {"type": chaos.get("type") or "none", "probability": chaos.get("probability") or 0},
        "reasons": [],
        "test": False,
    }


def compute_reasons(incident: dict, settings: Settings) -> list[str]:
    reasons: list[str] = []
    if settings.alert_on_run_failed and incident.get("run_status") == "failed":
        reasons.append("run_failed")
    if incident.get("gate_result") == "INCONCLUSIVE":
        return reasons  # INCONCLUSIVE no dispara por métricas
    if settings.alert_on_gate_fail and incident.get("gate_result") == "FAIL":
        reasons.append("gate_fail")
    error_rate = incident.get("error_rate")
    if error_rate is not None and error_rate >= settings.alert_error_rate_threshold:
        reasons.append("error_rate")
    p95 = incident.get("p95_ms")
    if p95 is not None and p95 > settings.alert_p95_ms_threshold:
        reasons.append("p95")
    return reasons


def _pct(value) -> int:
    return round(float(value) * 100)


def _num(value) -> str:
    number = float(value)
    return str(round(number)) if abs(number) >= 10 or number == int(number) else f"{number:.1f}".replace(".", ",")


def _rule_phrase(rule: dict) -> str:
    name, observed, threshold = rule.get("name"), rule.get("observed"), rule.get("threshold")
    if observed is None or threshold is None:
        return f"la regla {str(name).replace('_', ' ')} no se cumplió"
    if name == "min_functional_success":
        return f"el éxito funcional fue {_pct(observed)} por ciento, bajo el mínimo de {_pct(threshold)}"
    if name == "min_evaluation_coverage":
        return f"la cobertura de evaluación fue {_pct(observed)} por ciento, bajo el mínimo de {_pct(threshold)}"
    if name == "max_p95_ms":
        return f"la latencia p95 fue {_num(observed)} milisegundos, sobre el máximo de {_num(threshold)}"
    if name == "min_evaluated_tasks":
        return f"se evaluaron {_num(observed)} tareas, bajo el mínimo de {_num(threshold)}"
    if name == "max_retries_per_task":
        return f"hubo hasta {_num(observed)} reintentos por tarea, sobre el máximo de {_num(threshold)}"
    return f"la regla {str(name).replace('_', ' ')} no se cumplió"


def incident_text(incident: dict, lang: str = "es") -> str:
    """Spoken summary, ~350 chars max. Every number comes from the incident."""
    if incident.get("test"):
        if lang == "en":
            return "This is a Zentral Agent test, there is no real incident. If you hear this message, phone alerts are working."
        return f"{TEST_LABEL} Si escuchas este mensaje, las alertas por llamada funcionan. No hace falta hacer nada."
    agent = str(incident.get("agent_name") or "sin nombre").replace("-", " ").replace("_", " ").lower()
    reasons = incident.get("reasons") or []
    head = "Alerta de Zentral Agent."
    core: list[str] = []
    optional: list[str] = []
    if "run_failed" in reasons:
        core.append(f"La ejecución del agente {agent} terminó con error.")
    else:
        core.append(f"El agente {agent} falló la prueba.")
    said_p95 = False
    if incident.get("gate_result") == "FAIL" and incident.get("failed_rules"):
        rule = incident["failed_rules"][0]
        said_p95 = rule.get("name") == "max_p95_ms"
        core.append(f"El gate dio FAIL: {_rule_phrase(rule)}.")
    elif incident.get("error_rate") is not None and "error_rate" in reasons:
        core.append(f"La tasa de error fue {_pct(incident['error_rate'])} por ciento.")
    if incident.get("p95_ms") is not None and not said_p95:
        optional.append(f"La latencia p95 fue {_num(incident['p95_ms'])} milisegundos.")
    chaos = incident.get("chaos") or {}
    if chaos.get("type") not in {None, "", "none"}:
        spoken = CHAOS_SPOKEN.get(chaos["type"], str(chaos["type"]).replace("_", " "))
        optional.append(f"Se inyectó chaos {spoken} al {_pct(chaos.get('probability') or 0)} por ciento.")
    tail = "Revisa la ejecución en la consola de Zentral Agent."
    if lang == "en":
        head = "Zentral Agent alert."
        tail = "Check the run in the Zentral Agent console."
    parts = [head, *core, *optional, tail]
    while len(" ".join(parts)) > 350 and optional:
        optional.pop()
        parts = [head, *core, *optional, tail]
    return " ".join(parts)


# ---------- policy ----------
def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


async def calls_last_hour(session: AsyncSession) -> int:
    since = utcnow() - timedelta(hours=1)
    return int(
        await session.scalar(
            select(func.count()).select_from(AlertEvent).where(AlertEvent.created_at >= since, AlertEvent.status.in_(list(REAL_CALL_STATUSES | {"error"})), AlertEvent.mode != "mock")
        )
        or 0
    )


async def cooldown_remaining(session: AsyncSession, agent_id: str | None, trigger: str, settings: Settings) -> int:
    since = utcnow() - timedelta(seconds=settings.alert_cooldown_seconds)
    last = await session.scalar(
        select(AlertEvent.created_at)
        .where(
            AlertEvent.agent_id == agent_id,
            AlertEvent.trigger == trigger,
            AlertEvent.status.not_in(["suppressed", "error"]),
            AlertEvent.created_at >= since,
        )
        .order_by(AlertEvent.created_at.desc())
        .limit(1)
    )
    if last is None:
        return 0
    elapsed = (utcnow() - _aware(last)).total_seconds()
    return max(0, int(settings.alert_cooldown_seconds - elapsed))


async def should_alert(incident: dict, settings: Settings, session: AsyncSession, ignore_cooldown: bool = False) -> tuple[bool, str]:
    reasons = incident.get("reasons") or []
    if not reasons:
        return False, "sin_motivo"
    if incident.get("demo") and not settings.alert_on_demo_runs and not incident.get("test"):
        return False, "demo_desactivado"
    if settings.alert_effective_mode != "mock" and await calls_last_hour(session) >= settings.alert_max_calls_per_hour:
        return False, f"tope_por_hora ({settings.alert_max_calls_per_hour})"
    if not ignore_cooldown:
        remaining = await cooldown_remaining(session, incident.get("agent_id"), reasons[0], settings)
        if remaining > 0:
            return False, f"cooldown ({remaining} s restantes)"
    return True, "ok"


# ---------- providers ----------
def _twilio_twiml_say(text: str) -> str:
    spoken = escape(text, {'"': "&quot;"})
    return f'<Response><Pause length="2"/><Say {SAY_VOICE}>{spoken}</Say><Pause length="1"/><Say {SAY_VOICE}>{spoken}</Say></Response>'


async def _twilio_call(settings: Settings, twiml: str) -> str:
    url = f"{TWILIO_HOST}/2010-04-01/Accounts/{quote(settings.twilio_account_sid.strip(), safe='')}/Calls.json"
    data = {
        "To": settings.alert_to_number.strip(),
        "From": settings.twilio_from_number.strip(),
        "Timeout": str(settings.alert_ring_timeout_seconds),
        "Twiml": twiml,
    }
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS, follow_redirects=False) as client:
        response = await client.post(url, data=data, auth=(settings.twilio_account_sid.strip(), settings.twilio_auth_token.strip()))
    if response.status_code >= 400:
        raise ProviderError(f"Twilio HTTP {response.status_code}: {_provider_message(response)}")
    return str(response.json().get("sid") or "")


async def _eleven_tts(settings: Settings, text: str) -> str:
    url = f"{ELEVENLABS_HOST}/v1/text-to-speech/{quote(settings.elevenlabs_voice_id.strip(), safe='')}?output_format=mp3_44100_128"
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS, follow_redirects=False) as client:
        response = await client.post(
            url,
            headers={ELEVENLABS_KEY_HEADER: settings.elevenlabs_api_key.strip(), "Accept": "audio/mpeg"},
            json={"text": text, "model_id": settings.elevenlabs_tts_model},
        )
    if response.status_code >= 400:
        raise ProviderError(f"ElevenLabs TTS HTTP {response.status_code}: {_provider_message(response)}")
    _purge_old_audio()
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    audio_id = str(uuid.uuid4())
    path = AUDIO_DIR / f"{audio_id}.mp3"
    path.write_bytes(response.content)
    _spawn(_delete_later(path))
    return audio_id


async def _eleven_agent_call(settings: Settings, incident: dict, text: str) -> str:
    rules = ", ".join(f"{rule['name']} observado {rule['observed']} umbral {rule['threshold']}" for rule in incident.get("failed_rules") or [])
    payload: dict = {
        "agent_id": settings.elevenlabs_agent_id.strip(),
        "agent_phone_number_id": settings.elevenlabs_agent_phone_number_id.strip(),
        "to_number": settings.alert_to_number.strip(),
        "conversation_initiation_client_data": {
            "dynamic_variables": {
                "incident_summary": text,
                "run_id": incident.get("run_id") or "prueba",
                "agent_name": incident.get("agent_name") or "",
                "gate_result": incident.get("gate_result") or "sin gate",
                "error_rate_pct": "" if incident.get("error_rate") is None else str(_pct(incident["error_rate"])),
                "p95_ms": "" if incident.get("p95_ms") is None else _num(incident["p95_ms"]),
                "failed_rules": rules or "ninguna",
                "chaos_type": (incident.get("chaos") or {}).get("type") or "none",
            }
        },
    }
    if settings.elevenlabs_allow_override:
        payload["conversation_initiation_client_data"]["conversation_config_override"] = {
            "agent": {"first_message": text, "language": "es"}
        }
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS, follow_redirects=False) as client:
        response = await client.post(
            f"{ELEVENLABS_HOST}/v1/convai/twilio/outbound-call",
            headers={ELEVENLABS_KEY_HEADER: settings.elevenlabs_api_key.strip()},
            json=payload,
        )
    if response.status_code >= 400:
        raise ProviderError(f"ElevenLabs Agents HTTP {response.status_code}: {_provider_message(response)}")
    body = response.json()
    if body.get("success") is False:
        raise ProviderError(f"ElevenLabs Agents: {str(body.get('message') or 'sin detalle')[:200]}")
    return f"conversation_id={body.get('conversation_id') or ''};call_sid={body.get('callSid') or ''}"


class ProviderError(Exception):
    pass


def _provider_message(response: httpx.Response) -> str:
    try:
        body = response.json()
        detail = body.get("message") or body.get("detail") or body
    except ValueError:
        detail = response.text
    return str(detail)[:300]


async def dispatch(incident: dict, text: str, settings: Settings) -> dict:
    """Place the call. Returns status, mode, provider_ref, error, note. Never raises."""
    mode = settings.alert_effective_mode
    note = None if mode == settings.alert_requested_mode else f"modo pedido {settings.alert_requested_mode} incompleto; se usa {mode}"
    if mode == "mock":
        return {"status": "mock", "mode": "mock", "provider_ref": None, "error": None, "note": note}
    try:
        if mode == "twilio_eleven_tts":
            try:
                if not settings.public_base_url.strip():
                    raise ProviderError("falta PUBLIC_BASE_URL")
                audio_id = await _eleven_tts(settings, text)
                play_url = escape(f"{settings.public_base_url.strip().rstrip('/')}/api/v1/alerts/audio/{audio_id}.mp3")
                sid = await _twilio_call(settings, f'<Response><Pause length="2"/><Play>{play_url}</Play></Response>')
                return {"status": "ringing", "mode": mode, "provider_ref": sid, "error": None, "note": note}
            except (ProviderError, httpx.HTTPError) as exc:
                note = f"TTS no disponible ({sanitize(str(exc), settings)}); se usa twilio_say"
                mode = "twilio_say"
        if mode == "twilio_say":
            sid = await _twilio_call(settings, _twilio_twiml_say(text))
            return {"status": "ringing", "mode": mode, "provider_ref": sid, "error": None, "note": note}
        if mode == "eleven_agent":
            ref = await _eleven_agent_call(settings, incident, text)
            return {"status": "ringing", "mode": mode, "provider_ref": ref, "error": None, "note": note}
    except (ProviderError, httpx.HTTPError, ValueError) as exc:
        message = sanitize(f"{type(exc).__name__}: {exc}", settings)
        log.warning("alerta %s falló: %s", mode, message)
        return {"status": "error", "mode": mode, "provider_ref": None, "error": message, "note": note}
    return {"status": "error", "mode": mode, "provider_ref": None, "error": "modo desconocido", "note": note}


# ---------- audio files ----------
def _purge_old_audio() -> None:
    if not AUDIO_DIR.exists():
        return
    limit = datetime.now().timestamp() - AUDIO_TTL_SECONDS
    for path in AUDIO_DIR.glob("*.mp3"):
        try:
            if path.stat().st_mtime < limit:
                path.unlink()
        except OSError:
            continue


async def _delete_later(path: Path) -> None:
    await asyncio.sleep(AUDIO_TTL_SECONDS)
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def audio_path(name: str) -> Path | None:
    if not name.endswith(".mp3"):
        return None
    try:
        audio_id = str(uuid.UUID(name[:-4], version=4))
    except ValueError:
        return None
    if audio_id != name[:-4]:
        return None
    _purge_old_audio()
    path = AUDIO_DIR / f"{audio_id}.mp3"
    return path if path.is_file() else None


# ---------- orchestration ----------
def event_dict(row: AlertEvent, settings: Settings | None = None) -> dict:
    settings = settings or get_settings()
    created = row.created_at
    return {
        "id": row.id,
        "run_id": row.run_id,
        "agent_id": row.agent_id,
        "created_at": None if created is None else _aware(created).isoformat(),
        "trigger": row.trigger,
        "mode": row.mode,
        "status": row.status,
        "suppressed_reason": row.suppressed_reason,
        "provider_ref": row.provider_ref,
        "text": row.text,
        "error": row.error,
        "to": mask_number(settings.alert_to_number) if row.mode != "mock" else None,
    }


async def _record(session: AsyncSession, incident: dict, text: str, trigger: str, result: dict) -> AlertEvent:
    error = result.get("error")
    if result.get("note"):
        error = f"{error} · {result['note']}" if error else result["note"]
    row = AlertEvent(
        id=str(uuid.uuid4()),
        run_id=incident.get("run_id"),
        agent_id=incident.get("agent_id"),
        created_at=utcnow(),
        trigger=trigger,
        mode=result.get("mode") or "mock",
        status=result["status"],
        suppressed_reason=result.get("suppressed_reason"),
        provider_ref=result.get("provider_ref"),
        text=text,
        error=error,
    )
    session.add(row)
    await session.commit()
    return row


async def alert_incident(session: AsyncSession, incident: dict, settings: Settings, ignore_cooldown: bool = False) -> dict | None:
    """Decide, call and record. Returns the event dict, or None when nothing triggered."""
    incident["reasons"] = incident.get("reasons") or compute_reasons(incident, settings)
    ok, why = await should_alert(incident, settings, session, ignore_cooldown=ignore_cooldown)
    if not ok and why in {"sin_motivo", "demo_desactivado"}:
        return None
    trigger = incident["reasons"][0]
    text = incident_text(incident)
    if not ok:
        result = {"status": "suppressed", "mode": settings.alert_effective_mode, "suppressed_reason": why}
    else:
        result = await dispatch(incident, text, settings)
    row = await _record(session, incident, text, trigger, result)
    event = event_dict(row, settings)
    if incident.get("run_id"):
        bus.publish(incident["run_id"], "alert", {"status": row.status, "mode": row.mode, "trigger": row.trigger, "event_id": row.id, "suppressed_reason": row.suppressed_reason})
    log.info("alerta %s · modo %s · estado %s · destino %s", trigger, row.mode, row.status, mask_number(settings.alert_to_number) or "-")
    if row.status in {"mock", "ringing", "queued", "completed"}:
        from app.services import webhooks  # import tardío: evita ciclos

        webhooks.emit("alert.fired", webhooks.build_payload("alert.fired", {"id": incident.get("run_id"), "agent_id": incident.get("agent_id")}, incident.get("gate_result"), {"alert": {"mode": row.mode, "status": row.status, "trigger": row.trigger}}))
    return event


async def maybe_alert(run_id: str, ignore_cooldown: bool = False) -> dict | None:
    settings = get_settings()
    async with get_sessionmaker()() as session:
        run = await session.get(Run, run_id)
        if run is None:
            return None
        gate = (
            await session.execute(select(GateResult).where(GateResult.run_id == run_id).order_by(GateResult.created_at.desc()).limit(1))
        ).scalars().first()
        report = None if gate is None else {"result": gate.result, "rules": gate.rules}
        incident = build_incident(run, run.metrics, report)
        return await alert_incident(session, incident, settings, ignore_cooldown=ignore_cooldown)


def sample_incident() -> dict:
    return {
        "run_id": None,
        "run_name": "Llamada de prueba",
        "agent_id": "zentriks-test",
        "agent_name": "de prueba",
        "run_status": "completed",
        "demo": False,
        "error_rate": None,
        "p95_ms": None,
        "p99_ms": None,
        "tasks": None,
        "gate_result": None,
        "failed_rules": [],
        "chaos": {"type": "none", "probability": 0},
        "reasons": ["test"],
        "test": True,
    }


def _spawn(coro) -> asyncio.Task:
    task = asyncio.create_task(coro)
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return task


async def _safe_maybe_alert(run_id: str) -> None:
    try:
        await maybe_alert(run_id)
    except Exception:  # noqa: BLE001 - una alerta jamás tumba el runner
        log.exception("maybe_alert falló para el run %s", run_id)


def schedule_alert(run_id: str) -> None:
    """Fire-and-forget from the runner, so the run closes without waiting for the call."""
    try:
        _spawn(_safe_maybe_alert(run_id))
    except RuntimeError:
        log.exception("no se pudo programar la alerta del run %s", run_id)


def number_is_valid(settings: Settings) -> bool:
    return bool(E164.match(settings.alert_to_number.strip()))

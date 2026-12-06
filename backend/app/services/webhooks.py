"""Webhooks firmados: run.finished, gate.failed, gate.passed, alert.fired.

Cuerpo JSON con cabecera `X-Zentriks-Signature: sha256=<HMAC-SHA256 del cuerpo con el secret>`.
Anti-SSRF: el destino pasa por safety.assert_target_allowed (ALLOWED_TARGETS o WEBHOOK_ALLOWED_HOSTS),
sin redirecciones, timeout 5 s y 3 reintentos con backoff (1 s, 5 s, 15 s). Nunca bloquea el runner.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import uuid
from datetime import datetime, timezone

import httpx
from sqlalchemy import select

from app.config import Settings, get_settings
from app.db import get_sessionmaker
from app.models.entities import Webhook, WebhookDelivery, utcnow
from app.services.safety import TargetRejected, assert_target_allowed

log = logging.getLogger("zentriks.webhooks")
EVENTS = ("run.finished", "gate.failed", "gate.passed", "alert.fired")
BACKOFF_SECONDS = (1, 5, 15)
TIMEOUT_SECONDS = 5.0
_tasks: set[asyncio.Task] = set()


def sign(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def verify_signature(body: bytes, header: str | None, secret: str) -> bool:
    return bool(header) and hmac.compare_digest(sign(body, secret), header)


def assert_webhook_target(url: str, settings: Settings) -> None:
    allowed = settings.webhook_allowed_hosts.strip()
    scoped = settings.model_copy(update={"allowed_targets": allowed}) if allowed else settings
    assert_target_allowed(url, scoped)


def build_payload(event: str, run: dict | None = None, gate_result: str | None = None, extra: dict | None = None) -> dict:
    run = run or {}
    metrics = run.get("metrics") or {}
    return {
        "event": event,
        "run_id": run.get("id"),
        "agent_id": run.get("agent_id"),
        "status": run.get("status"),
        "gate_result": gate_result,
        "metrics": {k: metrics.get(k) for k in ("functional_success", "p95_ms", "tasks_completed", "injection_block_rate", "unauthorized_actions")},
        "at": datetime.now(timezone.utc).isoformat(),
        **(extra or {}),
    }


async def _deliver(webhook_id: str, url: str, secret: str, payload: dict, delivery_id: str, backoff: tuple[int, ...] = BACKOFF_SECONDS) -> None:
    body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
    headers = {"Content-Type": "application/json", "X-Zentriks-Event": payload["event"], "X-Zentriks-Signature": sign(body, secret), "User-Agent": "Zentriks-Webhooks/1.0"}
    status, code, error = "failed", None, None
    attempts = 0
    for attempt in range(len(backoff) + 1):
        attempts = attempt + 1
        try:
            assert_webhook_target(url, get_settings())
            async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, follow_redirects=False) as client:
                response = await client.post(url, content=body, headers=headers)
            code = response.status_code
            if 200 <= code < 300:
                status, error = "delivered", None
                break
            error = f"HTTP {code}"
        except TargetRejected as exc:
            error = f"destino rechazado: {exc}"
            break  # no se reintenta un destino prohibido
        except httpx.HTTPError as exc:
            error = type(exc).__name__
        if attempt < len(backoff):
            await asyncio.sleep(backoff[attempt])
    async with get_sessionmaker()() as session:
        row = await session.get(WebhookDelivery, delivery_id)
        if row is not None:
            row.status, row.attempts, row.last_code, row.last_error, row.updated_at = status, attempts, code, (error or None) and error[:300], utcnow()
            await session.commit()
    if status != "delivered":
        log.warning("webhook %s: entrega %s fallida (%s)", webhook_id, delivery_id, error)


async def queue(webhook: Webhook, payload: dict, backoff: tuple[int, ...] = BACKOFF_SECONDS) -> str:
    delivery_id = str(uuid.uuid4())
    async with get_sessionmaker()() as session:
        session.add(WebhookDelivery(id=delivery_id, webhook_id=webhook.id, event=payload["event"], status="pending", attempts=0, run_id=payload.get("run_id"), created_at=utcnow(), updated_at=utcnow()))
        await session.commit()
    task = asyncio.create_task(_deliver(webhook.id, webhook.url, webhook.secret, payload, delivery_id, backoff))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return delivery_id


async def _emit(event: str, payload: dict) -> None:
    try:
        async with get_sessionmaker()() as session:
            hooks = (await session.execute(select(Webhook).where(Webhook.active.is_(True)))).scalars().all()
        for hook in hooks:
            if event in (hook.events or []):
                await queue(hook, payload)
    except Exception:  # noqa: BLE001 - un webhook jamás tumba el runner
        log.exception("no se pudieron encolar webhooks para %s", event)


def emit(event: str, payload: dict) -> None:
    """Fire-and-forget desde el runner o las alertas."""
    try:
        task = asyncio.create_task(_emit(event, payload))
        _tasks.add(task)
        task.add_done_callback(_tasks.discard)
    except RuntimeError:
        log.exception("sin event loop para emitir %s", event)

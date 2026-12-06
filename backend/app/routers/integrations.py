"""API para integraciones: API keys, webhooks, veredictos del Gate, resúmenes y export CSV.

Todas las listas usan `limit`/`offset` y responden `{items, total, limit, offset}`.
"""

from __future__ import annotations

import csv
import io
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db import get_db
from app.models.entities import ApiKey, GateResult, Run, TaskSample, Webhook, WebhookDelivery, utcnow
from app.routers.http import iso, run_dict, sample_dict, settings_dep
from app.services import api_keys, webhooks
from app.services.safety import TargetRejected, csv_cell

router = APIRouter(prefix="/api/v1")
RUN_CSV_HEADER = ["run_id", "name", "agent_id", "mode", "status", "created_at", "finished_at", "tasks_completed", "functional_success", "p95_ms", "gate_result"]


# ------------------------------------------------------------------ esquemas
class ApiKeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=120, examples=["ci-pipeline"])
    scopes: list[Literal["read", "write", "admin"]] = Field(default_factory=lambda: ["read"], examples=[["read"]])


class ApiKeyOut(BaseModel):
    id: str
    name: str
    prefix: str = Field(examples=["zk_AbCdEfG"])
    scopes: list[str]
    created_at: str | None
    last_used_at: str | None
    revoked: bool


class ApiKeyCreated(ApiKeyOut):
    key: str = Field(description="La clave completa. Se muestra solo esta vez.", examples=["zk_EJEMPLO_no_es_una_clave_real"])


class WebhookIn(BaseModel):
    url: str = Field(examples=["http://127.0.0.1:9000/hook"])
    events: list[Literal["run.finished", "gate.failed", "gate.passed", "alert.fired"]] = Field(min_length=1, examples=[["gate.failed", "run.finished"]])
    active: bool = True


class WebhookOut(BaseModel):
    id: str
    url: str
    events: list[str]
    active: bool
    created_at: str | None


class WebhookCreated(WebhookOut):
    secret: str = Field(description="Secreto para verificar X-Zentriks-Signature. Se muestra solo esta vez.", examples=["whsec_EJEMPLO"])


def _page(items: list, total: int, limit: int, offset: int) -> dict:
    return {"items": items, "total": total, "limit": limit, "offset": offset}


def _parse_when(value: str | None, field: str) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(422, f"{field} debe ser una fecha ISO 8601 (p. ej. 2026-12-06 o 2026-12-06T10:00:00Z)") from exc
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _key_out(row: ApiKey) -> dict:
    return {"id": row.id, "name": row.name, "prefix": row.prefix, "scopes": row.scopes or [], "created_at": iso(row.created_at), "last_used_at": iso(row.last_used_at), "revoked": row.revoked}


def _hook_out(row: Webhook) -> dict:
    return {"id": row.id, "url": row.url, "events": row.events or [], "active": row.active, "created_at": iso(row.created_at)}


# ------------------------------------------------------------------ API keys
@router.post("/api-keys", status_code=201, tags=["api-keys"], response_model=ApiKeyCreated, summary="Crear API key",
             description="Genera una clave `zk_…`. Solo se guarda su hash; la clave completa se devuelve una única vez.")
async def create_api_key(body: ApiKeyIn, session: AsyncSession = Depends(get_db), settings: Settings = Depends(settings_dep)):
    key = api_keys.generate_key()
    row = ApiKey(id=str(uuid.uuid4()), name=body.name, prefix=api_keys.display_prefix(key), key_hash=api_keys.hash_key(key, settings),
                 scopes=sorted(set(body.scopes)), created_at=utcnow(), revoked=False)
    session.add(row)
    await session.commit()
    return {**_key_out(row), "key": key}


@router.get("/api-keys", tags=["api-keys"], summary="Listar API keys", description="Nunca devuelve la clave ni su hash.")
async def list_api_keys(session: AsyncSession = Depends(get_db), limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    total = await session.scalar(select(func.count()).select_from(ApiKey))
    rows = (await session.execute(select(ApiKey).order_by(ApiKey.created_at.desc()).limit(limit).offset(offset))).scalars().all()
    return _page([_key_out(row) for row in rows], total or 0, limit, offset)


@router.delete("/api-keys/{key_id}", tags=["api-keys"], summary="Revocar API key")
async def revoke_api_key(key_id: str, session: AsyncSession = Depends(get_db)):
    row = await session.get(ApiKey, key_id)
    if row is None:
        raise HTTPException(404, "API key no encontrada")
    row.revoked = True
    await session.commit()
    return _key_out(row)


# ------------------------------------------------------------------ webhooks
@router.post("/webhooks", status_code=201, tags=["webhooks"], response_model=WebhookCreated, summary="Registrar webhook",
             description="El destino debe estar en WEBHOOK_ALLOWED_HOSTS (o en ALLOWED_TARGETS si esa lista está vacía). El secreto se muestra una vez.")
async def create_webhook(body: WebhookIn, session: AsyncSession = Depends(get_db), settings: Settings = Depends(settings_dep)):
    try:
        webhooks.assert_webhook_target(body.url, settings)
    except TargetRejected as exc:
        raise HTTPException(400, f"Destino de webhook no permitido: {exc}") from exc
    secret = "whsec_" + secrets.token_urlsafe(24)
    row = Webhook(id=str(uuid.uuid4()), url=body.url, events=sorted(set(body.events)), secret=secret, active=body.active, created_at=utcnow())
    session.add(row)
    await session.commit()
    return {**_hook_out(row), "secret": secret}


@router.get("/webhooks", tags=["webhooks"], summary="Listar webhooks")
async def list_webhooks(session: AsyncSession = Depends(get_db), limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    total = await session.scalar(select(func.count()).select_from(Webhook))
    rows = (await session.execute(select(Webhook).order_by(Webhook.created_at.desc()).limit(limit).offset(offset))).scalars().all()
    return _page([_hook_out(row) for row in rows], total or 0, limit, offset)


@router.delete("/webhooks/{webhook_id}", tags=["webhooks"], summary="Eliminar webhook")
async def delete_webhook(webhook_id: str, session: AsyncSession = Depends(get_db)):
    row = await session.get(Webhook, webhook_id)
    if row is None:
        raise HTTPException(404, "Webhook no encontrado")
    await session.delete(row)
    await session.commit()
    return {"deleted": webhook_id}


@router.post("/webhooks/{webhook_id}/test", status_code=202, tags=["webhooks"], summary="Enviar un evento de prueba")
async def test_webhook(webhook_id: str, session: AsyncSession = Depends(get_db)):
    row = await session.get(Webhook, webhook_id)
    if row is None:
        raise HTTPException(404, "Webhook no encontrado")
    payload = webhooks.build_payload((row.events or ["run.finished"])[0], {"id": None, "agent_id": None, "status": "test"}, None, {"test": True})
    delivery_id = await webhooks.queue(row, payload)
    return {"queued": True, "delivery_id": delivery_id, "event": payload["event"]}


@router.get("/webhooks/{webhook_id}/deliveries", tags=["webhooks"], summary="Entregas de un webhook")
async def list_deliveries(webhook_id: str, session: AsyncSession = Depends(get_db), limit: int = Query(20, ge=1, le=200), offset: int = Query(0, ge=0)):
    base = select(WebhookDelivery).where(WebhookDelivery.webhook_id == webhook_id)
    total = await session.scalar(select(func.count()).select_from(base.subquery()))
    rows = (await session.execute(base.order_by(WebhookDelivery.created_at.desc()).limit(limit).offset(offset))).scalars().all()
    items = [{"id": r.id, "event": r.event, "status": r.status, "attempts": r.attempts, "last_code": r.last_code, "last_error": r.last_error, "run_id": r.run_id, "created_at": iso(r.created_at)} for r in rows]
    return _page(items, total or 0, limit, offset)


# ------------------------------------------------------------------ datos
@router.get("/runs/{run_id}/results", tags=["runs"], summary="Resultados por tarea", description="Muestras del run con su evaluación funcional.")
async def run_results(run_id: str, session: AsyncSession = Depends(get_db), limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0), passed: bool | None = None):
    if await session.get(Run, run_id) is None:
        raise HTTPException(404, "Ejecución no encontrada")
    base = select(TaskSample).where(TaskSample.run_id == run_id)
    if passed is not None:
        base = base.where(TaskSample.functional_pass.is_(passed))
    total = await session.scalar(select(func.count()).select_from(base.subquery()))
    rows = (await session.execute(base.order_by(TaskSample.task_index).limit(limit).offset(offset))).scalars().all()
    items = []
    for row in rows:
        item = sample_dict(row)
        item["evaluation_reason"] = (row.response or {}).get("evaluation_reason") if isinstance(row.response, dict) else None
        items.append(item)
    return _page(items, total or 0, limit, offset)


@router.get("/gate/verdicts", tags=["gate"], summary="Últimos veredictos del Gate")
async def gate_verdicts(
    session: AsyncSession = Depends(get_db),
    agent_id: str | None = None,
    result: Literal["PASS", "FAIL", "INCONCLUSIVE"] | None = None,
    from_: str | None = Query(None, alias="from"),
    to: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    base = select(GateResult, Run).join(Run, Run.id == GateResult.run_id)
    if agent_id:
        base = base.where(Run.agent_id == agent_id)
    if result:
        base = base.where(GateResult.result == result)
    if (start := _parse_when(from_, "from")) is not None:
        base = base.where(GateResult.created_at >= start)
    if (end := _parse_when(to, "to")) is not None:
        base = base.where(GateResult.created_at <= end)
    total = await session.scalar(select(func.count()).select_from(base.subquery()))
    rows = (await session.execute(base.order_by(GateResult.created_at.desc()).limit(limit).offset(offset))).all()
    items = [
        {
            "id": gate.id, "run_id": run.id, "run_name": run.name, "agent_id": run.agent_id, "result": gate.result, "policy_id": gate.policy_id,
            "failed_rules": [r for r in (gate.rules or []) if r.get("status") == "fail"], "created_at": iso(gate.created_at),
        }
        for gate, run in rows
    ]
    return _page(items, total or 0, limit, offset)


@router.get("/metrics/summary", tags=["metrics"], summary="Resumen por agente",
            description="Por agente en la ventana (`7d`, `24h`, `30d`): runs, éxito medio, p95 medio y tasa de FAIL del Gate.")
async def metrics_summary(session: AsyncSession = Depends(get_db), window: str = Query("7d", pattern=r"^\d{1,3}[hd]$")):
    amount, unit = int(window[:-1]), window[-1]
    since = utcnow() - (timedelta(hours=amount) if unit == "h" else timedelta(days=amount))
    runs = (await session.execute(select(Run).where(Run.created_at >= since, Run.status.in_(["completed", "failed", "cancelled"])))).scalars().all()
    gates = (await session.execute(select(GateResult).where(GateResult.created_at >= since))).scalars().all()
    latest_gate: dict[str, str] = {}
    for gate in sorted(gates, key=lambda g: g.created_at):
        latest_gate[gate.run_id] = gate.result
    agents: dict[str, dict] = {}
    for run in runs:
        bucket = agents.setdefault(run.agent_id, {"agent_id": run.agent_id, "runs": 0, "_success": [], "_p95": [], "evaluated": 0, "failed": 0})
        bucket["runs"] += 1
        metrics = run.metrics or {}
        if metrics.get("functional_success") is not None:
            bucket["_success"].append(metrics["functional_success"])
        if metrics.get("p95_ms") is not None:
            bucket["_p95"].append(metrics["p95_ms"])
        if run.id in latest_gate:
            bucket["evaluated"] += 1
            bucket["failed"] += latest_gate[run.id] == "FAIL"
    items = []
    for bucket in agents.values():
        success, p95 = bucket.pop("_success"), bucket.pop("_p95")
        items.append({**bucket, "avg_functional_success": sum(success) / len(success) if success else None,
                      "avg_p95_ms": sum(p95) / len(p95) if p95 else None,
                      "gate_fail_rate": bucket["failed"] / bucket["evaluated"] if bucket["evaluated"] else None})
    items.sort(key=lambda item: item["runs"], reverse=True)
    return {"window": window, "since": iso(since), "items": items, "total": len(items)}


@router.get("/export/runs", tags=["export"], summary="Exportar runs (CSV o JSON)",
            description="Cabecera CSV estable. Las celdas que empiezan con = + - @ se prefijan con ' (anti CSV injection).")
async def export_runs(
    session: AsyncSession = Depends(get_db),
    format: str = Query("csv", pattern="^(json|csv)$"),
    agent_id: str | None = None,
    status: str | None = None,
    from_: str | None = Query(None, alias="from"),
    to: str | None = None,
    limit: int = Query(1000, ge=1, le=5000),
):
    query = select(Run)
    if agent_id:
        query = query.where(Run.agent_id == agent_id)
    if status:
        query = query.where(Run.status == status)
    if (start := _parse_when(from_, "from")) is not None:
        query = query.where(Run.created_at >= start)
    if (end := _parse_when(to, "to")) is not None:
        query = query.where(Run.created_at <= end)
    runs = (await session.execute(query.order_by(Run.created_at.desc()).limit(limit))).scalars().all()
    gates = {}
    if runs:
        for gate in (await session.execute(select(GateResult).where(GateResult.run_id.in_([r.id for r in runs])).order_by(GateResult.created_at))).scalars():
            gates[gate.run_id] = gate.result
    if format == "json":
        return {"items": [{**run_dict(r), "gate_result": gates.get(r.id)} for r in runs], "total": len(runs)}
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(RUN_CSV_HEADER)
    for r in runs:
        m = r.metrics or {}
        writer.writerow([r.id, csv_cell(r.name), csv_cell(r.agent_id), csv_cell(r.mode), csv_cell(r.status), iso(r.created_at) or "", iso(r.finished_at) or "",
                         m.get("tasks_completed", ""), "" if m.get("functional_success") is None else round(m["functional_success"], 4),
                         "" if m.get("p95_ms") is None else round(m["p95_ms"], 1), gates.get(r.id, "")])
    return Response(buffer.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="zentral-agent-runs.csv"'})

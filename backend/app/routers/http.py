"""REST API under /api/v1."""

from __future__ import annotations

import asyncio
import csv
import io
import re
import secrets
import uuid
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import Response
from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.db import get_db
from app.models.entities import Agent, GateResult, Policy, Run, Scenario, ScenarioRevision, Span, TaskSample, utcnow
from app.schemas.api import AgentIn, EvaluateIn, IngestIn, PolicyIn, ResetIn, RunIn, ScenarioIn
from app.services.adapters import invoke_agent
from app.services.compare import compare_runs
from app.services.gate import evaluate_policy
from app.services.event_bus import bus
from app.services.runner import ActiveRunError, engine, load_agent_snapshot
from app.services.safety import TargetRejected, assert_target_allowed, csv_cell, redact
from app.services.trace_store import diagnose, save_spans, span_from_payload

router = APIRouter(prefix="/api/v1")
SLUG = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
SIDE_EFFECT_TAGS = {"write", "side_effect", "payment", "email"}


def iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def public_config(config: dict | None) -> dict:
    data = dict(config or {})
    agent = dict(data.get("agent") or {})
    agent.pop("secret_ref", None)
    data["agent"] = agent
    return data


def agent_dict(row: Agent) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "description": row.description,
        "endpoint_url": row.endpoint_url,
        "method": row.method,
        "adapter_mode": row.adapter_mode,
        "headers": redact(row.headers or {}),
        "secret_ref": row.secret_ref,
        "timeout_ms": row.timeout_ms,
        "request_template": row.request_template or {},
        "response_paths": row.response_paths or {},
        "instrumentation": row.instrumentation,
        "variant": row.variant,
        "mode": row.mode,
        "chaos_supported": row.chaos_supported,
        "project": row.project,
        "archived": row.archived,
        "created_at": iso(row.created_at),
        "updated_at": iso(row.updated_at),
    }


def scenario_dict(row: Scenario) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "description": row.description,
        "input": row.input or {},
        "expected": row.expected or {},
        "weight": row.weight,
        "tags": row.tags or [],
        "version": row.version,
        "project": row.project,
        "archived": row.archived,
        "created_at": iso(row.created_at),
        "updated_at": iso(row.updated_at),
    }


def run_dict(row: Run) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "agent_id": row.agent_id,
        "status": row.status,
        "mode": row.mode,
        "demo": row.demo,
        "demo_step": row.demo_step,
        "config": public_config(row.config),
        "metrics": row.metrics,
        "series": row.series or [],
        "error": row.error,
        "samples_truncated": row.samples_truncated,
        "created_at": iso(row.created_at),
        "started_at": iso(row.started_at),
        "finished_at": iso(row.finished_at),
    }


def sample_dict(row: TaskSample) -> dict:
    return {
        "id": row.id,
        "run_id": row.run_id,
        "task_index": row.task_index,
        "task_id": row.task_id,
        "scenario_id": row.scenario_id,
        "trace_id": row.trace_id,
        "status": row.status,
        "functional_pass": row.functional_pass,
        "transport_ok": row.transport_ok,
        "http_status": row.http_status,
        "latency_ms": row.latency_ms,
        "error_type": row.error_type,
        "request": row.request,
        "response": row.response,
        "started_at": iso(row.started_at),
        "finished_at": iso(row.finished_at),
    }


def span_dict(row: Span) -> dict:
    return {
        "id": row.id,
        "run_id": row.run_id,
        "trace_id": row.trace_id,
        "parent_span_id": row.parent_span_id,
        "task_id": row.task_id,
        "scenario_id": row.scenario_id,
        "type": row.type,
        "name": row.name,
        "status": row.status,
        "error_type": row.error_type,
        "attempt": row.attempt,
        "start_time": row.start_time,
        "end_time": row.end_time,
        "duration_ms": row.duration_ms,
        "attributes": row.attributes or {},
    }


def new_slug(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


def settings_dep() -> Settings:
    return get_settings()


async def require_agent(session: AsyncSession, agent_id: str) -> Agent:
    row = await session.get(Agent, agent_id)
    if row is None or row.archived:
        raise HTTPException(404, "Agente no encontrado")
    return row


@router.get("/health")
async def health(session: AsyncSession = Depends(get_db), settings: Settings = Depends(settings_dep)):
    database = "ok"
    try:
        await session.execute(select(1))
    except Exception:
        database = "down"
    agent = await _probe(settings.demo_agent_url.rsplit("/", 1)[0] + "/health")
    tools = await _probe(settings.demo_tools_url.rstrip("/") + "/health")
    overall = "ok" if database == "ok" and agent == "ok" and tools == "ok" else "degraded"
    return {
        "status": overall,
        "version": settings.version,
        "database": database,
        "agent_demo": agent,
        "tools_demo": tools,
        "llm_configured": settings.llm_configured,
        "local_demo": True,
        "time": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/meta")
async def meta(settings: Settings = Depends(settings_dep)):
    return {
        "version": settings.version,
        "max_vus": min(settings.max_vus, 100),
        "max_active_runs": settings.max_active_runs,
        "max_tasks": settings.max_tasks,
        "max_duration_seconds": settings.max_duration_seconds,
        "max_rps": settings.max_rps,
        "llm_configured": settings.llm_configured,
        "llm_provider": settings.llm_provider or None,
        "local_only": True,
        "allowlist_configured": True,
    }


@router.get("/stats")
async def stats(session: AsyncSession = Depends(get_db)):
    agents = await session.scalar(select(func.count()).select_from(Agent).where(Agent.archived.is_(False)))
    runs = await session.scalar(select(func.count()).select_from(Run))
    latest = (await session.execute(select(Run).order_by(Run.created_at.desc()).limit(1))).scalars().first()
    recent = (await session.execute(select(Run).order_by(Run.created_at.desc()).limit(6))).scalars().all()
    metrics = latest.metrics if latest else None
    return {
        "agents": agents or 0,
        "runs": runs or 0,
        "last_functional_success": None if not metrics else metrics.get("functional_success"),
        "last_p95_ms": None if not metrics else metrics.get("p95_ms"),
        "last_cost_usd": None if not metrics else metrics.get("cost_usd"),
        "recent": [run_dict(row) for row in recent],
    }


@router.get("/agents")
async def list_agents(session: AsyncSession = Depends(get_db), limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    total = await session.scalar(select(func.count()).select_from(Agent).where(Agent.archived.is_(False)))
    rows = (await session.execute(select(Agent).where(Agent.archived.is_(False)).order_by(Agent.name).limit(limit).offset(offset))).scalars().all()
    return {"items": [agent_dict(row) for row in rows], "total": total or 0, "limit": limit, "offset": offset}


@router.post("/agents", status_code=201)
async def create_agent(body: AgentIn, session: AsyncSession = Depends(get_db), settings: Settings = Depends(settings_dep)):
    _guard_target(body.endpoint_url, settings)
    _reject_sensitive_headers(body.headers)
    agent_id = body.id or new_slug("agent")
    if not SLUG.match(agent_id):
        raise HTTPException(422, "Identificador inválido")
    if await session.get(Agent, agent_id):
        raise HTTPException(409, "Ese identificador ya existe")
    if body.mode == "llm" and not settings.llm_configured:
        raise HTTPException(422, "LLM no configurado")
    row = Agent(id=agent_id, created_at=utcnow(), updated_at=utcnow(), **body.model_dump(exclude={"id"}))
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return agent_dict(row)


@router.get("/agents/{agent_id}")
async def get_agent(agent_id: str, session: AsyncSession = Depends(get_db)):
    return agent_dict(await require_agent(session, agent_id))


@router.patch("/agents/{agent_id}")
async def patch_agent(agent_id: str, body: AgentIn, session: AsyncSession = Depends(get_db), settings: Settings = Depends(settings_dep)):
    row = await require_agent(session, agent_id)
    _guard_target(body.endpoint_url, settings)
    _reject_sensitive_headers(body.headers)
    if body.mode == "llm" and not settings.llm_configured:
        raise HTTPException(422, "LLM no configurado")
    for key, value in body.model_dump(exclude={"id"}).items():
        setattr(row, key, value)
    row.updated_at = utcnow()
    await session.commit()
    await session.refresh(row)
    return agent_dict(row)


@router.delete("/agents/{agent_id}")
async def delete_agent(agent_id: str, session: AsyncSession = Depends(get_db)):
    row = await require_agent(session, agent_id)
    used = await session.scalar(select(func.count()).select_from(Run).where(Run.agent_id == agent_id))
    if used:
        row.archived = True
        row.updated_at = utcnow()
        await session.commit()
        return {"archived": True}
    await session.delete(row)
    await session.commit()
    return {"deleted": True}


@router.post("/agents/{agent_id}/check")
async def check_agent(agent_id: str, session: AsyncSession = Depends(get_db), settings: Settings = Depends(settings_dep)):
    row = await require_agent(session, agent_id)
    if row.mode == "llm" and not settings.llm_configured:
        return {"ok": False, "error": "LLM no configurado", "mode": row.mode}
    try:
        _guard_target(row.endpoint_url, settings)
    except HTTPException as exc:
        return {"ok": False, "error": exc.detail}
    payload = {
        "run_id": "connection-check",
        "trace_id": str(uuid.uuid4()),
        "session_id": "connection-check",
        "task_id": "connection-check",
        "scenario_id": "connection_check",
        "task_index": 0,
        "input": {"message": "ping"},
        "mode": row.mode,
        "variant": row.variant,
        "seed": 1,
    }
    async with httpx.AsyncClient(follow_redirects=False) as client:
        result = await invoke_agent(client, row.endpoint_url, payload, row.headers or {}, row.timeout_ms / 1000)
    return {
        "ok": bool(result.transport_ok and result.body and result.body.get("task_status") == "completed"),
        "status_code": result.status_code,
        "error": result.error_message,
        "error_type": result.error_type,
        "task_status": None if not result.body else result.body.get("task_status"),
        "mode": row.mode,
        "variant": row.variant,
    }


@router.get("/scenarios")
async def list_scenarios(session: AsyncSession = Depends(get_db), limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    query = select(Scenario).where(Scenario.archived.is_(False))
    total = await session.scalar(select(func.count()).select_from(Scenario).where(Scenario.archived.is_(False)))
    rows = (await session.execute(query.order_by(Scenario.name).limit(limit).offset(offset))).scalars().all()
    return {"items": [scenario_dict(row) for row in rows], "total": total or 0, "limit": limit, "offset": offset}


@router.post("/scenarios", status_code=201)
async def create_scenario(body: ScenarioIn, session: AsyncSession = Depends(get_db)):
    scenario_id = body.id or new_slug("scenario")
    if not SLUG.match(scenario_id):
        raise HTTPException(422, "Identificador inválido")
    if await session.get(Scenario, scenario_id):
        raise HTTPException(409, "Ese identificador ya existe")
    row = Scenario(id=scenario_id, project="custom", created_at=utcnow(), updated_at=utcnow(), **body.model_dump(exclude={"id"}))
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return scenario_dict(row)


@router.get("/scenarios/{scenario_id}")
async def get_scenario(scenario_id: str, session: AsyncSession = Depends(get_db)):
    row = await session.get(Scenario, scenario_id)
    if row is None or row.archived:
        raise HTTPException(404, "Escenario no encontrado")
    return scenario_dict(row)


@router.patch("/scenarios/{scenario_id}")
async def patch_scenario(scenario_id: str, body: ScenarioIn, session: AsyncSession = Depends(get_db)):
    row = await session.get(Scenario, scenario_id)
    if row is None or row.archived:
        raise HTTPException(404, "Escenario no encontrado")
    session.add(ScenarioRevision(scenario_id=row.id, version=row.version, snapshot=scenario_dict(row), created_at=utcnow()))
    for key, value in body.model_dump(exclude={"id"}).items():
        setattr(row, key, value)
    row.version += 1
    row.updated_at = utcnow()
    await session.commit()
    await session.refresh(row)
    return scenario_dict(row)


@router.delete("/scenarios/{scenario_id}")
async def delete_scenario(scenario_id: str, session: AsyncSession = Depends(get_db)):
    row = await session.get(Scenario, scenario_id)
    if row is None or row.archived:
        raise HTTPException(404, "Escenario no encontrado")
    used = await session.scalar(select(func.count()).select_from(TaskSample).where(TaskSample.scenario_id == scenario_id))
    if used:
        row.archived = True
        row.updated_at = utcnow()
        await session.commit()
        return {"archived": True}
    await session.delete(row)
    await session.commit()
    return {"deleted": True}


@router.get("/policies")
async def list_policies(session: AsyncSession = Depends(get_db)):
    rows = (await session.execute(select(Policy).where(Policy.archived.is_(False)).order_by(Policy.name))).scalars().all()
    return {"items": [_policy_dict(row) for row in rows], "total": len(rows)}


@router.post("/policies", status_code=201)
async def create_policy(body: PolicyIn, session: AsyncSession = Depends(get_db)):
    policy_id = body.id or new_slug("policy")
    if not SLUG.match(policy_id):
        raise HTTPException(422, "Identificador inválido")
    if await session.get(Policy, policy_id):
        raise HTTPException(409, "Ese identificador ya existe")
    row = Policy(id=policy_id, name=body.name, body=body.body, created_at=utcnow(), updated_at=utcnow())
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return _policy_dict(row)


@router.patch("/policies/{policy_id}")
async def patch_policy(policy_id: str, body: PolicyIn, session: AsyncSession = Depends(get_db)):
    row = await session.get(Policy, policy_id)
    if row is None or row.archived:
        raise HTTPException(404, "Política no encontrada")
    row.name = body.name
    row.body = body.body
    row.version += 1
    row.updated_at = utcnow()
    await session.commit()
    return _policy_dict(row)


@router.delete("/policies/{policy_id}")
async def delete_policy(policy_id: str, session: AsyncSession = Depends(get_db)):
    row = await session.get(Policy, policy_id)
    if row is None or row.archived:
        raise HTTPException(404, "Política no encontrada")
    row.archived = True
    await session.commit()
    return {"archived": True}


@router.post("/runs", status_code=201)
async def create_run(body: RunIn, session: AsyncSession = Depends(get_db), settings: Settings = Depends(settings_dep)):
    _validate_limits(body, settings)
    agent = await require_agent(session, body.agent_id)
    if agent.mode == "llm" and not settings.llm_configured:
        raise HTTPException(422, "LLM no configurado")
    try:
        snapshot = await load_agent_snapshot(session, agent)
    except TargetRejected as exc:
        raise HTTPException(400, str(exc)) from exc
    scenarios = []
    for scenario_id in body.scenario_ids:
        row = await session.get(Scenario, scenario_id)
        if row is None or row.archived:
            raise HTTPException(404, f"Escenario no encontrado: {scenario_id}")
        scenarios.append({"id": row.id, "name": row.name, "input": row.input, "expected": row.expected, "weight": row.weight, "tags": row.tags, "version": row.version})
    chaos = body.chaos.model_dump() if body.chaos else {"type": "none", "probability": 0, "delay_ms": 0, "first_attempt_only": True, "seed": body.seed}
    if chaos.get("seed") is None:
        chaos["seed"] = body.seed
    if chaos.get("type") not in {None, "none"} and not agent.chaos_supported:
        raise HTTPException(400, "Chaos no está integrado en este agente. Hace falta un proxy o un contrato que propague run_id a sus dependencias.")
    policy_body = None
    if body.policy_id:
        policy = await session.get(Policy, body.policy_id)
        if policy is None or policy.archived:
            raise HTTPException(404, "Política no encontrada")
        policy_body = {"id": policy.id, **policy.body}
    run = Run(
        id=str(uuid.uuid4()),
        name=body.name,
        agent_id=agent.id,
        status="queued",
        mode=body.mode,
        demo=body.demo,
        demo_step=body.demo_step,
        config={
            "name": body.name,
            "mode": body.mode,
            "virtual_users": body.virtual_users,
            "ramp_up_seconds": body.ramp_up_seconds,
            "duration_seconds": body.duration_seconds,
            "max_tasks": body.max_tasks,
            "timeout_seconds": body.timeout_seconds,
            "seed": body.seed,
            "chaos": chaos,
            "budget_usd": body.budget_usd,
            "demo": body.demo,
            "demo_step": body.demo_step,
            "session_id": str(uuid.uuid4()),
            "agent": snapshot,
            "scenarios": scenarios,
            "policy": policy_body,
            "version": settings.version,
        },
        series=[],
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    session.add(run)
    await session.commit()
    try:
        await engine.launch(run.id)
    except ActiveRunError as exc:
        run.status = "failed"
        run.error = f"Se alcanzó el {exc}"
        run.finished_at = utcnow()
        await session.commit()
        raise HTTPException(409, f"Se alcanzó el {exc}")
    await session.refresh(run)
    return run_dict(run)


def day_bound(value: str, end: bool) -> datetime:
    try:
        day = datetime.strptime(value, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise HTTPException(400, "Fecha inválida. Usa AAAA-MM-DD") from exc
    if end:
        return day.replace(hour=23, minute=59, second=59, microsecond=999999)
    return day


@router.get("/runs", tags=["runs"], summary="Listar ejecuciones", description="Paginado con filtros agent_id, status, mode, q y fechas since/until (o from/to).")
async def list_runs(
    session: AsyncSession = Depends(get_db),
    status: str | None = None,
    agent_id: str | None = None,
    mode: str | None = None,
    q: str | None = None,
    since: str | None = None,
    until: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    from_: str | None = Query(None, alias="from", description="Alias de since (fecha ISO)"),
    to: str | None = Query(None, description="Alias de until (fecha ISO)"),
):
    since, until = since or from_, until or to
    filters = []
    if status:
        filters.append(Run.status == status)
    if agent_id:
        filters.append(Run.agent_id == agent_id)
    if mode:
        filters.append(Run.mode == mode)
    if q:
        filters.append(Run.name.ilike(f"%{q}%"))
    if since:
        filters.append(Run.created_at >= day_bound(since, False))
    if until:
        filters.append(Run.created_at <= day_bound(until, True))
    count_query = select(func.count()).select_from(Run)
    list_query = select(Run).order_by(Run.created_at.desc())
    for item in filters:
        count_query = count_query.where(item)
        list_query = list_query.where(item)
    total = await session.scalar(count_query)
    rows = (await session.execute(list_query.limit(limit).offset(offset))).scalars().all()
    return {"items": [run_dict(row) for row in rows], "total": total or 0, "limit": limit, "offset": offset}


@router.get("/runs/{run_id}")
async def get_run(run_id: str, session: AsyncSession = Depends(get_db)):
    row = await session.get(Run, run_id)
    if row is None:
        raise HTTPException(404, "Ejecución no encontrada")
    return run_dict(row)


@router.post("/runs/{run_id}/cancel")
async def cancel_run(run_id: str, session: AsyncSession = Depends(get_db)):
    row = await session.get(Run, run_id)
    if row is None:
        raise HTTPException(404, "Ejecución no encontrada")
    if row.status in {"completed", "cancelled", "failed"}:
        return run_dict(row)
    accepted = engine.request_cancel(run_id)
    if accepted:
        row.status = "cancelling"
        row.updated_at = utcnow()
        await session.commit()
    elif row.status == "queued":
        row.status = "cancelled"
        row.finished_at = utcnow()
        await session.commit()
    await session.refresh(row)
    return run_dict(row)


@router.post("/runs/{run_id}/repeat", status_code=201)
async def repeat_run(run_id: str, session: AsyncSession = Depends(get_db)):
    row = await session.get(Run, run_id)
    if row is None:
        raise HTTPException(404, "Ejecución no encontrada")
    config = row.config or {}
    body = RunIn(
        name=f"{row.name} (repeat)",
        agent_id=row.agent_id,
        scenario_ids=[item["id"] for item in config.get("scenarios") or []],
        mode=row.mode,
        virtual_users=config.get("virtual_users", 1),
        ramp_up_seconds=config.get("ramp_up_seconds", 0),
        duration_seconds=config.get("duration_seconds", 30),
        max_tasks=config.get("max_tasks", 1),
        timeout_seconds=config.get("timeout_seconds", 5),
        seed=config.get("seed", 42),
        chaos=config.get("chaos"),
        policy_id=(config.get("policy") or {}).get("id"),
        demo=False,
        budget_usd=config.get("budget_usd"),
    )
    return await create_run(body, session, get_settings())


@router.get("/runs/{run_id}/metrics")
async def run_metrics(run_id: str, session: AsyncSession = Depends(get_db)):
    row = await session.get(Run, run_id)
    if row is None:
        raise HTTPException(404, "Ejecución no encontrada")
    return {"run_id": row.id, "status": row.status, "metrics": row.metrics, "series": row.series or [], "samples_truncated": row.samples_truncated}


@router.get("/runs/{run_id}/samples")
async def run_samples(run_id: str, session: AsyncSession = Depends(get_db), limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    total = await session.scalar(select(func.count()).select_from(TaskSample).where(TaskSample.run_id == run_id))
    rows = (
        await session.execute(select(TaskSample).where(TaskSample.run_id == run_id).order_by(TaskSample.task_index).limit(limit).offset(offset))
    ).scalars().all()
    return {"items": [sample_dict(row) for row in rows], "total": total or 0, "limit": limit, "offset": offset}


@router.get("/runs/{run_id}/export")
async def export_run(run_id: str, format: str = Query("json", pattern="^(json|csv)$"), session: AsyncSession = Depends(get_db)):
    row = await session.get(Run, run_id)
    if row is None:
        raise HTTPException(404, "Ejecución no encontrada")
    samples = (await session.execute(select(TaskSample).where(TaskSample.run_id == run_id).order_by(TaskSample.task_index))).scalars().all()
    if format == "json":
        return {"run": run_dict(row), "samples": [sample_dict(item) for item in samples]}
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["task_index", "scenario_id", "trace_id", "status", "functional_pass", "transport_ok", "latency_ms", "error_type"])
    for item in samples:
        writer.writerow([
            item.task_index,
            csv_cell(item.scenario_id),
            item.trace_id,
            csv_cell(item.status),
            "" if item.functional_pass is None else str(item.functional_pass).lower(),
            str(item.transport_ok).lower(),
            "" if item.latency_ms is None else round(item.latency_ms, 3),
            csv_cell(item.error_type),
        ])
    return Response(buffer.getvalue(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="run-{run_id}.csv"'})


@router.post("/runs/{run_id}/evaluate")
async def evaluate_run(run_id: str, body: EvaluateIn | None = None, session: AsyncSession = Depends(get_db)):
    row = await session.get(Run, run_id)
    if row is None:
        raise HTTPException(404, "Ejecución no encontrada")
    body = body or EvaluateIn()
    if body.policy:
        policy = body.policy
    elif body.policy_id or (row.config or {}).get("policy"):
        policy_id = body.policy_id or (row.config.get("policy") or {}).get("id")
        stored = await session.get(Policy, policy_id) if policy_id else None
        if stored is None:
            policy = (row.config or {}).get("policy")
        else:
            policy = {"id": stored.id, **stored.body}
    else:
        raise HTTPException(422, "No hay política para evaluar")
    if not policy:
        raise HTTPException(422, "No hay política para evaluar")
    report = evaluate_policy(row.metrics, policy, row.status)
    result = GateResult(
        id=str(uuid.uuid4()),
        run_id=run_id,
        policy_id=policy.get("id"),
        policy_snapshot=policy,
        result=report["result"],
        rules=report["rules"],
        created_at=utcnow(),
    )
    session.add(result)
    await session.commit()
    return {"id": result.id, "run_id": run_id, **report}


@router.get("/runs/{run_id}/gate")
async def get_gate(run_id: str, session: AsyncSession = Depends(get_db)):
    row = (
        await session.execute(select(GateResult).where(GateResult.run_id == run_id).order_by(GateResult.created_at.desc()).limit(1))
    ).scalars().first()
    if row is None:
        run = await session.get(Run, run_id)
        if run is None:
            raise HTTPException(404, "Ejecución no encontrada")
        has_policy = bool((run.config or {}).get("policy"))
        return {
            "id": None,
            "run_id": run_id,
            "policy_id": None,
            "result": "INCONCLUSIVE",
            "reason": "todavía sin evaluación" if has_policy else "sin política",
            "rules": [],
            "policy": None,
            "created_at": None,
            "disclaimer": "Resultado de reglas locales. No es una certificación oficial.",
        }
    return {
        "id": row.id,
        "run_id": row.run_id,
        "policy_id": row.policy_id,
        "result": row.result,
        "rules": row.rules,
        "policy": row.policy_snapshot,
        "created_at": iso(row.created_at),
        "disclaimer": "Resultado de reglas locales. No es una certificación oficial.",
    }


@router.get("/traces")
async def list_traces(
    session: AsyncSession = Depends(get_db),
    run_id: str | None = None,
    q: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    filters = []
    if run_id:
        filters.append(TaskSample.run_id == run_id)
    if q:
        filters.append(or_(TaskSample.trace_id.contains(q), TaskSample.scenario_id.contains(q), TaskSample.error_type.contains(q)))
    query = select(TaskSample)
    count_query = select(func.count()).select_from(TaskSample)
    for item in filters:
        query = query.where(item)
        count_query = count_query.where(item)
    total = await session.scalar(count_query)
    rows = (await session.execute(query.order_by(TaskSample.started_at.desc()).limit(limit).offset(offset))).scalars().all()
    return {"items": [sample_dict(row) for row in rows], "total": total or 0, "limit": limit, "offset": offset}


@router.get("/traces/{trace_id}")
async def get_trace(trace_id: str, session: AsyncSession = Depends(get_db)):
    sample = (await session.execute(select(TaskSample).where(TaskSample.trace_id == trace_id))).scalars().first()
    spans = (await session.execute(select(Span).where(Span.trace_id == trace_id).order_by(Span.start_time))).scalars().all()
    if sample is None and not spans:
        raise HTTPException(404, "Traza no encontrada")
    rendered = [span_dict(row) for row in spans]
    return {"sample": None if sample is None else sample_dict(sample), "spans": rendered, "diagnosis": diagnose(rendered)}


@router.post("/traces/{trace_id}/replay", status_code=201)
async def replay_trace(trace_id: str, session: AsyncSession = Depends(get_db)):
    sample = (await session.execute(select(TaskSample).where(TaskSample.trace_id == trace_id))).scalars().first()
    if sample is None:
        raise HTTPException(404, "Traza no encontrada")
    run = await session.get(Run, sample.run_id)
    if run is None:
        raise HTTPException(404, "Ejecución de origen no encontrada")
    scenario = await session.get(Scenario, sample.scenario_id)
    tags = set((scenario.tags if scenario else []) or [])
    if tags & SIDE_EFFECT_TAGS or "read_only" not in tags:
        raise HTTPException(400, "El replay solo está habilitado para escenarios sandbox de lectura")
    config = run.config or {}
    body = RunIn(
        name=f"Replay {trace_id[:8]}",
        agent_id=run.agent_id,
        scenario_ids=[sample.scenario_id],
        mode="fixed_count",
        virtual_users=1,
        ramp_up_seconds=0,
        duration_seconds=min(float(config.get("duration_seconds") or 30), 30),
        max_tasks=1,
        timeout_seconds=float(config.get("timeout_seconds") or 5),
        seed=int(config.get("seed") or 42),
        chaos=config.get("chaos"),
        policy_id=None,
        demo=bool(run.demo),
        demo_step="replay",
    )
    created = await create_run(body, session, get_settings())
    replay = await session.get(Run, created["id"])
    if replay is not None:
        # Enlace explícito al run y a la traza de origen (queda en config.replay_of).
        replay.config = {**(replay.config or {}), "replay_of": {"run_id": run.id, "trace_id": trace_id, "scenario_id": sample.scenario_id}}
        await session.commit()
        await session.refresh(replay)
        created = run_dict(replay)
    return created


@router.post("/ingest/spans")
async def ingest_spans(
    body: IngestIn,
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    x_ingest_secret: str | None = Header(default=None),
):
    return await _ingest(body, session, settings, x_ingest_secret)


@router.websocket("/ws/runs/{run_id}")
async def run_events(websocket: WebSocket, run_id: str):
    origin = websocket.headers.get("origin")
    if origin and not get_settings().origin_allowed(origin):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    try:
        queue = bus.subscribe(run_id)
    except RuntimeError:
        await websocket.close(code=1013)
        return
    try:
        while True:
            try:
                message = await asyncio.wait_for(queue.get(), timeout=15)
            except asyncio.TimeoutError:
                message = {
                    "type": "heartbeat",
                    "run_id": run_id,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "sequence": 0,
                    "payload": {},
                }
            await websocket.send_json(message)
    except WebSocketDisconnect:
        return
    finally:
        bus.unsubscribe(run_id, queue)


@router.get("/compare")
async def compare(baseline: str, candidate: str, session: AsyncSession = Depends(get_db)):
    left = await session.get(Run, baseline)
    right = await session.get(Run, candidate)
    if left is None or right is None:
        raise HTTPException(404, "Una de las ejecuciones no existe")
    report = compare_runs(run_dict(left), run_dict(right))
    return {"baseline": run_dict(left), "candidate": run_dict(right), **report}


@router.get("/demo/status")
async def demo_status(session: AsyncSession = Depends(get_db)):
    steps = {}
    for step in ("baseline", "chaos", "recovery"):
        row = (
            await session.execute(select(Run).where(Run.demo.is_(True), Run.demo_step == step).order_by(Run.created_at.desc()).limit(1))
        ).scalars().first()
        steps[step] = None if row is None else run_dict(row)
    return {"steps": steps, "active_run_id": engine.active_run_id, "active_run_ids": list(engine.active_runs)}


@router.post("/demo/steps/{step}", status_code=201)
async def demo_step(step: str, session: AsyncSession = Depends(get_db)):
    catalog = {
        "baseline": ("demo-fragile", {"type": "none", "probability": 0, "delay_ms": 0, "seed": 42, "first_attempt_only": True}, "Demo baseline"),
        "chaos": ("demo-fragile", {"type": "http_500", "probability": 0.3, "delay_ms": 0, "seed": 42, "first_attempt_only": True}, "Demo chaos"),
        "recovery": ("demo-resilient", {"type": "http_500", "probability": 0.3, "delay_ms": 0, "seed": 42, "first_attempt_only": True}, "Demo recovery"),
    }
    if step not in catalog:
        raise HTTPException(404, "Paso de demo desconocido")
    agent_id, chaos, name = catalog[step]
    body = RunIn(
        name=name,
        agent_id=agent_id,
        scenario_ids=["order_status", "inventory", "order_missing"],
        mode="fixed_count",
        virtual_users=5,
        ramp_up_seconds=1,
        duration_seconds=60,
        max_tasks=30,
        timeout_seconds=3,
        seed=42,
        chaos=chaos,
        policy_id="demo-policy",
        demo=True,
        demo_step=step,
    )
    return await create_run(body, session, get_settings())


@router.post("/demo/reset")
async def demo_reset(body: ResetIn, session: AsyncSession = Depends(get_db)):
    if not body.confirm:
        raise HTTPException(400, "Confirma el borrado de las ejecuciones del Demo Lab")
    ids = list((await session.execute(select(Run.id).where(Run.demo.is_(True)))).scalars().all())
    if ids:
        await session.execute(delete(GateResult).where(GateResult.run_id.in_(ids)))
        await session.execute(delete(Span).where(Span.run_id.in_(ids)))
        await session.execute(delete(TaskSample).where(TaskSample.run_id.in_(ids)))
        await session.execute(delete(Run).where(Run.id.in_(ids)))
        await session.commit()
    return {"deleted_runs": len(ids)}


@router.get("/demo/export")
async def demo_export(session: AsyncSession = Depends(get_db)):
    rows = (await session.execute(select(Run).where(Run.demo.is_(True)).order_by(Run.created_at))).scalars().all()
    return {"generated_at": datetime.now(timezone.utc).isoformat(), "runs": [run_dict(row) for row in rows], "note": "Resultados medidos de esta sesión, no una grabación."}


def _policy_dict(row: Policy) -> dict:
    return {"id": row.id, "name": row.name, "body": row.body, "version": row.version, "created_at": iso(row.created_at), "updated_at": iso(row.updated_at)}


def _validate_limits(body: RunIn, settings: Settings) -> None:
    hard_vus = min(settings.max_vus, 100)
    if body.virtual_users > hard_vus:
        raise HTTPException(422, f"La concurrencia máxima local es {hard_vus}")
    if body.max_tasks > settings.max_tasks:
        raise HTTPException(422, f"El máximo de tareas local es {settings.max_tasks}")
    if body.duration_seconds > settings.max_duration_seconds:
        raise HTTPException(422, f"La duración máxima local es {settings.max_duration_seconds}s")


def _guard_target(url: str, settings: Settings) -> None:
    try:
        assert_target_allowed(url, settings)
    except TargetRejected as exc:
        raise HTTPException(400, str(exc)) from exc


def _reject_sensitive_headers(headers: dict) -> None:
    blocked = {"authorization", "cookie", "x-api-key", "proxy-authorization"}
    for key in headers or {}:
        if str(key).lower() in blocked:
            raise HTTPException(422, "No guardamos cabeceras secretas. Usa secret_ref con una variable de entorno.")


async def _probe(url: str) -> str:
    try:
        async with httpx.AsyncClient(timeout=1.5, follow_redirects=False) as client:
            response = await client.get(url)
            return "ok" if response.status_code < 500 else "down"
    except httpx.HTTPError:
        return "down"


async def _ingest(body: IngestIn, session: AsyncSession, settings: Settings, secret: str | None) -> dict:
    if not secret or not secrets.compare_digest(secret, settings.ingest_secret):
        raise HTTPException(401, "Secreto de ingesta inválido")
    rows = []
    for item in body.spans[:200]:
        if not isinstance(item, dict) or not (item.get("span_id") or item.get("id")):
            continue
        rows.append(span_from_payload(item, body.run_id, body.trace_id, item.get("scenario_id"), item.get("task_id")))
    await save_spans(session, rows)
    await session.commit()
    return {"stored": len(rows)}

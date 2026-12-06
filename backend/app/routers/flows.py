"""Flujos web (Playwright) como runs de Zentriks: ingesta del resultado, artefactos y listado.

El runner vive en `flows/zentriks_flows` y sube aquí con `X-Ingest-Secret`, igual que /ingest/spans.
Cada paso del flujo queda como un TaskSample y un span `browser_step`; `functional_success` = pasos OK / total.
"""

from __future__ import annotations

import re
import secrets
import shutil
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db import get_db
from app.models.entities import Agent, GateResult, Policy, Run, TaskSample, utcnow
from app.routers.http import run_dict, settings_dep
from app.services.gate import evaluate_policy
from app.services.metrics import compute_metrics
from app.services.safety import redact
from app.services.trace_store import save_spans

router = APIRouter(prefix="/api/v1", tags=["flows"])

ARTIFACTS_ROOT = Path("data/artifacts")
ARTIFACT_NAME = re.compile(r"^[A-Za-z0-9_.-]{1,80}\.(png|zip|json)$")
RUN_ID = re.compile(r"^[A-Za-z0-9-]{1,64}$")
MAX_ARTIFACT_BYTES = 10 * 1024 * 1024
MAX_ARTIFACTS_PER_RUN = 40
RETENTION_DAYS = 7
FLOW_AGENT_ID = "flow-runner"
MEDIA = {"png": "image/png", "zip": "application/zip", "json": "application/json"}


class FlowStepIn(BaseModel):
    index: int = 0
    name: str = Field(default="paso", max_length=160)
    action: str = Field(default="", max_length=32)
    status: str = Field(default="failed", max_length=16)
    duration_ms: float | None = None
    error: str | None = Field(default=None, max_length=500)
    screenshot: str | None = Field(default=None, max_length=90)
    args: dict = Field(default_factory=dict)
    reply: str | None = Field(default=None, max_length=400)


class FlowRunIn(BaseModel):
    flow_id: str = Field(min_length=1, max_length=64)
    name: str = Field(default="", max_length=160)
    target: str = Field(default="", max_length=300)
    status: str = Field(default="failed", max_length=16)
    read_only: bool = True
    external: bool = False
    started_at: str | None = None
    duration_ms: float | None = None
    error: str | None = Field(default=None, max_length=500)
    policy_id: str | None = None
    steps: list[FlowStepIn] = Field(default_factory=list, max_length=200)
    artifacts: list[str] = Field(default_factory=list, max_length=MAX_ARTIFACTS_PER_RUN)


def _check_secret(secret: str | None, settings: Settings) -> None:
    if not secret or not secrets.compare_digest(secret, settings.ingest_secret):
        raise HTTPException(401, "Secreto de ingesta inválido")


def _artifact_path(run_id: str, name: str) -> Path:
    if not RUN_ID.match(run_id) or not ARTIFACT_NAME.match(name) or ".." in name:
        raise HTTPException(400, "Nombre de artefacto inválido (solo png, zip o json)")
    return ARTIFACTS_ROOT / run_id / name


async def _flow_agent(session: AsyncSession, target: str) -> str:
    if await session.get(Agent, FLOW_AGENT_ID) is None:
        session.add(
            Agent(
                id=FLOW_AGENT_ID,
                name="Flujos Playwright",
                description="Runs creados por el runner de flujos web (flows/zentriks_flows).",
                endpoint_url=target[:500] or "flow://playwright",
                adapter_mode="generic",
                instrumentation="contract",
                variant="custom",
                project="flows",
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        await session.flush()
    return FLOW_AGENT_ID


def purge_old_artifacts(days: int = RETENTION_DAYS) -> int:
    """Borra carpetas de artefactos con más de `days` días. Se llama al arrancar."""
    if not ARTIFACTS_ROOT.exists():
        return 0
    limit = time.time() - days * 86400
    removed = 0
    for folder in ARTIFACTS_ROOT.iterdir():
        try:
            if folder.is_dir() and folder.stat().st_mtime < limit:
                shutil.rmtree(folder, ignore_errors=True)
                removed += 1
        except OSError:
            continue
    return removed


@router.post("/ingest/flow-run", status_code=201)
async def ingest_flow_run(
    body: FlowRunIn,
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    x_ingest_secret: str | None = Header(default=None),
):
    _check_secret(x_ingest_secret, settings)
    run_id = str(uuid.uuid4())
    trace_id = str(uuid.uuid4())
    now = utcnow()
    agent_id = await _flow_agent(session, body.target)
    samples, rows, spans = [], [], []
    root_span = uuid.uuid4().hex
    for position, step in enumerate(body.steps):
        passed = step.status == "passed"
        latency = float(step.duration_ms or 0)
        samples.append({"scenario_id": body.flow_id, "status": "completed", "functional_pass": passed, "transport_ok": True, "latency_ms": latency, "error_type": None if passed else "flow_step_failed", "retries": 0})
        response = redact({"step": step.name, "action": step.action, "status": step.status, "error": step.error, "screenshot": step.screenshot, "reply": step.reply})
        rows.append(
            TaskSample(
                id=str(uuid.uuid4()), run_id=run_id, task_index=position, task_id=f"{body.flow_id}#{step.index}", scenario_id=body.flow_id,
                trace_id=trace_id, status="completed", functional_pass=passed, transport_ok=True, http_status=None, latency_ms=latency,
                error_type=None if passed else "flow_step_failed", request=redact({"action": step.action, "args": step.args}), response=response,
                started_at=now, finished_at=now,
            )
        )
        spans.append(
            {
                "id": uuid.uuid4().hex, "run_id": run_id, "trace_id": trace_id, "parent_span_id": root_span, "task_id": f"{body.flow_id}#{step.index}",
                "scenario_id": body.flow_id, "type": "browser_step", "name": f"{step.action}: {step.name}"[:160], "status": "ok" if passed else "error",
                "error_type": None if passed else "flow_step_failed", "attempt": 0, "start_time": body.started_at or now.isoformat(), "end_time": None,
                "duration_ms": latency, "attributes": redact({"index": step.index, "action": step.action, "screenshot": step.screenshot, "error": step.error}),
            }
        )
    spans.insert(
        0,
        {
            "id": root_span, "run_id": run_id, "trace_id": trace_id, "parent_span_id": None, "task_id": None, "scenario_id": body.flow_id,
            "type": "flow", "name": f"flow: {body.name or body.flow_id}"[:160], "status": "ok" if body.status == "passed" else "error",
            "error_type": None if body.status == "passed" else "flow_failed", "attempt": 0, "start_time": body.started_at or now.isoformat(),
            "end_time": None, "duration_ms": body.duration_ms, "attributes": {"target": body.target, "read_only": body.read_only, "external": body.external, "error": body.error},
        },
    )
    metrics = compute_metrics(samples, max((body.duration_ms or 0) / 1000, 0.001), 1)
    run = Run(
        id=run_id,
        name=f"Flujo · {body.name or body.flow_id}"[:160],
        agent_id=agent_id,
        status="completed" if body.steps else "failed",
        mode="flow",
        demo=False,
        config={
            "flow": {"id": body.flow_id, "name": body.name, "target": body.target, "read_only": body.read_only, "external": body.external, "status": body.status, "error": body.error},
            "agent": {"id": agent_id, "name": "Flujos Playwright"},
            "scenarios": [{"id": body.flow_id, "name": body.name}],
            "artifacts": [name for name in body.artifacts if ARTIFACT_NAME.match(name)],
            "chaos": {"type": "none"},
        },
        metrics=metrics,
        series=[],
        error=body.error,
        created_at=now,
        updated_at=now,
        started_at=now,
        finished_at=now,
    )
    session.add(run)
    await session.flush()
    session.add_all(rows)
    await save_spans(session, spans)
    gate = None
    if body.policy_id:
        policy = await session.get(Policy, body.policy_id)
        if policy is not None and not policy.archived:
            report = evaluate_policy(metrics, {"id": policy.id, **policy.body}, run.status)
            session.add(GateResult(id=str(uuid.uuid4()), run_id=run_id, policy_id=policy.id, policy_snapshot={"id": policy.id, **policy.body}, result=report["result"], rules=report["rules"]))
            gate = report["result"]
    await session.commit()
    (ARTIFACTS_ROOT / run_id).mkdir(parents=True, exist_ok=True)
    return {"run_id": run_id, "trace_id": trace_id, "status": run.status, "functional_success": metrics.get("functional_success"), "gate": gate}


@router.post("/ingest/flow-run/{run_id}/artifacts/{name}", status_code=201)
async def ingest_flow_artifact(
    run_id: str,
    name: str,
    request: Request,
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    x_ingest_secret: str | None = Header(default=None),
):
    _check_secret(x_ingest_secret, settings)
    path = _artifact_path(run_id, name)
    run = await session.get(Run, run_id)
    if run is None or run.mode != "flow":
        raise HTTPException(404, "Run de flujo no encontrado")
    folder = path.parent
    if folder.exists() and len(list(folder.iterdir())) >= MAX_ARTIFACTS_PER_RUN:
        raise HTTPException(413, "Demasiados artefactos para este run")
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > MAX_ARTIFACT_BYTES:
            raise HTTPException(413, "Artefacto demasiado grande (máximo 10 MB)")
    folder.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(data))
    return {"stored": name, "bytes": len(data)}


@router.get("/runs/{run_id}/artifacts")
async def list_artifacts(run_id: str, session: AsyncSession = Depends(get_db)):
    if not RUN_ID.match(run_id) or await session.get(Run, run_id) is None:
        raise HTTPException(404, "Ejecución no encontrada")
    folder = ARTIFACTS_ROOT / run_id
    items = []
    if folder.is_dir():
        for path in sorted(folder.iterdir()):
            if path.is_file() and ARTIFACT_NAME.match(path.name):
                items.append({"name": path.name, "bytes": path.stat().st_size, "url": f"/api/v1/runs/{run_id}/artifacts/{path.name}"})
    return {"run_id": run_id, "items": items}


@router.get("/runs/{run_id}/artifacts/{name}")
async def get_artifact(run_id: str, name: str):
    path = _artifact_path(run_id, name)
    if not path.is_file():
        raise HTTPException(404, "Artefacto no encontrado")
    return FileResponse(path, media_type=MEDIA[name.rsplit(".", 1)[1]], filename=name)


@router.get("/flows")
async def list_flow_runs(session: AsyncSession = Depends(get_db), limit: int = 20):
    rows = (await session.execute(select(Run).where(Run.mode == "flow").order_by(Run.created_at.desc()).limit(min(max(limit, 1), 100)))).scalars().all()
    return {
        "items": [{**run_dict(row), "flow": (row.config or {}).get("flow"), "artifacts": (row.config or {}).get("artifacts", [])} for row in rows],
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


class FlowRunRequest(BaseModel):
    flow_id: str = Field(min_length=1, max_length=64)
    base_url: str | None = None
    headed: bool = False
    no_upload: bool = True


@router.post("/flows/run")
async def run_flow(body: FlowRunRequest):
    """Ejecuta un flujo Playwright desde la plataforma. Devuelve la salida del comando."""
    import asyncio
    import os
    import subprocess
    import sys
    from pathlib import Path

    ROOT = Path(__file__).resolve().parents[3]
    flow_path = ROOT / "flows" / "definitions" / f"{body.flow_id}.yaml"
    if not flow_path.is_file():
        raise HTTPException(404, f"Flujo no encontrado: {body.flow_id}")

    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "flows") + os.pathsep + env.get("PYTHONPATH", "")
    env["PYTHONIOENCODING"] = "utf-8"
    env["ZENTRIKS_URL"] = "http://127.0.0.1:8000"
    # Asegura que el subprocess tenga el secreto de ingesta (lo carga pydantic-settings desde .env, no desde os.environ)
    if not env.get("INGEST_SECRET"):
        try:
            from app.config import get_settings
            env["INGEST_SECRET"] = get_settings().ingest_secret
        except Exception:
            pass
    if body.base_url:
        env["EXT_BASE_URL"] = body.base_url

    cmd = [sys.executable, "-m", "zentriks_flows", "run", str(flow_path)]
    if body.base_url:
        cmd.extend(["--base-url", body.base_url])
    if body.headed:
        cmd.append("--headed")
    if body.no_upload:
        cmd.append("--no-upload")

    try:
        proc = await asyncio.to_thread(
            subprocess.run,
            cmd,
            capture_output=True,
            text=True,
            timeout=150,
            env=env,
            cwd=ROOT,
        )
        output = proc.stdout or ""
        if proc.stderr:
            output += "\n" + proc.stderr
        # Extrae el run_id de la salida
        import re
        run_match = re.search(r"run\s+([0-9a-f-]{36})", output, re.IGNORECASE)
        run_id = run_match.group(1) if run_match else None
        # Lista artefactos del directorio de salida
        artifacts = []
        flows_dir = ROOT / "data" / "flows"
        if flows_dir.is_dir():
            # Busca el directorio más reciente del flujo
            for folder in sorted(flows_dir.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
                if folder.name.startswith(body.flow_id) and folder.is_dir():
                    for f in folder.iterdir():
                        if f.is_file():
                            artifacts.append({"name": f.name, "bytes": f.stat().st_size})
                    break
        return {
            "flow_id": body.flow_id,
            "returncode": proc.returncode,
            "output": output[-4000:],
            "status": "passed" if proc.returncode == 0 else "failed",
            "run_id": run_id,
            "artifacts": artifacts,
        }
    except subprocess.TimeoutExpired:
        return {"flow_id": body.flow_id, "returncode": -1, "output": "Timeout: el flujo superó 150 s", "status": "failed", "run_id": None, "artifacts": []}
    except Exception as exc:
        return {"flow_id": body.flow_id, "returncode": -1, "output": f"Error: {exc}", "status": "failed", "run_id": None, "artifacts": []}


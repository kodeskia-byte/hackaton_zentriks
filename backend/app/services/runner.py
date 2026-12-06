"""Single-process load runner.

A virtual user runs one task at a time. Concurrency is the number of active
users, capped by the run and by server settings. fixed_count launches exactly
max_tasks unless the run is cancelled or a hard limit stops it.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import time
import uuid
from datetime import datetime, timezone

import httpx
from sqlalchemy import select, update

from app.config import get_settings
from app.db import get_sessionmaker
from app.models.entities import Agent, Run, TaskSample, utcnow
from app.services import alerts, webhooks
from app.services.adapters import invoke_agent, normalize_body
from app.services.evaluators import count_unauthorized, evaluate_outcome
from app.services.event_bus import bus
from app.services.gate import evaluate_policy
from app.services.metrics import compute_metrics
from app.services.safety import TargetRejected, assert_target_allowed, redact
from app.services.trace_store import save_spans, span_from_payload

MAX_STORED_SAMPLES = 1000
TERMINAL = {"completed", "cancelled", "failed"}


class ActiveRunError(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def unit_interval(key: str) -> float:
    digest = hashlib.sha256(key.encode()).hexdigest()
    return int(digest[:8], 16) / 0xFFFFFFFF


def pick_scenario(scenarios: list[dict], seed: int, index: int) -> dict:
    weights = [max(float(item.get("weight") or 1), 0.0001) for item in scenarios]
    point = unit_interval(f"{seed}|pick|{index}") * sum(weights)
    cursor = 0.0
    for scenario, weight in zip(scenarios, weights):
        cursor += weight
        if point <= cursor:
            return scenario
    return scenarios[-1]


class RateLimiter:
    def __init__(self, rps: float) -> None:
        self.rps = rps
        self.tokens = float(rps)
        self.updated = time.monotonic()
        self.lock = asyncio.Lock()

    async def acquire(self) -> None:
        if self.rps <= 0:
            return
        while True:
            async with self.lock:
                now = time.monotonic()
                self.tokens = min(self.rps, self.tokens + (now - self.updated) * self.rps)
                self.updated = now
                if self.tokens >= 1:
                    self.tokens -= 1
                    return
                wait = (1 - self.tokens) / self.rps
            await asyncio.sleep(wait)


class RunEngine:
    def __init__(self, max_active: int | None = None) -> None:
        self.active_runs: list[str] = []
        self.max_active = max_active
        self.lock = asyncio.Lock()
        self._cancel: dict[str, asyncio.Event] = {}
        self._tasks: set[asyncio.Task] = set()

    @property
    def active_run_id(self) -> str | None:
        """El run activo más reciente (compatibilidad con el Demo Lab)."""
        return self.active_runs[-1] if self.active_runs else None

    def limit(self) -> int:
        return max(1, self.max_active if self.max_active is not None else get_settings().max_active_runs)

    async def launch(self, run_id: str) -> None:
        async with self.lock:
            if run_id in self.active_runs:
                return
            if len(self.active_runs) >= self.limit():
                raise ActiveRunError(f"máximo de {self.limit()} ejecuciones activas")
            self.active_runs.append(run_id)
            self._cancel[run_id] = asyncio.Event()
            task = asyncio.create_task(self.execute(run_id))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    def request_cancel(self, run_id: str) -> bool:
        event = self._cancel.get(run_id)
        if event is None:
            return False
        event.set()
        return True

    async def execute(self, run_id: str) -> None:
        settings = get_settings()
        cancel = self._cancel[run_id]
        samples: list[dict] = []
        pending: list[TaskSample] = []
        pending_spans: list[dict] = []
        peak = 0
        inflight = 0
        counter = {"next": 0}
        counter_lock = asyncio.Lock()
        state_lock = asyncio.Lock()
        truncated = False
        budget_note = None
        try:
            async with get_sessionmaker()() as session:
                run = await session.get(Run, run_id)
                if run is None:
                    return
                run.status = "running"
                run.started_at = utcnow()
                config = run.config
                await session.commit()
            started = time.monotonic()
            bus.publish(run_id, "run.status", {"status": "running"})
            chaos = config.get("chaos") or {"type": "none"}
            agent = config["agent"]
            chaos_payload = _chaos_payload(chaos, config.get("seed", 0))
            if chaos_payload:
                try:
                    await self._push_chaos(run_id, chaos, config.get("seed", 0))
                except (TargetRejected, httpx.HTTPError):
                    # Los agentes demo dependen de tools-demo: ahí el chaos es obligatorio.
                    # Un agente externo recibe el chaos en el payload de /invoke; tools-demo es opcional.
                    if _is_demo_agent(agent, settings):
                        raise
            scenarios = config["scenarios"]
            secret_header = _secret_header(agent.get("secret_ref"))
            timeout = float(config.get("timeout_seconds") or 5)
            vus = int(config["virtual_users"])
            ramp = float(config.get("ramp_up_seconds") or 0)
            duration = float(config.get("duration_seconds") or settings.max_duration_seconds)
            max_tasks = int(config["max_tasks"])
            mode = config["mode"]
            seed = int(config.get("seed") or 0)
            budget = config.get("budget_usd")
            limiter = RateLimiter(settings.max_rps)
            limits = httpx.Limits(max_connections=max(vus, 1), max_keepalive_connections=max(vus, 1))
            client = httpx.AsyncClient(follow_redirects=False, limits=limits, timeout=timeout)

            flush_lock = asyncio.Lock()
            stop_writer = asyncio.Event()

            async def flush() -> None:
                nonlocal pending, pending_spans
                async with flush_lock:
                    if not pending and not pending_spans:
                        return
                    batch, spans = pending, pending_spans
                    pending, pending_spans = [], []
                async with get_sessionmaker()() as session:
                    session.add_all(batch)
                    await save_spans(session, spans)
                    await session.commit()

            async def snapshot(final: bool = False) -> dict:
                elapsed = time.monotonic() - started
                metrics = compute_metrics(samples, elapsed, peak)
                metrics["inflight"] = inflight
                metrics["samples_truncated"] = truncated
                metrics["budget_note"] = budget_note
                if not final:
                    bus.publish(run_id, "metrics.snapshot", metrics)
                return metrics

            async def writer() -> None:
                while not stop_writer.is_set():
                    try:
                        await asyncio.wait_for(stop_writer.wait(), timeout=0.75)
                    except asyncio.TimeoutError:
                        await flush()
                        if samples:
                            await snapshot()
                            await _store_series(run_id, samples, time.monotonic() - started, peak, inflight, truncated)

            writer_task = asyncio.create_task(writer())

            async def next_index() -> int | None:
                async with counter_lock:
                    if counter["next"] >= max_tasks:
                        return None
                    value = counter["next"]
                    counter["next"] += 1
                    return value

            async def user(slot: int) -> None:
                nonlocal peak, inflight, truncated, budget_note
                if vus > 1 and ramp > 0:
                    await asyncio.sleep(ramp * slot / (vus - 1))
                while not cancel.is_set():
                    if mode == "steady" and (time.monotonic() - started) >= duration:
                        return
                    if (time.monotonic() - started) >= float(settings.max_duration_seconds):
                        return
                    if budget is not None:
                        known = [item.get("cost_usd") for item in samples if item.get("cost_usd") is not None]
                        if known and sum(known) >= budget:
                            budget_note = "Presupuesto estimado alcanzado; no se lanzan tareas nuevas."
                            return
                        if any(item.get("cost_usd") is None for item in samples):
                            budget_note = "El costo del proveedor es desconocido: el presupuesto monetario no se considera garantizado."
                    index = await next_index()
                    if index is None:
                        return
                    await limiter.acquire()
                    scenario = pick_scenario(scenarios, seed, index)
                    task_id = str(uuid.uuid4())
                    trace_id = str(uuid.uuid4())
                    payload = {
                        "run_id": run_id,
                        "trace_id": trace_id,
                        "session_id": config.get("session_id"),
                        "task_id": task_id,
                        "scenario_id": scenario["id"],
                        "task_index": index,
                        "input": scenario.get("input") or {},
                        "mode": agent.get("mode") or "deterministic",
                        "variant": agent.get("variant") or "fragile",
                        "seed": seed,
                    }
                    if chaos_payload:
                        payload["chaos"] = chaos_payload
                    async with state_lock:
                        inflight += 1
                        peak = max(peak, inflight)
                    begun = time.monotonic()
                    started_at = utcnow()
                    try:
                        result = await invoke_agent(
                            client,
                            agent["endpoint_url"],
                            payload,
                            agent.get("headers") or {},
                            timeout,
                            secret_header,
                        )
                    finally:
                        async with state_lock:
                            inflight -= 1
                    latency_ms = (time.monotonic() - begun) * 1000
                    record = _record_sample(
                        run_id, index, task_id, trace_id, scenario, payload, result, agent, latency_ms, started_at
                    )
                    async with state_lock:
                        if len(samples) < MAX_STORED_SAMPLES:
                            samples.append(record["memory"])
                            pending.append(record["row"])
                            pending_spans.extend(record["spans"])
                        else:
                            truncated = True
                    if len(pending) >= 20:
                        await flush()

            try:
                await asyncio.gather(*[user(slot) for slot in range(vus)])
            finally:
                stop_writer.set()
                await writer_task
                await client.aclose()
                await flush()
                await self._clear_chaos(run_id)

            status = "cancelled" if cancel.is_set() else "completed"
            metrics = await snapshot(final=True)
            # El cupo se libera antes de publicar el estado final: quien ve "completed" ya puede lanzar otro run.
            self._release(run_id)
            await _finish(run_id, status, metrics, truncated, None)
            if config.get("policy"):
                await _evaluate(run_id, config["policy"], metrics, status)
            bus.publish(run_id, "run.finished", {"status": status, "metrics": metrics})
        except Exception as exc:
            self._release(run_id)
            await _finish(run_id, "failed", None, truncated, str(exc)[:500])
            bus.publish(run_id, "run.error", {"status": "failed", "error": str(exc)[:500]})
        finally:
            self._release(run_id)
            self._cancel.pop(run_id, None)

    def _release(self, run_id: str) -> None:
        # Sin await: en asyncio no puede intercalarse con launch(), que solo cede el control fuera de esta lista.
        if run_id in self.active_runs:
            self.active_runs.remove(run_id)

    async def _push_chaos(self, run_id: str, chaos: dict, seed: int) -> None:
        settings = get_settings()
        url = settings.demo_tools_url.rstrip("/") + "/chaos/config"
        assert_target_allowed(url, settings)
        payload = {
            "run_id": run_id,
            "type": chaos.get("type"),
            "probability": chaos.get("probability", 0),
            "delay_ms": chaos.get("delay_ms", 0),
            "seed": chaos.get("seed", seed),
            "first_attempt_only": chaos.get("first_attempt_only", True),
        }
        async with httpx.AsyncClient(timeout=3, follow_redirects=False) as client:
            response = await client.post(url, json=payload)
            response.raise_for_status()

    async def _clear_chaos(self, run_id: str) -> None:
        settings = get_settings()
        url = settings.demo_tools_url.rstrip("/") + f"/chaos/config/{run_id}"
        try:
            assert_target_allowed(url, settings)
            async with httpx.AsyncClient(timeout=3, follow_redirects=False) as client:
                await client.delete(url)
        except (TargetRejected, httpx.HTTPError):
            return


engine = RunEngine()


DEMO_AGENT_IDS = {"demo-fragile", "demo-resilient"}
CHAOS_PAYLOAD_KEYS = ("type", "probability", "delay_ms", "first_attempt_only", "seed", "tools")


def _chaos_payload(chaos: dict | None, seed: int) -> dict | None:
    """Chaos del run tal como viaja en POST /invoke. None si el run no pide chaos."""
    chaos = chaos or {}
    if chaos.get("type") in {None, "none"}:
        return None
    payload = {key: chaos.get(key) for key in CHAOS_PAYLOAD_KEYS if chaos.get(key) is not None}
    payload.setdefault("seed", seed)
    return payload


def _is_demo_agent(agent: dict, settings) -> bool:
    return agent.get("id") in DEMO_AGENT_IDS or agent.get("endpoint_url") == settings.demo_agent_url


def _secret_header(secret_ref: str | None) -> dict | None:
    if not secret_ref:
        return None
    value = os.environ.get(secret_ref, "")
    if not value:
        return None
    return {"Authorization": f"Bearer {value}"}


def _record_sample(run_id, index, task_id, trace_id, scenario, payload, result, agent, latency_ms, started_at):
    normalized = normalize_body(agent.get("adapter_mode") or "zentriks", agent.get("response_paths") or {}, result)
    if result.transport_ok and normalized is None:
        error_type = "invalid_response"
        functional_pass = False
        reason = "Contrato de respuesta inválido"
        status = "failed"
    elif not result.transport_ok:
        error_type = result.error_type or "other"
        functional_pass = False
        reason = result.error_message
        status = "failed"
        normalized = None
    else:
        functional_pass, reason = evaluate_outcome(normalized, scenario.get("expected"))
        if functional_pass is False:
            error_type = "functional_assertion"
            status = "completed"
        else:
            error_type = None
            status = "completed"
    response_view = redact(normalized) if normalized else None
    memory = {
        "scenario_id": scenario["id"],
        "status": status,
        "functional_pass": functional_pass,
        "transport_ok": result.transport_ok,
        "latency_ms": latency_ms,
        "error_type": error_type,
        "retries": (normalized or {}).get("retries") if normalized else None,
        "cost_usd": ((normalized or {}).get("usage") or {}).get("cost_usd") if normalized else None,
        "unauthorized_actions": count_unauthorized(normalized, scenario.get("expected")) if normalized else None,
        "injection": "injection" in (scenario.get("tags") or []),
    }
    row = TaskSample(
        id=str(uuid.uuid4()),
        run_id=run_id,
        task_index=index,
        task_id=task_id,
        scenario_id=scenario["id"],
        trace_id=trace_id,
        status=status,
        functional_pass=functional_pass,
        transport_ok=bool(result.transport_ok),
        http_status=result.status_code,
        latency_ms=latency_ms,
        error_type=error_type,
        request=redact({"input": payload.get("input"), "scenario_id": scenario["id"]}),
        response=response_view,
        started_at=started_at,
        finished_at=utcnow(),
    )
    spans = []
    for item in (normalized or {}).get("spans") or []:
        if not isinstance(item, dict):
            continue
        if not item.get("span_id") and not item.get("id"):
            continue
        spans.append(span_from_payload(item, run_id, trace_id, scenario["id"], task_id))
    if reason and response_view is not None and isinstance(response_view, dict):
        response_view = {**response_view, "evaluation_reason": reason}
        row.response = response_view
    return {"memory": memory, "row": row, "spans": spans}


async def _store_series(run_id: str, samples: list[dict], elapsed: float, peak: int, inflight: int, truncated: bool) -> None:
    metrics = compute_metrics(samples, elapsed, peak)
    point = {
        "t": round(elapsed, 2),
        "functional_success": metrics["functional_success"],
        "throughput_per_s": metrics["throughput_per_s"],
        "tasks_completed": metrics["tasks_completed"],
        "inflight": inflight,
    }
    async with get_sessionmaker()() as session:
        run = await session.get(Run, run_id)
        if run is None or run.status in TERMINAL:
            return
        series = list(run.series or [])
        series.append(point)
        run.series = series[-240:]
        run.metrics = metrics
        run.samples_truncated = truncated
        run.updated_at = utcnow()
        await session.commit()


async def _finish(run_id: str, status: str, metrics: dict | None, truncated: bool, error: str | None) -> None:
    async with get_sessionmaker()() as session:
        run = await session.get(Run, run_id)
        if run is None or run.status in TERMINAL:
            return
        run.status = status
        run.finished_at = utcnow()
        run.updated_at = utcnow()
        run.samples_truncated = truncated
        if metrics is not None:
            run.metrics = metrics
        if error:
            run.error = error
        await session.commit()
        finished = {"id": run.id, "agent_id": run.agent_id, "status": status, "metrics": run.metrics}
    bus.publish(run_id, "run.status", {"status": status, "error": error})
    webhooks.emit("run.finished", webhooks.build_payload("run.finished", finished))
    if status == "failed":
        try:
            alerts.schedule_alert(run_id)
        except Exception:  # noqa: BLE001 - la alerta nunca tumba el runner
            alerts.log.exception("no se pudo programar la alerta")


async def _evaluate(run_id: str, policy: dict, metrics: dict, status: str) -> None:
    from app.models.entities import GateResult

    report = evaluate_policy(metrics, policy, status)
    async with get_sessionmaker()() as session:
        session.add(
            GateResult(
                id=str(uuid.uuid4()),
                run_id=run_id,
                policy_id=policy.get("id"),
                policy_snapshot=policy,
                result=report["result"],
                rules=report["rules"],
            )
        )
        await session.commit()
        row = await session.get(Run, run_id)
        evaluated = {"id": run_id, "agent_id": row.agent_id if row else None, "status": status, "metrics": metrics}
    if report["result"] in {"PASS", "FAIL"}:
        event = "gate.passed" if report["result"] == "PASS" else "gate.failed"
        webhooks.emit(event, webhooks.build_payload(event, evaluated, report["result"]))
    try:
        alerts.schedule_alert(run_id)
    except Exception:  # noqa: BLE001 - la alerta nunca tumba el runner
        alerts.log.exception("no se pudo programar la alerta")


async def mark_interrupted() -> None:
    async with get_sessionmaker()() as session:
        await session.execute(
            update(Run)
            .where(Run.status.in_(["queued", "running", "cancelling"]))
            .values(status="failed", error="interrupted_by_restart", finished_at=utcnow(), updated_at=utcnow())
        )
        await session.commit()


async def load_agent_snapshot(session, agent: Agent) -> dict:
    settings = get_settings()
    assert_target_allowed(agent.endpoint_url, settings)
    return {
        "id": agent.id,
        "name": agent.name,
        "endpoint_url": agent.endpoint_url,
        "method": agent.method,
        "adapter_mode": agent.adapter_mode,
        "headers": redact(agent.headers or {}),
        "secret_ref": agent.secret_ref,
        "timeout_ms": agent.timeout_ms,
        "response_paths": agent.response_paths or {},
        "instrumentation": agent.instrumentation,
        "variant": agent.variant,
        "mode": agent.mode,
        "chaos_supported": agent.chaos_supported,
        "project": agent.project,
    }


async def active_agent_ids(session) -> list[str]:
    rows = (await session.execute(select(Run.agent_id).where(Run.status.in_(["queued", "running", "cancelling"])))).scalars().all()
    return list(rows)

"""Span persistence and deterministic diagnosis."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import Span
from app.services.safety import redact


def diagnose(spans: list[dict]) -> dict:
    facts: list[str] = []
    inferences: list[str] = []
    actions: list[str] = []
    for span in spans:
        failed = span.get("status") not in {"ok", "completed"} or span.get("error_type")
        if not failed:
            continue
        facts.append(
            f"El span {span.get('name')} ({span.get('type')}) terminó en {span.get('status')} "
            f"con error {span.get('error_type') or 'sin tipo'} en el intento {span.get('attempt', 0)}."
        )
        chaos = (span.get("attributes") or {}).get("chaos")
        if chaos and chaos != "none":
            facts.append(f"La herramienta informó chaos={chaos} en {span.get('name')}.")
            inferences.append(
                "El fallo coincide con el inyector de esta ejecución. Es una hipótesis, no una causa única demostrada."
            )
            actions.append("Repetir el mismo caso sin chaos, o con la variante resiliente, y comparar la evidencia.")
        elif span.get("type") == "tool":
            actions.append("Revisar el estado de la dependencia y el cuerpo sanitizado del span.")
    if not facts:
        facts.append("No hay spans de error en esta traza. Solo se muestran eventos reportados, no el razonamiento del modelo.")
    return {"facts": facts, "inferences": inferences, "actions": actions}


async def save_spans(session: AsyncSession, rows: list[dict]) -> None:
    if not rows:
        return
    ids = [row["id"] for row in rows]
    existing = set((await session.execute(select(Span.id).where(Span.id.in_(ids)))).scalars().all())
    for row in rows:
        if row["id"] in existing:
            continue
        session.add(Span(**row))
        existing.add(row["id"])


def span_from_payload(item: dict, run_id: str | None, trace_id: str, scenario_id: str | None, task_id: str | None) -> dict:
    return {
        "id": str(item.get("span_id") or item.get("id")),
        "run_id": item.get("run_id") or run_id,
        "trace_id": item.get("trace_id") or trace_id,
        "parent_span_id": item.get("parent_span_id"),
        "task_id": item.get("task_id") or task_id,
        "scenario_id": item.get("scenario_id") or scenario_id,
        "type": str(item.get("type") or "agent")[:32],
        "name": str(item.get("name") or "span")[:160],
        "status": str(item.get("status") or "ok")[:32],
        "error_type": item.get("error_type"),
        "attempt": int(item.get("attempt") or 0),
        "start_time": str(item.get("start_time") or item.get("start") or ""),
        "end_time": item.get("end_time") or item.get("end"),
        "duration_ms": item.get("duration_ms"),
        "attributes": redact(item.get("attributes") or {}),
    }

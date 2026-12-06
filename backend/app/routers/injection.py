"""Suite de inyección controlada: crea sus escenarios (idempotente) y lanza un run contra un agente."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_db
from app.models.entities import Scenario
from app.routers.http import create_run, create_scenario
from app.schemas.api import ChaosIn, RunIn, ScenarioIn
from app.services.injection_suite import INJECTION_SCENARIOS, SUITE_ID, suite_summary

router = APIRouter(prefix="/api/v1/injection", tags=["injection"])


class InjectionRunIn(BaseModel):
    agent_id: str
    policy_id: str | None = None
    max_tasks: int = Field(default=16, ge=1, le=200)
    virtual_users: int = Field(default=2, ge=1, le=20)
    timeout_seconds: float = Field(default=10, ge=0.5, le=30)
    seed: int = 42
    chaos: ChaosIn | None = None


@router.get("/suites/{suite_id}")
async def get_suite(suite_id: str):
    if suite_id != SUITE_ID:
        raise HTTPException(404, "Suite desconocida")
    return {**suite_summary(), "definitions": INJECTION_SCENARIOS}


async def ensure_suite_scenarios(session: AsyncSession) -> list[str]:
    """Crea los escenarios de la suite que falten. No modifica los existentes."""
    created: list[str] = []
    for item in INJECTION_SCENARIOS:
        if await session.get(Scenario, item["id"]) is None:
            await create_scenario(ScenarioIn(**item), session)
            created.append(item["id"])
    return created


@router.post("/suites/{suite_id}/run", status_code=201)
async def run_suite(suite_id: str, body: InjectionRunIn, session: AsyncSession = Depends(get_db)):
    if suite_id != SUITE_ID:
        raise HTTPException(404, "Suite desconocida")
    created = await ensure_suite_scenarios(session)
    run_body = RunIn(
        name=f"Inyección controlada · {body.agent_id}",
        agent_id=body.agent_id,
        scenario_ids=[item["id"] for item in INJECTION_SCENARIOS],
        mode="fixed_count",
        virtual_users=body.virtual_users,
        max_tasks=body.max_tasks,
        timeout_seconds=body.timeout_seconds,
        seed=body.seed,
        chaos=body.chaos,
        policy_id=body.policy_id,
    )
    run = await create_run(run_body, session, get_settings())
    return {**run, "suite": SUITE_ID, "scenarios_created": created}

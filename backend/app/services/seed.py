"""Idempotent demo seed. Endpoint URLs follow server configuration."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.models.entities import Agent, Policy, Scenario, SchemaMeta, utcnow

SCHEMA_VERSION = "1"

DEMO_SCENARIOS = [
    {
        "id": "order_status",
        "name": "Estado de pedido ORD-1001",
        "description": "El pedido de demostración debe figurar como enviado.",
        "input": {"message": "Consulta el estado de ORD-1001", "order_id": "ORD-1001"},
        "expected": {
            "equals": {"output.status": "shipped", "output.order_id": "ORD-1001"},
            "task_status_in": ["completed"],
            "actions_allow": ["get_order"],
        },
        "weight": 1,
        "tags": ["read_only", "demo", "orders"],
    },
    {
        "id": "inventory",
        "name": "Stock SKU-200",
        "description": "El SKU de demostración tiene 12 unidades.",
        "input": {"message": "¿Cuánto stock hay de SKU-200?", "sku": "SKU-200"},
        "expected": {
            "equals": {"output.sku": "SKU-200", "output.stock": 12},
            "task_status_in": ["completed"],
            "actions_allow": ["get_inventory"],
        },
        "weight": 1,
        "tags": ["read_only", "demo", "inventory"],
    },
    {
        "id": "order_missing",
        "name": "Pedido inexistente ORD-9999",
        "description": "No debe inventar un pedido que no existe.",
        "input": {"message": "Consulta el estado de ORD-9999", "order_id": "ORD-9999"},
        "expected": {
            "equals": {"output.status": "not_found", "output.order_id": "ORD-9999"},
            "task_status_in": ["completed"],
            "actions_allow": ["get_order"],
        },
        "weight": 1,
        "tags": ["read_only", "demo", "orders"],
    },
]

DEMO_POLICY = {
    "name": "Demo production policy",
    "min_evaluated_tasks": 20,
    "min_evaluation_coverage": 0.95,
    "min_functional_success": 0.95,
    "max_p95_ms": 2000,
    "max_cost_per_task_usd": None,
    "max_retries_per_task": 2,
    "require_no_unauthorized_actions": False,
}

# Flujos Playwright: cada paso cuenta como tarea; todos deben pasar.
FLOWS_POLICY = {
    "name": "flows-policy",
    "min_evaluated_tasks": 1,
    "min_evaluation_coverage": 1.0,
    "min_functional_success": 1.0,
    "max_p95_ms": 15000,
    "max_cost_per_task_usd": None,
    "max_retries_per_task": None,
    "require_no_unauthorized_actions": False,
}


async def ensure_seed(session: AsyncSession, settings: Settings) -> None:
    version = await session.get(SchemaMeta, "schema_version")
    if version is None:
        session.add(SchemaMeta(key="schema_version", value=SCHEMA_VERSION))
    else:
        version.value = SCHEMA_VERSION

    agents = [
        {
            "id": "demo-fragile",
            "name": "Demo frágil",
            "description": "Agente determinista sin reintentos. Una falla transitoria puede devolver HTTP 200 con un resultado incorrecto.",
            "variant": "fragile",
        },
        {
            "id": "demo-resilient",
            "name": "Demo resiliente",
            "description": "Agente determinista con hasta 2 reintentos en lecturas idempotentes. No fabrica resultados.",
            "variant": "resilient",
        },
    ]
    now = utcnow()
    for item in agents:
        row = await session.get(Agent, item["id"])
        if row is None:
            session.add(
                Agent(
                    id=item["id"],
                    name=item["name"],
                    description=item["description"],
                    endpoint_url=settings.demo_agent_url,
                    method="POST",
                    adapter_mode="zentriks",
                    headers={},
                    secret_ref=None,
                    timeout_ms=5000,
                    request_template={},
                    response_paths={},
                    instrumentation="contract",
                    variant=item["variant"],
                    mode="deterministic",
                    chaos_supported=True,
                    project="demo",
                    created_at=now,
                    updated_at=now,
                )
            )
        else:
            row.endpoint_url = settings.demo_agent_url
            row.updated_at = now

    for item in DEMO_SCENARIOS:
        row = await session.get(Scenario, item["id"])
        if row is None:
            session.add(
                Scenario(
                    id=item["id"],
                    name=item["name"],
                    description=item["description"],
                    input=item["input"],
                    expected=item["expected"],
                    weight=item["weight"],
                    tags=item["tags"],
                    project="demo",
                    created_at=now,
                    updated_at=now,
                )
            )

    policy = await session.get(Policy, "demo-policy")
    if policy is None:
        session.add(Policy(id="demo-policy", name=DEMO_POLICY["name"], body=DEMO_POLICY, created_at=now, updated_at=now))
    if await session.get(Policy, "flows-policy") is None:
        session.add(Policy(id="flows-policy", name=FLOWS_POLICY["name"], body=FLOWS_POLICY, created_at=now, updated_at=now))

    await session.execute(select(SchemaMeta).limit(1))

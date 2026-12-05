"""Request bodies. Responses are plain dicts so the UI can evolve with the runner."""

from typing import Literal

from pydantic import BaseModel, Field


class AgentIn(BaseModel):
    id: str | None = None
    name: str = Field(min_length=1, max_length=160)
    description: str = ""
    endpoint_url: str
    method: Literal["POST"] = "POST"
    adapter_mode: Literal["zentriks", "generic"] = "zentriks"
    headers: dict = Field(default_factory=dict)
    secret_ref: str | None = None
    timeout_ms: int = Field(default=5000, ge=200, le=30000)
    request_template: dict = Field(default_factory=dict)
    response_paths: dict = Field(default_factory=dict)
    instrumentation: Literal["none", "contract", "sdk"] = "contract"
    variant: Literal["fragile", "resilient", "custom"] = "custom"
    mode: Literal["deterministic", "llm"] = "deterministic"
    chaos_supported: bool = False


class ScenarioIn(BaseModel):
    id: str | None = None
    name: str = Field(min_length=1, max_length=160)
    description: str = ""
    input: dict = Field(default_factory=dict)
    expected: dict = Field(default_factory=dict)
    weight: float = Field(default=1, gt=0, le=100)
    tags: list[str] = Field(default_factory=list)


class PolicyIn(BaseModel):
    id: str | None = None
    name: str = Field(min_length=1, max_length=160)
    body: dict


class ChaosIn(BaseModel):
    type: Literal["none", "http_500", "http_429", "latency", "timeout", "invalid_json"] = "none"
    probability: float = Field(default=0, ge=0, le=1)
    delay_ms: int = Field(default=0, ge=0, le=2000)
    seed: int | None = None
    first_attempt_only: bool = True


class RunIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    agent_id: str
    scenario_ids: list[str] = Field(min_length=1, max_length=20)
    mode: Literal["fixed_count", "steady"] = "fixed_count"
    virtual_users: int = Field(default=1, ge=1, le=100)
    ramp_up_seconds: float = Field(default=0, ge=0, le=60)
    duration_seconds: float = Field(default=30, ge=1, le=180)
    max_tasks: int = Field(default=10, ge=1, le=1000)
    timeout_seconds: float = Field(default=5, ge=0.2, le=30)
    seed: int = 42
    chaos: ChaosIn | None = None
    policy_id: str | None = None
    demo: bool = False
    demo_step: str | None = None
    budget_usd: float | None = Field(default=None, ge=0)


class EvaluateIn(BaseModel):
    policy_id: str | None = None
    policy: dict | None = None


class ResetIn(BaseModel):
    confirm: bool = False


class IngestIn(BaseModel):
    trace_id: str
    run_id: str | None = None
    spans: list[dict] = Field(default_factory=list)

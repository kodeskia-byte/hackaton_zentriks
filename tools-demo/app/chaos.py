"""Reproducible fault injection. The decision depends on a stable hash, not on a global RNG."""

import hashlib

from pydantic import BaseModel, Field


class ChaosConfig(BaseModel):
    run_id: str
    type: str = "none"
    probability: float = Field(default=0, ge=0, le=1)
    delay_ms: int = Field(default=0, ge=0, le=5000)
    seed: int = 0
    first_attempt_only: bool = True


CONFIGS: dict[str, ChaosConfig] = {}


def unit_interval(key: str) -> float:
    digest = hashlib.sha256(key.encode()).hexdigest()
    return int(digest[:8], 16) / 0xFFFFFFFF


def chaos_triggers(config: ChaosConfig, scenario_id: str, task_index: int, tool: str, attempt: int) -> bool:
    if config.type in {None, "", "none"}:
        return False
    if config.first_attempt_only and attempt > 0:
        return False
    if config.probability <= 0:
        return False
    if config.probability >= 1:
        return True
    key = f"{config.seed}|{scenario_id}|{task_index}|{tool}|{attempt}"
    return unit_interval(key) < config.probability

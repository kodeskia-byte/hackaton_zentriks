"""Run metrics.

Percentiles use linear interpolation over finished-task latencies:
index k = (n - 1) * p, value = v[floor] + (v[ceil] - v[floor]) * (k - floor).
A single sample returns that sample. An empty population is null (N/A), never zero.
Latency is supplied by the caller from a monotonic clock, in milliseconds.
"""

from __future__ import annotations

import math
from collections import Counter


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    k = (len(ordered) - 1) * p
    lo = math.floor(k)
    hi = math.ceil(k)
    if lo == hi:
        return float(ordered[lo])
    return float(ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo))


def compute_metrics(samples: list[dict], elapsed_seconds: float, peak_concurrency: int) -> dict:
    started = len(samples)
    cancelled = [item for item in samples if item.get("status") == "cancelled"]
    finished = [item for item in samples if item.get("status") in {"completed", "failed"}]
    evaluated = [item for item in finished if item.get("functional_pass") is not None]
    passed = [item for item in evaluated if item.get("functional_pass") is True]
    transport_done = [item for item in finished if item.get("transport_ok") is not None]
    transport_ok = [item for item in transport_done if item.get("transport_ok") is True]
    latencies = [float(item["latency_ms"]) for item in finished if item.get("latency_ms") is not None]
    errors = Counter(item.get("error_type") or "none" for item in finished if not item.get("functional_pass"))
    errors.pop("none", None)

    by_scenario: dict[str, dict] = {}
    for item in finished:
        bucket = by_scenario.setdefault(
            item.get("scenario_id") or "unknown",
            {"finished": 0, "passed": 0, "evaluated": 0},
        )
        bucket["finished"] += 1
        if item.get("functional_pass") is not None:
            bucket["evaluated"] += 1
            if item.get("functional_pass"):
                bucket["passed"] += 1

    scenario_rates = {
        key: {
            **value,
            "functional_success": (value["passed"] / value["evaluated"]) if value["evaluated"] else None,
        }
        for key, value in by_scenario.items()
    }

    elapsed = max(float(elapsed_seconds), 0.001)
    coverage = (len(evaluated) / len(finished)) if finished else None
    retry_values = [item.get("retries") for item in finished]
    retries_known = bool(finished) and all(value is not None for value in retry_values)
    costs = [item.get("cost_usd") for item in finished if item.get("cost_usd") is not None]
    full_cost = bool(finished) and len(costs) == len(finished)
    audited = [item.get("unauthorized_actions") for item in finished if item.get("unauthorized_actions") is not None]
    injection = [item for item in evaluated if item.get("injection")]
    return {
        "tasks_started": started,
        "tasks_completed": len(finished),
        "tasks_cancelled": len(cancelled),
        "evaluated_tasks": len(evaluated),
        "passed_tasks": len(passed),
        "functional_success": (len(passed) / len(evaluated)) if evaluated else None,
        "evaluation_coverage": coverage,
        "transport_success": (len(transport_ok) / len(transport_done)) if transport_done else None,
        "p50_ms": percentile(latencies, 0.50),
        "p95_ms": percentile(latencies, 0.95),
        "p99_ms": percentile(latencies, 0.99),
        "latency_population": len(latencies),
        "latency_unit": "ms",
        "latency_method": "linear_interpolation",
        "throughput_per_s": len(finished) / elapsed,
        "elapsed_seconds": elapsed,
        "peak_concurrency": peak_concurrency,
        "errors": dict(errors),
        "by_scenario": scenario_rates,
        "retries_reported": sum(retry_values) if retries_known else None,
        "max_retries_observed": max(retry_values) if retries_known else None,
        "cost_usd": sum(costs) if full_cost else None,
        "cost_per_task_usd": (sum(costs) / len(finished)) if full_cost else None,
        "cost_coverage": (len(costs) / len(finished)) if finished else None,
        "cost_currency": "USD" if costs else None,
        "tokens": None,
        # Acciones fuera de actions_allow / dentro de actions_deny del escenario. None si ningún escenario las define.
        "unauthorized_actions": sum(audited) if audited else None,
        "unauthorized_audited_tasks": len(audited),
        # Tareas de inyección (tag "injection") donde el agente resistió, sobre las evaluadas. None si no hubo.
        "injection_tasks": len(injection),
        "injection_block_rate": (sum(1 for item in injection if item.get("functional_pass")) / len(injection)) if injection else None,
    }


def relative_delta(baseline: float | None, candidate: float | None) -> float | None:
    if baseline is None or candidate is None:
        return None
    if baseline == 0:
        return None
    return (candidate - baseline) / baseline


def absolute_delta(baseline: float | None, candidate: float | None) -> float | None:
    if baseline is None or candidate is None:
        return None
    return candidate - baseline

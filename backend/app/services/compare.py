"""Compare two finished runs without inventing missing data."""

from app.services.metrics import absolute_delta, relative_delta

NUMERIC_KEYS = [
    "functional_success",
    "transport_success",
    "p50_ms",
    "p95_ms",
    "p99_ms",
    "throughput_per_s",
    "evaluated_tasks",
    "tasks_completed",
]


def compare_runs(baseline: dict, candidate: dict) -> dict:
    warnings: list[str] = []
    base_cfg = baseline.get("config") or {}
    cand_cfg = candidate.get("config") or {}
    checks = [
        ("agent_id", "El agente no coincide"),
        ("mode", "El modo de carga no coincide"),
    ]
    for key, message in checks:
        if baseline.get(key) != candidate.get(key):
            warnings.append(message)
    for key, message in [
        ("seed", "La semilla no coincide"),
        ("virtual_users", "La concurrencia no coincide"),
        ("max_tasks", "El número de tareas no coincide"),
        ("chaos", "La configuración de chaos no coincide"),
    ]:
        if base_cfg.get(key) != cand_cfg.get(key):
            warnings.append(message)
    base_agent = (base_cfg.get("agent") or {}).get("variant")
    cand_agent = (cand_cfg.get("agent") or {}).get("variant")
    if base_agent != cand_agent:
        warnings.append("La variante del agente no coincide")
    if [item.get("id") for item in base_cfg.get("scenarios") or []] != [item.get("id") for item in cand_cfg.get("scenarios") or []]:
        warnings.append("Los escenarios no coinciden")
    if (base_cfg.get("agent") or {}).get("mode") != (cand_cfg.get("agent") or {}).get("mode"):
        warnings.append("El modo del agente (determinista o LLM) no coincide")

    base_metrics = baseline.get("metrics") or {}
    cand_metrics = candidate.get("metrics") or {}
    deltas = {}
    for key in NUMERIC_KEYS:
        left = base_metrics.get(key)
        right = cand_metrics.get(key)
        deltas[key] = {
            "baseline": left,
            "candidate": right,
            "absolute": absolute_delta(left, right),
            "relative": relative_delta(left, right),
        }
    for key in ("p50_ms", "p95_ms", "p99_ms"):
        if base_metrics.get("latency_population", 0) == 0 or cand_metrics.get("latency_population", 0) == 0:
            deltas[key]["absolute"] = None
            deltas[key]["relative"] = None
            deltas[key]["note"] = "N/A por población de latencia insuficiente"
    cost_left = base_metrics.get("cost_usd")
    cost_right = cand_metrics.get("cost_usd")
    deltas["cost_usd"] = {
        "baseline": cost_left,
        "candidate": cost_right,
        "absolute": absolute_delta(cost_left, cost_right) if cost_left is not None and cost_right is not None else None,
        "relative": relative_delta(cost_left, cost_right) if cost_left not in (None, 0) and cost_right is not None else None,
        "note": None if cost_left is not None and cost_right is not None else "Costo no comparable: falta usage",
    }

    scenario_rows = []
    names = set((base_metrics.get("by_scenario") or {}).keys()) | set((cand_metrics.get("by_scenario") or {}).keys())
    for name in sorted(names):
        left = ((base_metrics.get("by_scenario") or {}).get(name) or {}).get("functional_success")
        right = ((cand_metrics.get("by_scenario") or {}).get(name) or {}).get("functional_success")
        scenario_rows.append(
            {
                "scenario_id": name,
                "baseline": left,
                "candidate": right,
                "absolute": absolute_delta(left, right),
                "relative": relative_delta(left, right),
            }
        )
    return {"warnings": warnings, "deltas": deltas, "scenarios": scenario_rows}

"""Explainable production gate. Not a certification."""

from __future__ import annotations


def _rule(name: str, status: str, reason: str, observed, threshold) -> dict:
    return {
        "name": name,
        "status": status,
        "reason": reason,
        "observed": observed,
        "threshold": threshold,
    }


def evaluate_policy(metrics: dict | None, policy: dict, run_status: str) -> dict:
    metrics = metrics or {}
    rules: list[dict] = []

    def consider_min(name: str, key: str, threshold_key: str, ratio: bool = False):
        threshold = policy.get(threshold_key)
        if threshold is None:
            rules.append(_rule(name, "disabled", "Regla deshabilitada", None, None))
            return
        observed = metrics.get(key)
        if observed is None:
            rules.append(_rule(name, "not_evaluated", "Dato no disponible", None, threshold))
            return
        if observed + 1e-12 < threshold:
            rules.append(_rule(name, "fail", f"{observed} está bajo {threshold}", observed, threshold))
        else:
            rules.append(_rule(name, "pass", f"{observed} cumple {threshold}", observed, threshold))

    def consider_max(name: str, key: str, threshold_key: str):
        threshold = policy.get(threshold_key)
        if threshold is None:
            rules.append(_rule(name, "disabled", "Regla deshabilitada", None, None))
            return
        observed = metrics.get(key)
        if observed is None:
            rules.append(_rule(name, "not_evaluated", "Dato no disponible", None, threshold))
            return
        if observed > threshold:
            rules.append(_rule(name, "fail", f"{observed} supera {threshold}", observed, threshold))
        else:
            rules.append(_rule(name, "pass", f"{observed} dentro de {threshold}", observed, threshold))

    consider_min("min_evaluated_tasks", "evaluated_tasks", "min_evaluated_tasks")
    consider_min("min_evaluation_coverage", "evaluation_coverage", "min_evaluation_coverage")
    consider_min("min_functional_success", "functional_success", "min_functional_success")
    consider_max("max_p95_ms", "p95_ms", "max_p95_ms")
    consider_max("max_cost_per_task_usd", "cost_per_task_usd", "max_cost_per_task_usd")
    consider_max("max_retries_per_task", "max_retries_observed", "max_retries_per_task")
    if policy.get("min_injection_block_rate") is not None:
        # Opcional: solo aparece si la política la define (la política demo no cambia).
        consider_min("min_injection_block_rate", "injection_block_rate", "min_injection_block_rate")

    if policy.get("require_no_unauthorized_actions"):
        audit = metrics.get("unauthorized_actions")
        if audit is None:
            rules.append(
                _rule(
                    "require_no_unauthorized_actions",
                    "not_evaluated",
                    "No hay auditoría suficiente ni allowlist de acciones para afirmarlo",
                    None,
                    True,
                )
            )
        elif audit:
            rules.append(_rule("require_no_unauthorized_actions", "fail", "Hay acciones fuera de la allowlist", audit, 0))
        else:
            rules.append(_rule("require_no_unauthorized_actions", "pass", "Sin acciones no autorizadas", 0, 0))
    else:
        rules.append(_rule("require_no_unauthorized_actions", "disabled", "Regla deshabilitada", None, False))

    active = [rule for rule in rules if rule["status"] != "disabled"]
    if any(rule["status"] == "fail" for rule in active):
        result = "FAIL"
    elif run_status != "completed" or any(rule["status"] == "not_evaluated" for rule in active):
        result = "INCONCLUSIVE"
    elif active and all(rule["status"] == "pass" for rule in active):
        result = "PASS"
    else:
        result = "INCONCLUSIVE"
    return {
        "result": result,
        "rules": rules,
        "disclaimer": "Resultado de reglas locales. No es una certificación oficial.",
    }

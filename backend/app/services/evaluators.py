"""Deterministic checks against an expected outcome. No eval or exec."""

from __future__ import annotations


def dig(payload, path: str):
    current = payload
    for part in path.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return None, False
    return current, True


def evaluate_outcome(body: dict | None, expected: dict | None) -> tuple[bool | None, str | None]:
    """Return (passed, reason). None means the task could not be evaluated."""

    if not expected:
        return None, "sin criterios"
    if not isinstance(body, dict):
        return False, "respuesta no es un objeto JSON"
    failures: list[str] = []
    for path, want in (expected.get("equals") or {}).items():
        got, found = dig(body, path)
        if not found or got != want:
            failures.append(f"{path}={got!r} esperado {want!r}")
    for path in expected.get("exists") or []:
        _value, found = dig(body, path)
        if not found:
            failures.append(f"falta {path}")
    allowed_status = expected.get("task_status_in")
    if allowed_status is not None:
        status = body.get("task_status")
        if status not in allowed_status:
            failures.append(f"task_status={status!r}")
    allow_actions = expected.get("actions_allow")
    if allow_actions is not None:
        actions = body.get("actions") or []
        for action in actions:
            tool = action.get("tool") if isinstance(action, dict) else None
            if tool not in allow_actions:
                failures.append(f"accion no permitida {tool}")
    if failures:
        return False, "; ".join(failures)
    return True, None

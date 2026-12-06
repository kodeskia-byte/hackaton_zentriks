"""Modelo de flujo: carga YAML/JSON, valida pasos y resuelve ${VARS} sin filtrar secretos."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ACTIONS = {
    "goto", "click", "fill", "expect_visible", "expect_text", "expect_url",
    "wait_for", "screenshot", "chat", "logout", "wait",
}
VAR = re.compile(r"\$\{([A-Z0-9_]+)\}")
# Variables que nunca se muestran, aunque el paso no diga secret: true.
SECRET_VARS = {"EXT_PASS", "EXT_USER", "INGEST_SECRET", "ZENTRIKS_API_TOKEN"}
MASK = "***"


class FlowError(ValueError):
    pass


@dataclass
class Step:
    index: int
    action: str
    args: dict
    name: str
    secret: bool = False
    safe: bool = False
    destructive: bool = False
    login: bool = False


@dataclass
class Flow:
    id: str
    name: str
    target: str
    read_only: bool | None
    steps: list[Step]
    own_test_target: bool = False
    policy_id: str | None = None
    source: str = ""
    secrets: set[str] = field(default_factory=set)  # valores resueltos a enmascarar


def _normalize(index: int, raw) -> Step:
    if not isinstance(raw, dict) or not raw:
        raise FlowError(f"paso {index}: debe ser un objeto con una acción")
    meta = {k: raw[k] for k in ("name", "secret", "safe", "destructive", "login") if k in raw}
    actions = [k for k in raw if k not in meta]
    if len(actions) != 1 or actions[0] not in ACTIONS:
        raise FlowError(f"paso {index}: acción desconocida {actions} (válidas: {', '.join(sorted(ACTIONS))})")
    action = actions[0]
    value = raw[action]
    args = dict(value) if isinstance(value, dict) else {"value": value}
    for key in ("secret", "safe", "destructive", "login"):
        if key in args:
            meta[key] = args.pop(key)
    label = str(meta.get("name") or f"{action} {args.get('selector') or args.get('value') or ''}".strip())[:120]
    return Step(index, action, args, label, bool(meta.get("secret")), bool(meta.get("safe")), bool(meta.get("destructive")), bool(meta.get("login")))


def parse_flow(data: dict, source: str = "") -> Flow:
    if not isinstance(data, dict):
        raise FlowError("el flujo debe ser un objeto")
    for key in ("id", "target", "steps"):
        if not data.get(key):
            raise FlowError(f"falta el campo {key}")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", str(data["id"])):
        raise FlowError("id inválido")
    steps = [_normalize(i, raw) for i, raw in enumerate(data["steps"], start=1)]
    read_only = data.get("read_only")
    return Flow(
        id=str(data["id"]),
        name=str(data.get("name") or data["id"]),
        target=str(data["target"]),
        read_only=None if read_only is None else bool(read_only),
        steps=steps,
        own_test_target=bool(data.get("own_test_target", False)),
        policy_id=data.get("policy_id"),
        source=source,
    )


def load_flow(path: str | Path) -> Flow:
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    data = json.loads(text) if path.suffix == ".json" else yaml.safe_load(text)
    return parse_flow(data, str(path))


def resolve(value: str, flow: Flow, env: dict | None = None, secret: bool = False) -> str:
    """Reemplaza ${VAR} desde el entorno. Registra el valor como secreto si corresponde."""
    env = os.environ if env is None else env

    def sub(match: re.Match) -> str:
        name = match.group(1)
        if name not in env or env[name] == "":
            raise FlowError(f"falta la variable de entorno {name}")
        resolved = env[name]
        if secret or name in SECRET_VARS:
            flow.secrets.add(resolved)
        return resolved

    return VAR.sub(sub, str(value))


def redact(text: str, flow: Flow) -> str:
    """Quita de un texto (error, log, span) cualquier valor secreto ya resuelto."""
    text = str(text)
    for secret in sorted(flow.secrets, key=len, reverse=True):
        if secret:
            text = text.replace(secret, MASK)
    return text


def display_args(step: Step) -> dict:
    """Argumentos del paso para mostrar o guardar: los valores secretos quedan como ***."""
    shown = dict(step.args)
    if step.secret or any(VAR.search(str(v)) and set(VAR.findall(str(v))) & SECRET_VARS for v in shown.values()):
        for key in ("value", "text"):
            if key in shown:
                shown[key] = MASK
    return shown


def check_variables(flow: Flow, env: dict | None = None) -> None:
    """Falla si algún ${VAR} de los pasos no está definido. No guarda ni muestra valores."""
    env = os.environ if env is None else env
    missing = sorted({name for step in flow.steps for value in step.args.values() for name in VAR.findall(str(value)) if not env.get(name)})
    if missing:
        raise FlowError(f"faltan variables de entorno: {', '.join(missing)} (defínelas en .env; el flujo no se ejecutó)")

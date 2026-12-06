"""Seguridad de los flujos: dominios permitidos, solo lectura y rate limit para sitios externos."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from urllib.parse import urlparse

from .model import Flow, FlowError, Step

DEFAULT_ALLOWED = "localhost,127.0.0.1,zentriks-demo-site.vercel.app"
DEFAULT_OWN = "localhost,127.0.0.1,zentriks-demo-site.vercel.app"
READ_ONLY_ACTIONS = {"goto", "click", "fill", "expect_visible", "expect_text", "expect_url", "wait_for", "screenshot", "wait", "logout"}
USER_AGENT = "ZentriksQA/1.0"
STEP_TIMEOUT_MS = 15_000
FLOW_TIMEOUT_S = 90
EXTERNAL_MIN_INTERVAL_S = 1.5
EXTERNAL_MAX_RUNS_PER_HOUR = 3


def _hosts(raw: str) -> set[str]:
    return {item.strip().lower() for item in raw.split(",") if item.strip()}


def allowed_domains(env: dict | None = None) -> set[str]:
    env = os.environ if env is None else env
    return _hosts(env.get("FLOWS_ALLOWED_DOMAINS") or DEFAULT_ALLOWED)


def own_targets(env: dict | None = None) -> set[str]:
    env = os.environ if env is None else env
    return _hosts(env.get("FLOWS_OWN_TARGETS") or DEFAULT_OWN)


def host_allowed(url: str, allowed: set[str]) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False  # bloquea file://, data:, javascript:, etc.
    host = parsed.hostname.lower()
    return any(host == item or host.endswith("." + item) for item in allowed)


def is_external(url: str, own: set[str]) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return not any(host == item or host.endswith("." + item) for item in own)


def effective_read_only(flow: Flow, own: set[str]) -> bool:
    """Por defecto solo lectura, salvo en objetivos propios de prueba que el YAML marque read_only: false."""
    if is_external(flow.target, own) and not flow.own_test_target:
        return True  # un sitio externo siempre es solo lectura, diga lo que diga el YAML
    return True if flow.read_only is None else flow.read_only


def check_step(step: Step, read_only: bool, *, own_test: bool = False) -> None:
    if step.destructive:
        raise FlowError(f"paso {step.index}: marcado destructive, no se ejecuta")
    if not read_only:
        return
    # En un objetivo propio el chat y un fill marcado safe (búsqueda) no compran ni borran.
    # Un sitio externo sigue sin poder usarlos: fill solo en el login.
    if own_test and step.action == "chat":
        return
    if step.action not in READ_ONLY_ACTIONS:
        raise FlowError(f"paso {step.index}: «{step.action}» no está permitido en modo solo lectura")
    if step.action == "click" and not step.safe:
        raise FlowError(f"paso {step.index}: click sin safe: true en modo solo lectura")
    if step.action == "fill" and not step.login:
        if own_test and step.safe and not step.secret:
            return
        raise FlowError(f"paso {step.index}: fill solo se permite en el login (login: true) en modo solo lectura")


def validate(flow: Flow, env: dict | None = None) -> bool:
    """Valida todo el flujo antes de abrir el navegador. Devuelve el modo solo lectura efectivo."""
    allowed = allowed_domains(env)
    target = flow.target
    if "${" not in target and not host_allowed(target, allowed):
        raise FlowError(f"el destino {target} no está en FLOWS_ALLOWED_DOMAINS")
    read_only = effective_read_only(flow, own_targets(env))
    for step in flow.steps:
        check_step(step, read_only, own_test=flow.own_test_target)
    return read_only


class RateLimiter:
    """Mínimo intervalo entre acciones y tope de ejecuciones por hora y dominio (persistido en disco)."""

    def __init__(self, state_path: Path, min_interval: float = EXTERNAL_MIN_INTERVAL_S, max_per_hour: int = EXTERNAL_MAX_RUNS_PER_HOUR, clock=time.time):
        self.state_path = Path(state_path)
        self.min_interval = min_interval
        self.max_per_hour = max_per_hour
        self.clock = clock
        self._last_action = 0.0

    def _load(self) -> dict:
        try:
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def runs_last_hour(self, domain: str) -> int:
        now = self.clock()
        return sum(1 for t in self._load().get(domain, []) if now - t < 3600)

    def acquire_run(self, domain: str) -> None:
        now = self.clock()
        state = self._load()
        recent = [t for t in state.get(domain, []) if now - t < 3600]
        if len(recent) >= self.max_per_hour:
            raise FlowError(f"rate limit: ya hubo {len(recent)} ejecuciones contra {domain} en la última hora (máx. {self.max_per_hour})")
        state[domain] = recent + [now]
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(state), encoding="utf-8")

    def wait_seconds(self) -> float:
        """Segundos a esperar antes de la próxima acción (y la registra)."""
        now = self.clock()
        wait = max(0.0, self._last_action + self.min_interval - now)
        self._last_action = now + wait
        return wait

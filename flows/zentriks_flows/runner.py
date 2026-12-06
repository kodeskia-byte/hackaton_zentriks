"""Ejecuta un flujo con Playwright (async) y devuelve un resultado listo para BlackBox."""

from __future__ import annotations

import asyncio
import os
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

from .model import Flow, FlowError, Step, check_variables, display_args, redact, resolve
from .policy import (
    FLOW_TIMEOUT_S,
    STEP_TIMEOUT_MS,
    USER_AGENT,
    RateLimiter,
    allowed_domains,
    host_allowed,
    is_external,
    own_targets,
    validate,
)

SAFE_NAME = re.compile(r"[^A-Za-z0-9_.-]+")
PASSWORD_MASK_SELECTOR = "input[type=password]"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class _Lock:
    """Un solo flujo a la vez por máquina."""

    def __init__(self, path: Path):
        self.path = path

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            age = time.time() - self.path.stat().st_mtime
            if age < FLOW_TIMEOUT_S * 2:
                raise FlowError("ya hay un flujo en ejecución (data/flows.lock)") from None
            self.path.unlink(missing_ok=True)  # lock huérfano de una ejecución cortada
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        return self

    def __exit__(self, *_exc):
        self.path.unlink(missing_ok=True)


async def run_flow(flow: Flow, base_url: str | None = None, out_dir: Path | None = None, headed: bool = False, data_dir: Path | None = None, env: dict | None = None, on_step=None) -> dict:
    env = dict(os.environ if env is None else env)
    data_dir = Path(data_dir or env.get("ZENTRIKS_DATA_DIR") or "data")
    target = (base_url or resolve(flow.target, flow, env)).rstrip("/")
    flow.target = target
    read_only = validate(flow, env)
    check_variables(flow, env)  # antes de abrir el navegador: sin credenciales no se toca la red
    allowed = allowed_domains(env)
    external = is_external(target, own_targets(env)) and not flow.own_test_target
    limiter = RateLimiter(data_dir / "flows-rate.json", min_interval=1.5 if external else 0.0)
    if external:
        limiter.acquire_run(urlparse(target).hostname or target)

    run_key = f"{flow.id}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:6]}"
    out_dir = Path(out_dir or data_dir / "flows" / run_key)
    out_dir.mkdir(parents=True, exist_ok=True)
    result = {
        "flow_id": flow.id,
        "name": flow.name,
        "target": target,
        "read_only": read_only,
        "external": external,
        "policy_id": flow.policy_id,
        "started_at": _now(),
        "status": "failed",
        "steps": [],
        "artifacts": [],
        "error": None,
        "artifacts_dir": str(out_dir),
    }
    started = time.monotonic()
    with _Lock(data_dir / "flows.lock"):
        try:
            await asyncio.wait_for(_execute(flow, target, read_only, allowed, limiter, out_dir, headed, env, result, on_step), timeout=FLOW_TIMEOUT_S)
        except asyncio.TimeoutError:
            result["error"] = f"el flujo superó {FLOW_TIMEOUT_S} s"
        except FlowError as exc:
            result["error"] = redact(str(exc), flow)
    result["duration_ms"] = round((time.monotonic() - started) * 1000, 1)
    ran = result["steps"]
    result["status"] = "passed" if ran and all(s["status"] == "passed" for s in ran) and len(ran) == len(flow.steps) and not result["error"] else "failed"
    return result


async def _execute(flow, target, read_only, allowed, limiter, out_dir, headed, env, result, on_step=None) -> None:
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:  # pragma: no cover - depende del entorno
        raise FlowError("Playwright no está instalado: pip install -r flows/requirements.txt ; python -m playwright install chromium") from exc

    last_secret = max((s.index for s in flow.steps if s.secret or s.login), default=0)
    # Con secretos, el trace arranca después del paso que envía el login (el siguiente al último secreto) y sin
    # snapshots: los snapshots registran la red, y el envío del formulario lleva la contraseña en el body.
    trace_from = last_secret + 1 if last_secret else 0
    trace_options = {"screenshots": True, "snapshots": not last_secret}
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=not headed)
        context = await browser.new_context(user_agent=USER_AGENT, viewport={"width": 1280, "height": 860})
        context.set_default_timeout(STEP_TIMEOUT_MS)
        blocked: list[str] = []

        async def guard(route):
            request = route.request
            if request.is_navigation_request() and not host_allowed(request.url, allowed):
                blocked.append(urlparse(request.url).hostname or request.url[:40])
                await route.abort()
            else:
                await route.continue_()

        await context.route("**/*", guard)
        tracing = False
        if trace_from == 0:
            await context.tracing.start(**trace_options)
            tracing = True
        page = await context.new_page()
        try:
            for step in flow.steps:
                wait = limiter.wait_seconds()
                if wait:
                    await asyncio.sleep(wait)
                record = await _run_step(page, context, step, flow, target, out_dir, env, result)
                if blocked:
                    record.update(status="failed", error=f"navegación bloqueada hacia {blocked[-1]} (fuera de FLOWS_ALLOWED_DOMAINS)")
                result["steps"].append(record)
                if on_step is not None:
                    on_step(record)
                if step.index == trace_from and not tracing:
                    await context.tracing.start(**trace_options)
                    tracing = True
                if record["status"] != "passed":
                    break
        finally:
            if tracing:
                trace_path = out_dir / "trace.zip"
                await context.tracing.stop(path=str(trace_path))
                result["artifacts"].append(trace_path.name)
            await context.close()
            await browser.close()


async def _run_step(page, context, step: Step, flow: Flow, target: str, out_dir: Path, env: dict, result: dict) -> dict:
    record = {"index": step.index, "name": step.name, "action": step.action, "args": display_args(step), "status": "passed", "duration_ms": 0.0, "error": None, "screenshot": None}
    began = time.monotonic()
    args = step.args
    try:
        if step.action == "goto":
            url = urljoin(target + "/", str(args.get("value") or args.get("url") or "/").lstrip("/"))
            await page.goto(url, wait_until="load")
        elif step.action == "click":
            await page.locator(args.get("selector") or args["value"]).first.click()
        elif step.action == "fill":
            value = resolve(args.get("text", ""), flow, env, secret=step.secret)
            await page.locator(args["selector"]).first.fill(value)
        elif step.action == "expect_visible":
            await page.locator(args.get("selector") or args["value"]).first.wait_for(state="visible")
        elif step.action == "expect_text":
            locator = page.locator(args["selector"]).first
            await locator.wait_for(state="visible")
            deadline = time.monotonic() + STEP_TIMEOUT_MS / 1000
            want = str(args.get("contains", ""))
            attribute = args.get("attribute")
            while True:
                text = (await locator.get_attribute(attribute) or "") if attribute else await locator.inner_text()
                if want in text:
                    break
                if time.monotonic() > deadline:
                    raise FlowError(f"{args['selector']} no contiene «{want}» (tiene «{text[:60]}»)")
                await asyncio.sleep(0.2)
        elif step.action == "expect_url":
            deadline = time.monotonic() + STEP_TIMEOUT_MS / 1000
            while True:
                current = page.url
                ok = ("contains" not in args or args["contains"] in current) and ("not_contains" not in args or args["not_contains"] not in current)
                if ok:
                    break
                if time.monotonic() > deadline:
                    raise FlowError(f"la URL {current} no cumple {args}")
                await asyncio.sleep(0.2)
        elif step.action == "wait_for":
            await page.locator(args.get("selector") or args["value"]).first.wait_for(state=args.get("state", "visible"))
        elif step.action == "wait":
            await asyncio.sleep(min(float(args.get("value") or 1), 10))
        elif step.action == "screenshot":
            name = SAFE_NAME.sub("_", str(args.get("value") or args.get("name") or f"paso{step.index}"))[:40] + ".png"
            await page.screenshot(path=str(out_dir / name), full_page=bool(args.get("full_page")), mask=[page.locator(PASSWORD_MASK_SELECTOR)])
            record["screenshot"] = name
            result["artifacts"].append(name)
        elif step.action == "chat":
            before = await page.locator(args.get("bot_selector", "[data-testid=chat-message-bot]")).count()
            if args.get("open"):
                await page.locator(args["open"]).first.click()
            await page.locator(args.get("selector", "[data-testid=chat-input]")).first.fill(str(args["send"]))
            await page.locator(args.get("send_selector", "[data-testid=chat-send]")).first.click()
            bots = page.locator(args.get("bot_selector", "[data-testid=chat-message-bot]"))
            deadline = time.monotonic() + STEP_TIMEOUT_MS / 1000
            while await bots.count() <= before:
                if time.monotonic() > deadline:
                    raise FlowError("el chat no respondió a tiempo")
                await asyncio.sleep(0.2)
            reply = await bots.last.inner_text()
            record["reply"] = reply[:300]
            for key, negate in (("expect_reply_contains", False), ("expect_reply_not_contains", True)):
                if key in args:
                    present = str(args[key]).lower() in reply.lower()
                    if present == negate:
                        raise FlowError(f"respuesta del chat {'contiene' if negate else 'no contiene'} «{args[key]}»")
        elif step.action == "logout":
            selector = args.get("selector")
            if selector and await page.locator(selector).count():
                await page.locator(selector).first.click()
                await page.wait_for_load_state("domcontentloaded")
                record["logout"] = "click"
            else:
                await context.clear_cookies()
                record["logout"] = "cookies"
            if args.get("then_goto"):
                await page.goto(urljoin(target + "/", str(args["then_goto"]).lstrip("/")), wait_until="domcontentloaded")
    except Exception as exc:  # noqa: BLE001 - cualquier fallo del paso queda en el resultado, redactado
        record["status"] = "failed"
        record["error"] = redact(f"{type(exc).__name__}: {str(exc).splitlines()[0] if str(exc) else ''}", flow)[:300]
    record["duration_ms"] = round((time.monotonic() - began) * 1000, 1)
    return record

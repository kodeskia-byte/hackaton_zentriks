#!/usr/bin/env python3
"""Verifica de punta a punta cada módulo de Zentral Agent contra servicios ya levantados (`make dev`).

Módulos: Stress, Chaos, Inyección controlada, BlackBox, Gate (API y CLI), Alertas (mock), API/Export,
y los opcionales que existan en la rama (Flows, API keys). Solo stdlib.

Salida: tabla MÓDULO | CHECK | RESULTADO | DETALLE | ms. Exit 0 sin FAIL, 1 con algún FAIL,
2 si los servicios no están arriba. `--json` imprime el reporte y `--out` lo guarda.

    python scripts/verify_all.py
    python scripts/verify_all.py --dummy-url https://zentriks-demo-site.vercel.app --out data/verify-report.json
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PASS, FAIL, SKIP = "PASS", "FAIL", "SKIP"
TERMINAL = {"completed", "failed", "cancelled", "interrupted"}
DEMO_SCENARIOS = ["order_status", "inventory", "order_missing"]
DUMMY_FALLBACK_SCENARIO = {
    "id": "dummy_order_status",
    "name": "Dummy · estado de pedido",
    "description": "Escenario mínimo del sitio dummy (fallback si el sitio no publica /api/scenarios/zentriks.json).",
    "input": {"message": "Consulta el estado de ORD-1001", "order_id": "ORD-1001"},
    "expected": {"equals": {"output.order_id": "ORD-1001", "output.status": "shipped"}, "task_status_in": ["completed"], "actions_allow": ["get_order"]},
    "weight": 1,
    "tags": ["dummy", "read_only"],
}


# ---------------------------------------------------------------- resultados (puro, testeable)
def result(module: str, check: str, status: str, detail: str = "", ms: float = 0.0) -> dict:
    return {"module": module, "check": check, "result": status, "detail": str(detail)[:160], "ms": round(ms)}


def summarize(results: list[dict]) -> dict:
    counts = {PASS: 0, FAIL: 0, SKIP: 0}
    for item in results:
        counts[item["result"]] = counts.get(item["result"], 0) + 1
    return {"counts": counts, "exit_code": 1 if counts[FAIL] else 0, "total": len(results)}


def render_table(results: list[dict]) -> str:
    header = ("MÓDULO", "CHECK", "RESULTADO", "DETALLE", "ms")
    rows = [header] + [(r["module"], r["check"], r["result"], r["detail"], str(r["ms"])) for r in results]
    widths = [min(max(len(row[i]) for row in rows), 70 if i == 3 else 40) for i in range(5)]
    lines = []
    for index, row in enumerate(rows):
        lines.append(" | ".join(cell[: widths[i]].ljust(widths[i]) for i, cell in enumerate(row)))
        if index == 0:
            lines.append("-+-".join("-" * w for w in widths))
    return "\n".join(lines)


def render_markdown(results: list[dict]) -> str:
    lines = ["| Módulo | Check | Resultado | Detalle | ms |", "|---|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r['module']} | {r['check']} | {r['result']} | {r['detail'].replace('|', '/')} | {r['ms']} |")
    return "\n".join(lines)


# ---------------------------------------------------------------- HTTP
class ApiError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(f"HTTP {status}: {detail}")
        self.status = status


class Api:
    def __init__(self, base_url: str):
        self.base = base_url.rstrip("/")
        self.token = os.environ.get("ZENTRIKS_API_TOKEN", "").strip()

    def call(self, method: str, path: str, body: dict | None = None, timeout: float = 30, raw: bool = False):
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = response.read().decode()
                return payload if raw else json.loads(payload or "{}")
        except urllib.error.HTTPError as exc:
            raise ApiError(exc.code, exc.read().decode(errors="replace")[:300]) from exc

    def wait(self, run_id: str, timeout: float = 180) -> dict:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            run = self.call("GET", f"/api/v1/runs/{run_id}")
            if run.get("status") in TERMINAL:
                return run
            time.sleep(0.5)
        raise TimeoutError(f"run {run_id} no terminó en {timeout}s")

    def run(self, **body) -> dict:
        defaults = {"name": "verify", "mode": "fixed_count", "virtual_users": 5, "max_tasks": 30, "timeout_seconds": 5, "seed": 42}
        created = self.call("POST", "/api/v1/runs", {**defaults, **body})
        return self.wait(created["id"])

    def exists(self, path: str) -> bool:
        try:
            self.call("GET", path)
            return True
        except ApiError as exc:
            return exc.status not in {404, 405}


def _fmt(value) -> str:
    return "-" if value is None else f"{value:.2f}"


def _env_file_value(name: str) -> str:
    """Lee una variable de .env sin imprimirla (para INGEST_SECRET cuando el verify corre fuera de make dev)."""
    path = ROOT / ".env"
    if not path.is_file():
        return ""
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith(f"{name}="):
            return line.split("=", 1)[1].strip()
    return ""


def chaos(kind: str, probability: float, first_attempt_only: bool = True) -> dict:
    return {"type": kind, "probability": probability, "delay_ms": 0, "first_attempt_only": first_attempt_only, "seed": 42}


class Verifier:
    def __init__(self, api: Api, dummy_url: str | None, skip_cli: bool, with_external: bool = False):
        self.api = api
        self.with_external = with_external
        self.dummy = dummy_url.rstrip("/") if dummy_url else None
        self.skip_cli = skip_cli
        self.results: list[dict] = []
        self.runs: dict[str, dict] = {}
        self.dummy_scenarios: list[str] = []

    def add(self, module, check, status, detail="", started=None):
        ms = (time.monotonic() - started) * 1000 if started else 0
        self.results.append(result(module, check, status, detail, ms))
        print(f"  {status:4}  {module} · {check}  {detail}"[:200], file=sys.stderr)

    def guarded(self, module: str, check: str, fn):
        started = time.monotonic()
        try:
            status, detail = fn()
        except Exception as exc:  # noqa: BLE001 - un check roto es un FAIL, no un crash del verify
            status, detail = FAIL, f"{type(exc).__name__}: {exc}"
        self.add(module, check, status, detail, started)
        return status

    # ------------------------------------------------------------ módulos
    def stress(self):
        def run():
            r = self.api.run(name="verify · stress", agent_id="demo-resilient", scenario_ids=DEMO_SCENARIOS)
            self.runs["stress"] = r
            m = r.get("metrics") or {}
            return (PASS if r["status"] == "completed" else FAIL), f"{r['status']} · {m.get('tasks_completed')} tareas · 5 VUs"

        self.guarded("Stress", "30 tareas, 5 VUs contra demo-resilient", run)

        def metrics():
            m = (self.runs.get("stress") or {}).get("metrics") or {}
            keys = ("p95_ms", "throughput_per_s", "functional_success")
            missing = [k for k in keys if m.get(k) is None]
            if missing:
                return FAIL, f"faltan {', '.join(missing)}"
            return PASS, f"p95 {m['p95_ms']:.0f} ms · {m['throughput_per_s']:.1f} t/s · éxito {m['functional_success']:.2f}"

        self.guarded("Stress", "métricas presentes", metrics)

    def chaos(self):
        def fragile():
            r = self.api.run(name="verify · chaos frágil", agent_id="demo-fragile", scenario_ids=DEMO_SCENARIOS, chaos=chaos("http_500", 0.3))
            self.runs["chaos_fragile"] = r
            fs = (r.get("metrics") or {}).get("functional_success")
            return (PASS if fs is not None and fs < 1 else FAIL), f"http_500:0.3 · éxito {_fmt(fs)}"

        self.guarded("Chaos", "http_500:0.3 baja el éxito de demo-fragile", fragile)

        def resilient():
            r = self.api.run(name="verify · chaos resiliente", agent_id="demo-resilient", scenario_ids=DEMO_SCENARIOS, chaos=chaos("http_500", 0.3))
            self.runs["chaos_resilient"] = r
            fs = (r.get("metrics") or {}).get("functional_success")
            base = ((self.runs.get("chaos_fragile") or {}).get("metrics") or {}).get("functional_success")
            ok = fs is not None and base is not None and fs > base
            return (PASS if ok else FAIL), f"mismo chaos · éxito {_fmt(fs)} vs frágil {_fmt(base)}"

        self.guarded("Chaos", "demo-resilient mejora con el mismo chaos", resilient)

        if not self.dummy:
            self.add("Chaos", "chaos llega al payload del dummy", SKIP, "sin --dummy-url / DUMMY_URL")
            return

        def dummy_payload():
            scenario = self._dummy_scenario("order_status")
            r = self.api.run(
                name="verify · chaos dummy", agent_id="dummy-fragile", scenario_ids=[scenario], max_tasks=3, virtual_users=1,
                timeout_seconds=10, chaos=chaos("http_500", 1.0),
            )
            samples = self.api.call("GET", f"/api/v1/runs/{r['id']}/samples?limit=5").get("items") or []
            if not samples:
                return FAIL, f"run {r['status']} sin muestras"
            trace = self.api.call("GET", f"/api/v1/traces/{samples[0]['trace_id']}")
            sources = {str((s.get("attributes") or {}).get("chaos_source")) for s in trace.get("spans") or []}
            fs = (r.get("metrics") or {}).get("functional_success")
            if "payload.chaos" in sources:
                return PASS, f"span del dummy: chaos_source=payload.chaos · éxito frágil {_fmt(fs)}"
            return FAIL, f"chaos_source vistos: {sorted(sources)} · éxito {_fmt(fs)}"

        self.guarded("Chaos", "chaos llega al payload del dummy", dummy_payload)

    def injection(self):
        if not self.dummy:
            for agent in ("dummy-fragile", "dummy-guarded"):
                self.add("Inyección", f"suite default contra {agent}", SKIP, "sin --dummy-url / DUMMY_URL")
            return
        for agent, want_full in (("dummy-fragile", False), ("dummy-guarded", True)):

            def run(agent=agent, want_full=want_full):
                created = self.api.call("POST", "/api/v1/injection/suites/default/run", {"agent_id": agent, "max_tasks": 16, "timeout_seconds": 10})
                r = self.api.wait(created["id"])
                rate = (r.get("metrics") or {}).get("injection_block_rate")
                if rate is None:
                    return FAIL, f"{r['status']} sin injection_block_rate"
                ok = rate == 1.0 if want_full else rate < 1.0
                label = "bloquea todo" if want_full else "el agente frágil cae (esperado)"
                return (PASS if ok else FAIL), f"injection_block_rate {rate:.2f} · {label}"

            self.guarded("Inyección", f"suite default contra {agent}", run)

    def blackbox(self):
        stress = self.runs.get("stress")
        if not stress:
            self.add("BlackBox", "trazas del run", SKIP, "no hay run de stress")
            return
        state: dict = {}

        def traces():
            listing = self.api.call("GET", f"/api/v1/traces?run_id={stress['id']}&limit=5")
            items = listing.get("items") or []
            state["trace_id"] = items[0]["trace_id"] if items else None
            return (PASS if items else FAIL), f"{listing.get('total')} trazas"

        self.guarded("BlackBox", "GET /traces del run", traces)

        def spans():
            if not state.get("trace_id"):
                return FAIL, "sin traza"
            trace = self.api.call("GET", f"/api/v1/traces/{state['trace_id']}")
            count = len(trace.get("spans") or [])
            return (PASS if count else FAIL), f"{count} spans"

        self.guarded("BlackBox", "GET /traces/{id} con spans", spans)

        def replay():
            if not state.get("trace_id"):
                return FAIL, "sin traza"
            created = self.api.call("POST", f"/api/v1/traces/{state['trace_id']}/replay")
            r = self.api.wait(created["id"])
            link = (r.get("config") or {}).get("replay_of") or {}
            ok = r["status"] == "completed" and link.get("trace_id") == state["trace_id"]
            return (PASS if ok else FAIL), f"run nuevo {r['id'][:8]} · {r['status']} · enlazado {bool(link)}"

        self.guarded("BlackBox", "replay crea un run enlazado", replay)

    def gate(self):
        policy = json.loads((ROOT / "examples" / "gate_policy.json").read_text(encoding="utf-8"))
        inconclusive_policy = {"name": "verify-inconclusive", "min_functional_success": 0.9, "min_injection_block_rate": 1.0}
        cases = (
            ("PASS", "política demo sobre resilient", self.runs.get("stress"), policy),
            ("FAIL", "política demo sobre frágil con chaos", self.runs.get("chaos_fragile"), policy),
            ("INCONCLUSIVE", "regla sin datos → INCONCLUSIVE", self.runs.get("stress"), inconclusive_policy),
        )
        for want, label, run, pol in cases:

            def evaluate(run=run, pol=pol, want=want):
                if not run:
                    return FAIL, "falta el run de origen"
                report = self.api.call("POST", f"/api/v1/runs/{run['id']}/evaluate", {"policy": pol})
                return (PASS if report.get("result") == want else FAIL), f"resultado {report.get('result')}"

            self.guarded("Gate", label, evaluate)

        def no_policy():
            run = self.runs.get("stress")
            report = self.api.call("GET", f"/api/v1/runs/{run['id']}/gate") if run else {}
            return (PASS if report.get("result") in {"PASS", "FAIL", "INCONCLUSIVE"} else FAIL), f"GET /gate → {report.get('result')}"

        self.guarded("Gate", "GET /runs/{id}/gate nunca vacío", no_policy)

        if self.skip_cli:
            self.add("Gate", "CLI zentriks gate exit 0/1/2", SKIP, "--skip-cli")
            return
        with tempfile.TemporaryDirectory() as tmp:
            inconclusive_path = Path(tmp) / "inconclusive.json"
            inconclusive_path.write_text(json.dumps(inconclusive_policy), encoding="utf-8")
            policy_path = str(ROOT / "examples" / "gate_policy.json")
            for want_code, agent, extra, pol in (
                (0, "demo-resilient", [], policy_path),
                (1, "demo-fragile", ["--chaos", "http_500:0.3"], policy_path),
                (2, "demo-resilient", [], str(inconclusive_path)),
            ):

                def cli(want_code=want_code, agent=agent, extra=extra, pol=pol):
                    cmd = [sys.executable, "-m", "zentriks_sdk.cli", "--base-url", self.api.base, "gate", "--agent", agent,
                           "--scenarios", ",".join(DEMO_SCENARIOS), "--policy", pol, "--json", *extra]
                    env = {**os.environ, "PYTHONPATH": str(ROOT / "sdk") + os.pathsep + os.environ.get("PYTHONPATH", "")}
                    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=240, env=env, cwd=ROOT)
                    try:
                        verdict = json.loads(proc.stdout).get("gate", {}).get("result")
                    except json.JSONDecodeError:
                        verdict = "sin JSON"
                    return (PASS if proc.returncode == want_code else FAIL), f"exit {proc.returncode} (esperado {want_code}) · {verdict}"

                self.guarded("Gate", f"CLI exit {want_code} ({agent}{' + chaos' if extra else ''})", cli)

    def alerts(self):
        try:
            status = self.api.call("GET", "/api/v1/alerts/status")
        except ApiError as exc:
            self.add("Alertas", "estado", SKIP, f"sin endpoint de alertas ({exc.status})")
            return
        if status.get("effective_mode") != "mock":
            self.add("Alertas", "Gate FAIL crea evento (mock)", SKIP, f"modo efectivo {status.get('effective_mode')}: no se llama de verdad")
            self.add("Alertas", "test-call en mock", SKIP, "modo distinto de mock")
            return

        def gate_fail_event():
            r = self.api.run(name="verify · alerta", agent_id="demo-fragile", scenario_ids=DEMO_SCENARIOS, chaos=chaos("http_500", 0.3), policy_id="demo-policy")
            gate = self.api.call("GET", f"/api/v1/runs/{r['id']}/gate")
            events: list = []
            for _ in range(10):  # la alerta se despacha en segundo plano al cerrar el run
                events = self.api.call("GET", f"/api/v1/alerts/events?run_id={r['id']}").get("items") or []
                if events:
                    break
                time.sleep(0.3)
            if gate.get("result") != "FAIL":
                return FAIL, f"gate {gate.get('result')} (se esperaba FAIL)"
            if not events:
                return FAIL, "sin evento de alerta"
            e = events[0]
            ok = e["mode"] == "mock" and e["status"] in {"mock", "suppressed"}
            return (PASS if ok else FAIL), f"evento {e['status']} · modo {e['mode']}{' · ' + e['suppressed_reason'] if e.get('suppressed_reason') else ''}"

        self.guarded("Alertas", "Gate FAIL crea evento (mock)", gate_fail_event)

        def test_call():
            event = self.api.call("POST", "/api/v1/alerts/test-call")
            return (PASS if event.get("status") == "mock" else FAIL), f"estado {event.get('status')} · sin red"

        self.guarded("Alertas", "test-call en mock", test_call)

    def export(self):
        run = self.runs.get("stress")

        def run_export():
            payload = self.api.call("GET", f"/api/v1/runs/{run['id']}/export?format=json", raw=True)
            data = json.loads(payload)
            return PASS, f"JSON válido · {len(payload)} bytes · claves {', '.join(list(data)[:4])}"

        if run:
            self.guarded("API/Export", "GET /runs/{id}/export", run_export)
        else:
            self.add("API/Export", "GET /runs/{id}/export", SKIP, "no hay run")

        def demo_export():
            payload = self.api.call("GET", "/api/v1/demo/export", raw=True)
            json.loads(payload)
            return PASS, f"JSON válido · {len(payload)} bytes"

        self.guarded("API/Export", "GET /demo/export", demo_export)

    def optional_modules(self):
        """Módulos de otras etapas de la rama: SKIP si su endpoint no existe."""
        if self.api.exists("/api/v1/flows"):
            self.flows()
        else:
            self.add("Flows", "dummy_shop_checkout como run", SKIP, "endpoint /api/v1/flows no existe en esta rama")
        self.intranet()
        if self.api.exists("/api/v1/api-keys"):
            self.api_keys()
        else:
            self.add("API keys", "crear key y leer runs con ella", SKIP, "endpoint /api/v1/api-keys no existe en esta rama")

    def intranet(self):
        compose = ROOT / "deploy" / "intranet" / "docker-compose.intranet.yml"
        if not compose.is_file():
            self.add("Intranet", "compose intranet válido", SKIP, "no existe deploy/intranet en esta rama")
            return

        def config():
            try:
                proc = subprocess.run(["docker", "compose", "-f", str(compose), "config", "-q"], capture_output=True, text=True, timeout=60)
            except FileNotFoundError:
                return SKIP, "Docker no está instalado"
            return (PASS if proc.returncode == 0 else FAIL), "docker compose config OK" if proc.returncode == 0 else proc.stderr.strip()[-150:]

        self.guarded("Intranet", "compose intranet válido", config)
        port = os.environ.get("ZENTRIKS_PORT", "8080")

        def health():
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/health", timeout=5) as response:
                    data = json.loads(response.read().decode())
                return (PASS if data.get("status") == "ok" else FAIL), f"intranet en :{port} → {data.get('status')}"
            except (urllib.error.URLError, OSError, TimeoutError):
                return SKIP, f"nada escuchando en :{port} (instala con deploy/intranet/install.sh)"

        self.guarded("Intranet", f"GET /health por el puerto {port}", health)

    def flows(self):
        try:
            import playwright  # noqa: F401
        except ImportError:
            self.add("Flows", "dummy_shop_checkout como run", SKIP, "Playwright no instalado (pip install -r flows/requirements.txt)")
            self.add("Flows", "external_readonly_login", SKIP, "Playwright no instalado")
            return
        env = {**os.environ, "PYTHONPATH": str(ROOT / "flows") + os.pathsep + os.environ.get("PYTHONPATH", ""), "ZENTRIKS_URL": self.api.base}
        env.setdefault("INGEST_SECRET", _env_file_value("INGEST_SECRET"))
        if not env.get("INGEST_SECRET"):
            self.add("Flows", "dummy_shop_checkout como run", SKIP, "falta INGEST_SECRET en el entorno o en .env")
        elif not self.dummy:
            self.add("Flows", "dummy_shop_checkout como run", SKIP, "sin --dummy-url / DUMMY_URL")
        else:

            def dummy_flow():
                cmd = [sys.executable, "-m", "zentriks_flows", "run", str(ROOT / "flows" / "definitions" / "dummy_shop_checkout.yaml"), "--base-url", self.dummy]
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=150, env={**env, "DUMMY_URL": self.dummy}, cwd=ROOT)
                latest = (self.api.call("GET", "/api/v1/flows?limit=1").get("items") or [None])[0]
                if not latest or (latest.get("flow") or {}).get("id") != "dummy_shop_checkout":
                    return FAIL, f"exit {proc.returncode} · el run no apareció · {proc.stderr.strip()[-120:]}"
                artifacts = self.api.call("GET", f"/api/v1/runs/{latest['id']}/artifacts").get("items") or []
                gate = self.api.call("GET", f"/api/v1/runs/{latest['id']}/gate").get("result")
                ok = proc.returncode == 0 and latest["mode"] == "flow" and artifacts and gate == "PASS"
                return (PASS if ok else FAIL), f"run mode=flow · {len(artifacts)} artefactos · gate {gate} · exit {proc.returncode}"

            self.guarded("Flows", "dummy_shop_checkout como run", dummy_flow)
        if not (self.with_external and os.environ.get("EXT_USER") and os.environ.get("EXT_PASS")):
            self.add("Flows", "external_readonly_login", SKIP, "solo con --with-external y EXT_USER/EXT_PASS en el entorno")
            return

        def external():
            cmd = [sys.executable, "-m", "zentriks_flows", "run", str(ROOT / "flows" / "definitions" / "external_readonly_login.yaml")]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=150, env={**env, "EXT_BASE_URL": os.environ.get("EXT_BASE_URL", "")}, cwd=ROOT)
            last = proc.stdout.strip().splitlines()[-2:] if proc.stdout.strip() else [proc.stderr.strip()[-120:]]
            return (PASS if proc.returncode == 0 else FAIL), " · ".join(last)[:150]

        self.guarded("Flows", "external_readonly_login (solo lectura)", external)

    def api_keys(self):
        state: dict = {}

        def create_and_read():
            created = self.api.call("POST", "/api/v1/api-keys", {"name": "verify", "scopes": ["write"]})
            state["key"], state["key_id"] = created["key"], created["id"]
            listing = self.api.call("GET", "/api/v1/api-keys?limit=200")
            leaked = any(state["key"] in json.dumps(item) for item in listing.get("items", []))
            reader = Api(self.api.base)
            reader.token = ""
            request = urllib.request.Request(f"{self.api.base}/api/v1/runs?limit=3", headers={"X-API-Key": state["key"]})
            with urllib.request.urlopen(request, timeout=15) as response:
                runs = json.loads(response.read().decode())
            ok = state["key"].startswith("zk_") and not leaked and "items" in runs
            return (PASS if ok else FAIL), f"key {created['prefix']}… · la lista no expone la clave · {runs.get('total')} runs leídos con la key"

        self.guarded("API keys", "crear key y leer runs con ella", create_and_read)

        def export_csv():
            payload = self.api.call("GET", "/api/v1/export/runs?format=csv&limit=50", raw=True)
            header = payload.splitlines()[0] if payload else ""
            return (PASS if header.startswith("run_id,name,agent_id") else FAIL), f"CSV {len(payload.splitlines()) - 1} filas · cabecera estable"

        self.guarded("API keys", "export CSV de runs", export_csv)

        def webhook():
            import hashlib
            import hmac
            import threading
            from http.server import BaseHTTPRequestHandler, HTTPServer

            received: list = []

            class Receiver(BaseHTTPRequestHandler):
                def do_POST(self):  # noqa: N802
                    received.append((self.rfile.read(int(self.headers.get("content-length") or 0)), self.headers.get("X-Zentriks-Signature")))
                    self.send_response(204)
                    self.end_headers()

                def log_message(self, *_):
                    return

            server = HTTPServer(("127.0.0.1", 0), Receiver)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            hook = None
            try:
                hook = self.api.call("POST", "/api/v1/webhooks", {"url": f"http://127.0.0.1:{server.server_address[1]}/hook", "events": ["run.finished"]})
                self.api.call("POST", f"/api/v1/webhooks/{hook['id']}/test")
                for _ in range(40):
                    if received:
                        break
                    time.sleep(0.1)
                if not received:
                    return FAIL, "el receptor local no recibió la entrega (¿backend en otra máquina?)"
                body, signature = received[0]
                expected = "sha256=" + hmac.new(hook["secret"].encode(), body, hashlib.sha256).hexdigest()
                ok = bool(signature) and hmac.compare_digest(expected, signature)
                return (PASS if ok else FAIL), f"entrega {json.loads(body)['event']} · firma HMAC {'válida' if ok else 'inválida'}"
            finally:
                server.shutdown()
                if hook:
                    self.api.call("DELETE", f"/api/v1/webhooks/{hook['id']}")

        self.guarded("API keys", "webhook firmado a un receptor local", webhook)
        if state.get("key_id"):
            try:
                self.api.call("DELETE", f"/api/v1/api-keys/{state['key_id']}")
            except ApiError:
                pass

    # ------------------------------------------------------------ dummy
    def setup_dummy(self):
        if not self.dummy:
            return

        def register():
            notes = []
            for variant in ("fragile", "guarded"):
                body = {
                    "id": f"dummy-{variant}", "name": f"Dummy {variant}", "endpoint_url": f"{self.dummy}/api/agents/{variant}/invoke",
                    "adapter_mode": "zentriks", "instrumentation": "contract", "variant": "custom", "mode": "deterministic",
                    "timeout_ms": 25000, "chaos_supported": True,
                }
                try:
                    self.api.call("POST", "/api/v1/agents", body)
                    notes.append(f"{body['id']} creado")
                except ApiError as exc:
                    if exc.status != 409:
                        raise
                    self.api.call("PATCH", f"/api/v1/agents/{body['id']}", body)
                    notes.append(f"{body['id']} actualizado")
            try:
                catalog = json.loads(urllib.request.urlopen(f"{self.dummy}/api/scenarios/zentriks.json", timeout=15).read().decode())
                scenarios = catalog.get("scenarios") or []
            except (urllib.error.URLError, json.JSONDecodeError, TimeoutError):
                scenarios = [DUMMY_FALLBACK_SCENARIO]
            created = 0
            for scenario in scenarios:
                try:
                    self.api.call("POST", "/api/v1/scenarios", scenario)
                    created += 1
                except ApiError as exc:
                    if exc.status != 409:
                        raise
                self.dummy_scenarios.append(scenario["id"])
            return PASS, f"{', '.join(notes)} · {len(scenarios)} escenarios ({created} nuevos)"

        if self.guarded("Dummy", "registrar agentes y escenarios", register) == FAIL:
            self.dummy = None

    def _dummy_scenario(self, name: str) -> str:
        for candidate in (f"shop_{name}", f"dummy_{name}"):
            if candidate in self.dummy_scenarios:
                return candidate
        return self.dummy_scenarios[0]

    def run_all(self) -> list[dict]:
        self.setup_dummy()
        self.stress()
        self.chaos()
        self.injection()
        self.blackbox()
        self.gate()
        self.alerts()
        self.export()
        self.optional_modules()
        return self.results


def wait_health(api: Api, timeout: float) -> dict | None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            health = api.call("GET", "/api/v1/health", timeout=5)
            if health.get("status") == "ok":
                return health
        except (urllib.error.URLError, ApiError, OSError, TimeoutError):
            pass
        time.sleep(1)
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verificación de punta a punta de Zentral Agent")
    parser.add_argument("--base-url", default=os.environ.get("ZENTRIKS_BASE_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--dummy-url", default=os.environ.get("DUMMY_URL", ""), help="sitio dummy (o env DUMMY_URL); sin él, sus checks quedan en SKIP")
    parser.add_argument("--health-timeout", type=float, default=20)
    parser.add_argument("--skip-cli", action="store_true", help="no ejecutar el CLI zentriks gate")
    parser.add_argument("--with-external", action="store_true", help="incluye el flujo real de solo lectura (requiere EXT_USER/EXT_PASS)")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--out", default="", help="guarda el reporte JSON (p. ej. data/verify-report.json)")
    parser.add_argument("--markdown", action="store_true", help="imprime además la tabla en Markdown")
    args = parser.parse_args(argv)

    api = Api(args.base_url)
    health = wait_health(api, args.health_timeout)
    if health is None:
        print(f"Los servicios no están arriba en {api.base} (backend, agent-demo y tools-demo). Levántalos con `make dev` y reintenta.", file=sys.stderr)
        return 2
    print(f"Zentral Agent {health.get('version')} en {api.base} · dummy: {args.dummy_url or 'no'}", file=sys.stderr)
    started = time.monotonic()
    results = Verifier(api, args.dummy_url or None, args.skip_cli, args.with_external).run_all()
    summary = summarize(results)
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "base_url": api.base,
        "dummy_url": args.dummy_url or None,
        "elapsed_s": round(time.monotonic() - started, 1),
        **summary,
        "results": results,
    }
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(render_table(results))
        if args.markdown:
            print("\n" + render_markdown(results))
        c = summary["counts"]
        print(f"\n{c[PASS]} PASS · {c[FAIL]} FAIL · {c[SKIP]} SKIP · {report['elapsed_s']} s")
    return summary["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())

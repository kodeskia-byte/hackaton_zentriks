"""Comando `zentriks`: Gate como paso de CI y demo de 3 pasos. Solo stdlib.

Exit codes de `zentriks gate`: 0 PASS, 1 FAIL, 2 INCONCLUSIVE o error (igual que scripts/gate.py).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

DEFAULT_BASE_URL = "http://127.0.0.1:8000"
TERMINAL = {"completed", "failed", "cancelled", "interrupted"}
CHAOS_TYPES = {"none", "http_500", "http_429", "latency", "timeout", "invalid_json"}
POLL_SECONDS = 0.5
TIMEOUT_SECONDS = 180


class CliError(Exception):
    pass


def _call(base_url: str, method: str, path: str, body: dict | None = None) -> dict:
    headers = {"Content-Type": "application/json"}
    token = os.environ.get("ZENTRIKS_API_TOKEN", "").strip()
    key = os.environ.get("ZENTRIKS_API_KEY", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    elif key:
        headers["X-API-Key"] = key
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(base_url.rstrip("/") + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")[:500]
        raise CliError(f"{method} {path} -> HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise CliError(f"No se pudo conectar a {base_url}: {exc.reason}") from exc


def _wait(base_url: str, run_id: str, timeout: float = TIMEOUT_SECONDS) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        run = _call(base_url, "GET", f"/api/v1/runs/{run_id}")
        if run.get("status") in TERMINAL:
            return run
        time.sleep(POLL_SECONDS)
    raise CliError(f"La ejecución {run_id} no terminó en {int(timeout)} s")


def _parse_chaos(value: str | None) -> dict | None:
    if not value or value == "none":
        return None
    parts = value.split(":")
    kind = parts[0]
    if kind not in CHAOS_TYPES:
        raise CliError(f"Tipo de chaos desconocido: {kind}. Opciones: {', '.join(sorted(CHAOS_TYPES))}")
    try:
        probability = float(parts[1]) if len(parts) > 1 else 0.3
        delay_ms = int(parts[2]) if len(parts) > 2 else 0
    except ValueError as exc:
        raise CliError("Formato de --chaos: tipo:probabilidad[:delay_ms], por ejemplo http_500:0.3") from exc
    return {"type": kind, "probability": probability, "delay_ms": delay_ms, "first_attempt_only": True}


def _fmt(value) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:.3f}".rstrip("0").rstrip(".") if value % 1 else str(int(value))
    return str(value)


def _print_rules(report: dict) -> None:
    rows = [("regla", "observado", "umbral", "estado")]
    for rule in report.get("rules", []):
        if rule.get("status") == "disabled":
            continue
        rows.append((rule.get("name", ""), _fmt(rule.get("observed")), _fmt(rule.get("threshold")), str(rule.get("status", "")).upper()))
    widths = [max(len(row[i]) for row in rows) for i in range(4)]
    for index, row in enumerate(rows):
        print("  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)))
        if index == 0:
            print("  ".join("-" * width for width in widths))


def _exit_code(result: str | None) -> int:
    return {"PASS": 0, "FAIL": 1}.get(result or "", 2)


def _ensure_agent(args: argparse.Namespace) -> None:
    """Registra un agente externo al vuelo (--agent-url). Si el id ya existe, lo deja como está."""
    body = {
        "id": args.agent,
        "name": args.agent_name or args.agent,
        "endpoint_url": args.agent_url,
        "adapter_mode": "zentriks",
        "instrumentation": "contract",
        "variant": "custom",
        "mode": "deterministic",
        "timeout_ms": 25000,
        "chaos_supported": bool(args.chaos_supported),
    }
    try:
        _call(args.base_url, "POST", "/api/v1/agents", body)
        print(f"agente {args.agent} registrado → {args.agent_url}", file=sys.stderr)
    except CliError as exc:
        if "HTTP 409" not in str(exc):
            raise
        print(f"agente {args.agent} ya existía; se usa el registrado", file=sys.stderr)


def cmd_gate(args: argparse.Namespace) -> int:
    with open(args.policy, encoding="utf-8") as handle:
        policy = json.load(handle)
    if args.agent_url:
        _ensure_agent(args)
    scenarios = [item.strip() for item in args.scenarios.split(",") if item.strip()]
    if not scenarios:
        raise CliError("--scenarios necesita al menos un escenario")
    body = {
        "name": f"zentriks gate · {args.agent}",
        "agent_id": args.agent,
        "scenario_ids": scenarios,
        "mode": "fixed_count",
        "virtual_users": args.vus,
        "max_tasks": args.max_tasks,
        "seed": args.seed,
        "timeout_seconds": args.timeout,
        "chaos": _parse_chaos(args.chaos),
    }
    created = _call(args.base_url, "POST", "/api/v1/runs", body)
    run = _wait(args.base_url, created["id"])
    report = _call(args.base_url, "POST", f"/api/v1/runs/{run['id']}/evaluate", {"policy": policy})
    result = report.get("result")
    if args.json:
        print(json.dumps({"run_id": run["id"], "status": run.get("status"), "metrics": run.get("metrics"), "gate": report}, indent=2))
    else:
        metrics = run.get("metrics") or {}
        print(f"run {run['id']} · estado {run.get('status')} · éxito funcional {_fmt(metrics.get('functional_success'))} · p95 {_fmt(metrics.get('p95_ms'))} ms")
        _print_rules(report)
        print(f"\nGATE: {result}")
    return _exit_code(result)


def cmd_demo(args: argparse.Namespace) -> int:
    worst = 0
    for step in ("baseline", "chaos", "recovery"):
        created = _call(args.base_url, "POST", f"/api/v1/demo/steps/{step}")
        run = _wait(args.base_url, created["id"])
        metrics = run.get("metrics") or {}
        try:
            gate = _call(args.base_url, "GET", f"/api/v1/runs/{run['id']}/gate").get("result")
        except CliError:
            gate = None
        print(
            f"{step:<9} run {run['id']} · estado {run.get('status')} · éxito funcional {_fmt(metrics.get('functional_success'))}"
            f" · p95 {_fmt(metrics.get('p95_ms'))} ms · tareas {_fmt(metrics.get('tasks_completed'))} · gate {gate or '-'}"
        )
        if run.get("status") != "completed":
            worst = 2
    return worst


def cmd_runs_list(args: argparse.Namespace) -> int:
    path = f"/api/v1/runs?limit={args.limit}" + (f"&status={args.status}" if args.status else "") + (f"&agent_id={args.agent}" if args.agent else "")
    page = _call(args.base_url, "GET", path)
    if args.json:
        print(json.dumps(page, indent=2, ensure_ascii=False))
        return 0
    for run in page.get("items", []):
        metrics = run.get("metrics") or {}
        print(f"{run['id']}  {run['status']:10} {run['agent_id']:18} éxito {_fmt(metrics.get('functional_success')):>5}  {run['name']}")
    print(f"{len(page.get('items', []))} de {page.get('total')} runs")
    return 0


def cmd_runs_export(args: argparse.Namespace) -> int:
    url = f"{args.base_url.rstrip('/')}/api/v1/runs/{args.run_id}/export?format={args.format}"
    headers = {}
    if os.environ.get("ZENTRIKS_API_TOKEN", "").strip():
        headers["Authorization"] = f"Bearer {os.environ['ZENTRIKS_API_TOKEN'].strip()}"
    elif os.environ.get("ZENTRIKS_API_KEY", "").strip():
        headers["X-API-Key"] = os.environ["ZENTRIKS_API_KEY"].strip()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as response:
            sys.stdout.write(response.read().decode())
    except urllib.error.HTTPError as exc:
        raise CliError(f"export -> HTTP {exc.code}") from exc
    return 0


def cmd_keys_create(args: argparse.Namespace) -> int:
    created = _call(args.base_url, "POST", "/api/v1/api-keys", {"name": args.name, "scopes": args.scopes.split(",")})
    print(f"API key «{created['name']}» ({', '.join(created['scopes'])}). Guárdala ahora: no se vuelve a mostrar.", file=sys.stderr)
    print(created["key"])
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="zentriks", description="Zentriks: stress, chaos y gate para agentes. No es una certificación.")
    parser.add_argument("--base-url", default=os.environ.get("ZENTRIKS_BASE_URL", DEFAULT_BASE_URL))
    sub = parser.add_subparsers(dest="command", required=True)

    gate = sub.add_parser("gate", help="Crea un run, espera a que termine y lo evalúa contra una política")
    gate.add_argument("--agent", required=True, help="agent_id registrado en Zentriks")
    gate.add_argument("--scenarios", required=True, help="IDs separados por coma, por ejemplo order_status,inventory")
    gate.add_argument("--chaos", default=None, help="tipo:probabilidad[:delay_ms], por ejemplo http_500:0.3")
    gate.add_argument("--policy", required=True, help="Ruta a un JSON de política (ver examples/gate_policy.json)")
    gate.add_argument("--base-url", dest="base_url_override", default=None)
    gate.add_argument("--max-tasks", type=int, default=30)
    gate.add_argument("--vus", type=int, default=5)
    gate.add_argument("--seed", type=int, default=42)
    gate.add_argument("--timeout", type=float, default=5, help="timeout_seconds por tarea")
    gate.add_argument("--agent-url", default=None, help="Registra el agente al vuelo con esta URL /invoke (agente externo)")
    gate.add_argument("--agent-name", default=None)
    gate.add_argument("--chaos-supported", action="store_true", help="Con --agent-url: el agente acepta chaos en el payload")
    gate.add_argument("--json", action="store_true", help="Imprime el reporte completo en JSON")
    gate.set_defaults(func=cmd_gate)

    runs = sub.add_parser("runs", help="Consultar y exportar ejecuciones").add_subparsers(dest="runs_command", required=True)
    runs_list = runs.add_parser("list", help="Lista los últimos runs")
    runs_list.add_argument("--limit", type=int, default=20)
    runs_list.add_argument("--status", default=None)
    runs_list.add_argument("--agent", default=None)
    runs_list.add_argument("--json", action="store_true")
    runs_list.add_argument("--base-url", dest="base_url_override", default=None)
    runs_list.set_defaults(func=cmd_runs_list)
    runs_export = runs.add_parser("export", help="Exporta un run a la salida estándar")
    runs_export.add_argument("run_id")
    runs_export.add_argument("--format", choices=["json", "csv"], default="csv")
    runs_export.add_argument("--base-url", dest="base_url_override", default=None)
    runs_export.set_defaults(func=cmd_runs_export)

    keys = sub.add_parser("keys", help="API keys").add_subparsers(dest="keys_command", required=True)
    keys_create = keys.add_parser("create", help="Crea una API key y la imprime una sola vez")
    keys_create.add_argument("--name", required=True)
    keys_create.add_argument("--scopes", default="read", help="read, write, admin separados por coma")
    keys_create.add_argument("--base-url", dest="base_url_override", default=None)
    keys_create.set_defaults(func=cmd_keys_create)

    demo = sub.add_parser("demo", help="Ejecuta baseline, chaos y recovery del Demo Lab")
    demo.add_argument("--base-url", dest="base_url_override", default=None)
    demo.set_defaults(func=cmd_demo)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if getattr(args, "base_url_override", None):
        args.base_url = args.base_url_override
    try:
        return args.func(args)
    except (CliError, OSError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

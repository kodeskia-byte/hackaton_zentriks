"""CLI: python -m zentriks_flows run flows/definitions/dummy_shop_checkout.yaml [--base-url URL] [--headed] [--no-upload]
        python -m zentriks_flows list"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from .model import FlowError, load_flow
from .runner import run_flow
from .upload import upload

DEFINITIONS = Path(__file__).resolve().parents[1] / "definitions"


def cmd_list(_args) -> int:
    for path in sorted(DEFINITIONS.glob("*.y*ml")):
        try:
            flow = load_flow(path)
            print(f"{flow.id:28} {len(flow.steps):2} pasos  {flow.target:28} {path.name}")
        except FlowError as exc:
            print(f"{path.name}: inválido ({exc})")
    return 0


def _print_step(step: dict) -> None:
    # Se imprime apenas termina cada paso (flush) para que la terminal web lo muestre en vivo.
    mark = "✓" if step["status"] == "passed" else "✗"
    print(f"  {mark} {step['index']:2}. {step['name'][:70]:70} {step['duration_ms']:7.0f} ms  {step['error'] or ''}", flush=True)


def cmd_run(args) -> int:
    try:
        flow = load_flow(args.flow)
        print(f"{flow.id}: {len(flow.steps)} pasos", flush=True)
        result = asyncio.run(run_flow(flow, base_url=args.base_url, headed=args.headed, on_step=_print_step))
    except FlowError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if result.get("error"):
        print(f"error: {result['error']}", file=sys.stderr)
    print(f"{result['flow_id']}: {result['status'].upper()} · {len(result['steps'])}/{len(flow.steps)} pasos · artefactos en {result['artifacts_dir']}")
    if not args.no_upload:
        sent = upload(result, base_url=args.zentriks_url)
        if sent["uploaded"]:
            print(f"run {sent['run_id']} en Zentriks · {len(sent['artifacts'])} artefactos{' · gate ' + sent['gate'] if sent.get('gate') else ''}")
        else:
            print(f"no se pudo subir a Zentriks ({sent['error']}); resultado en {sent['saved']}", file=sys.stderr)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "passed" else 1


def main(argv: list[str] | None = None) -> int:
    # En Windows la consola redirigida usa cp1252 y rompe con ✓/✗.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(prog="zentriks_flows", description="Flujos web con Playwright para Zentriks")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="Ejecuta un flujo YAML/JSON")
    run.add_argument("flow")
    run.add_argument("--base-url", default=None, help="Reemplaza el target del flujo (p. ej. http://127.0.0.1:3000)")
    run.add_argument("--zentriks-url", default=None, help="Backend de Zentriks (default ZENTRIKS_URL o http://127.0.0.1:8000)")
    run.add_argument("--headed", action="store_true")
    run.add_argument("--no-upload", action="store_true")
    run.add_argument("--json", action="store_true")
    run.set_defaults(func=cmd_run)
    sub.add_parser("list", help="Lista los flujos incluidos").set_defaults(func=cmd_list)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())

"""Sala de reuniones de los agentes Z.

Cada agente (Z-Stress, Z-Chaos, Z-BlackBox, Z-Gate, Z-Compare) explica las ejecuciones desde
su especialidad. El análisis es determinista: sale de las métricas, gates y trazas guardadas,
nunca de un modelo. Si un dato no existe se dice que no existe, no se inventa.

Todo son funciones puras sobre diccionarios, para poder probarlas sin base de datos.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from statistics import mean, median

from app.services.compare import compare_runs

AGENTS = [
    {"id": "stress", "name": "Z-Stress", "role": "Carga y rendimiento", "color": "#3B82F6", "photo": "z-stress.jpg"},
    {"id": "chaos", "name": "Z-Chaos", "role": "Resiliencia ante fallas", "color": "#EF4444", "photo": "z-chaos.jpg"},
    {"id": "blackbox", "name": "Z-BlackBox", "role": "Errores y trazas", "color": "#0EA5E9", "photo": "z-blackbox.jpg"},
    {"id": "gate", "name": "Z-Gate", "role": "Criterios de aceptación", "color": "#22C55E", "photo": "z-gate.jpg"},
    {"id": "compare", "name": "Z-Compare", "role": "Comparación entre runs", "color": "#8B5CF6", "photo": "z-compare.jpg"},
]
AGENT_BY_ID = {agent["id"]: agent for agent in AGENTS}
P95_TARGET_MS = 2000
SUCCESS_TARGET = 0.95
FINISHED = {"completed", "failed", "cancelled"}


# ---------------------------------------------------------------- formato

def pct(value: float | None) -> str:
    return "N/A" if value is None else f"{value * 100:.0f} %"


def ms(value: float | None) -> str:
    if value is None:
        return "N/A"
    return f"{value / 1000:.1f} s" if value >= 1000 else f"{value:.0f} ms"


def _num(value: float | None, digits: int = 1) -> str:
    return "N/A" if value is None else f"{value:.{digits}f}"


def _chaos(run: dict) -> str:
    chaos = (run.get("config") or {}).get("chaos") or {}
    kind = chaos.get("type") or "none"
    return "none" if kind == "none" or not chaos.get("probability") else kind


def _variant(run: dict) -> str:
    agent = (run.get("config") or {}).get("agent") or {}
    return agent.get("variant") or agent.get("name") or run.get("agent_id") or "?"


def _label(run: dict) -> str:
    return f"«{run.get('name') or run.get('id', '')[:8]}»"


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


# ---------------------------------------------------------------- análisis por agente

def _stress(load: list[dict]) -> dict:
    measured = [r for r in load if r.get("metrics")]
    if not measured:
        return _empty("stress", "Todavía no hay pruebas de carga terminadas para analizar.")
    m = [r["metrics"] for r in measured]
    tasks = sum(x.get("tasks_completed") or 0 for x in m)
    successes = [x["functional_success"] for x in m if x.get("functional_success") is not None]
    p95s = [(x["p95_ms"], r) for x, r in zip(m, measured) if x.get("p95_ms") is not None]
    throughput = [x.get("throughput_per_s") or 0 for x in m]
    peak = max((x.get("peak_concurrency") or 0 for x in m), default=0)
    slow = [r for v, r in p95s if v > P95_TARGET_MS]
    worst = max(p95s, key=lambda item: item[0]) if p95s else None
    findings = [
        f"Analicé {_plural(len(measured), 'prueba', 'pruebas')} con {tasks} tareas completadas y hasta {peak} usuarios en paralelo.",
        f"Éxito funcional mediano: {pct(median(successes)) if successes else 'N/A'}; throughput medio {_num(mean(throughput))} tareas/s.",
    ]
    if worst:
        findings.append(f"El p95 más alto fue {ms(worst[0])} en {_label(worst[1])}.")
    if slow:
        findings.append(f"{_plural(len(slow), 'prueba supera', 'pruebas superan')} el p95 objetivo de {ms(P95_TARGET_MS)}.")
    transport = [x["transport_success"] for x in m if x.get("transport_success") is not None and x["transport_success"] < 1]
    if transport:
        findings.append(f"En {_plural(len(transport), 'prueba', 'pruebas')} hubo fallas de transporte (timeouts o errores de red).")
    headline = "El rendimiento está dentro del objetivo." if not slow else f"La latencia es el punto débil: {len(slow)} de {len(p95s)} pruebas pasan los {ms(P95_TARGET_MS)} de p95."
    return {
        "headline": headline,
        "findings": findings,
        "metrics": {"pruebas": len(measured), "tareas": tasks, "p95_max_ms": worst[0] if worst else None, "usuarios_max": peak},
        "status": "warn" if slow or transport else "ok",
    }


def _chaos_agent(load: list[dict]) -> dict:
    chaotic = [r for r in load if r.get("metrics") and _chaos(r) != "none"]
    if not chaotic:
        return _empty("chaos", "No hubo pruebas con fallas inyectadas. Sin chaos no puedo medir la resiliencia.")
    by_variant: dict[str, list[float]] = {}
    for run in chaotic:
        value = run["metrics"].get("functional_success")
        if value is not None:
            by_variant.setdefault(_variant(run), []).append(value)
    kinds = Counter(_chaos(r) for r in chaotic)
    errors: Counter = Counter()
    for run in chaotic:
        errors.update(run["metrics"].get("errors") or {})
    findings = [
        f"Revisé {_plural(len(chaotic), 'prueba', 'pruebas')} con fallas inyectadas: " + ", ".join(f"{k} ×{v}" for k, v in kinds.most_common()) + ".",
    ]
    for variant, values in sorted(by_variant.items(), key=lambda item: mean(item[1])):
        findings.append(f"Variante {variant}: éxito bajo chaos {pct(mean(values))} en promedio ({_plural(len(values), 'prueba', 'pruebas')}).")
    if errors:
        findings.append("Errores observados: " + ", ".join(f"{k} ({v})" for k, v in errors.most_common(4)) + ".")
    ranked = sorted(by_variant.items(), key=lambda item: mean(item[1]))
    fragile = [v for v, values in ranked if mean(values) < SUCCESS_TARGET]
    if len(ranked) >= 2 and mean(ranked[-1][1]) - mean(ranked[0][1]) >= 0.2:
        headline = f"La variante {ranked[-1][0]} resiste las fallas ({pct(mean(ranked[-1][1]))}) y {ranked[0][0]} no ({pct(mean(ranked[0][1]))})."
    elif fragile:
        headline = f"Bajo fallas el éxito cae por debajo de {pct(SUCCESS_TARGET)} en: {', '.join(fragile)}."
    else:
        headline = "El agente mantiene el éxito funcional aun con fallas inyectadas."
    return {
        "headline": headline,
        "findings": findings,
        "metrics": {"pruebas_chaos": len(chaotic), **{f"exito_{k}": mean(v) for k, v in by_variant.items()}},
        "status": "warn" if fragile else "ok",
    }


def _blackbox(runs: list[dict], failures: list[dict]) -> dict:
    measured = [r for r in runs if r.get("metrics")]
    errors: Counter = Counter()
    scenarios: dict[str, list[float]] = {}
    for run in measured:
        errors.update(run["metrics"].get("errors") or {})
        for scenario, data in (run["metrics"].get("by_scenario") or {}).items():
            if isinstance(data, dict) and data.get("functional_success") is not None:
                scenarios.setdefault(scenario, []).append(data["functional_success"])
    flow_failed = [r for r in runs if r.get("mode") == "flow" and ((r.get("config") or {}).get("flow") or {}).get("status") == "failed"]
    failed_runs = [r for r in runs if r.get("status") == "failed"]
    if not measured and not failed_runs:
        return _empty("blackbox", "No hay trazas ni errores registrados todavía.")
    findings = []
    if errors:
        findings.append("Errores más frecuentes: " + ", ".join(f"{k} ({v})" for k, v in errors.most_common(5)) + ".")
    weak = sorted(((s, mean(v)) for s, v in scenarios.items()), key=lambda item: item[1])
    weak = [item for item in weak if item[1] < SUCCESS_TARGET]
    if weak:
        findings.append("Escenarios más débiles: " + ", ".join(f"{s} {pct(v)}" for s, v in weak[:3]) + ".")
    useful = [item for item in failures if (item.get("facts") or [""])[0] and not item["facts"][0].startswith("No hay spans")]
    for item in useful[:3]:
        findings.append(f"Traza {str(item.get('trace_id', ''))[:8]} ({item.get('scenario_id')}): {item['facts'][0]}")
    for run in flow_failed[:2]:
        error = ((run.get("config") or {}).get("flow") or {}).get("error") or "un paso no pasó"
        findings.append(f"El flujo {_label(run)} falló: {error[:140]}.")
    seen_errors: set[str] = set()
    for run in failed_runs:
        error = (run.get("error") or "").strip()
        if not error or run.get("mode") == "flow" or error in seen_errors:
            continue
        seen_errors.add(error)
        same = sum(1 for r in failed_runs if (r.get("error") or "").strip() == error)
        findings.append(f"{_plural(same, 'ejecución terminó', 'ejecuciones terminaron')} con error: {error[:140]} (por ejemplo {_label(run)}).")
        if len(seen_errors) >= 2:
            break
    if not findings:
        findings.append("Las trazas registradas no muestran errores.")
    top = errors.most_common(1)
    headline = f"El error dominante es {top[0][0]} ({top[0][1]} casos)." if top else ("Hay flujos web con pasos fallidos." if flow_failed else "No encontré errores en las trazas.")
    return {
        "headline": headline,
        "findings": findings,
        "metrics": {"errores": sum(errors.values()), "tipos_error": len(errors), "flujos_fallidos": len(flow_failed)},
        "status": "warn" if errors or flow_failed or failed_runs else "ok",
    }


def _gate(runs: list[dict], gates: dict[str, dict]) -> dict:
    evaluated = [(r, gates[r["id"]]) for r in runs if r.get("id") in gates]
    if not evaluated:
        return _empty("gate", "Ninguna ejecución tiene política asignada, así que no hay veredicto de aceptación.")
    results = Counter(g.get("result") for _, g in evaluated)
    failing: Counter = Counter()
    for _, gate in evaluated:
        for rule in gate.get("rules") or []:
            if rule.get("status") == "fail":
                failing[rule.get("name")] += 1
    latest_run, latest_gate = evaluated[0]
    findings = [
        f"Evalué {_plural(len(evaluated), 'ejecución', 'ejecuciones')}: " + ", ".join(f"{k} {v}" for k, v in results.most_common()) + ".",
        f"La más reciente, {_label(latest_run)}, dio {latest_gate.get('result')}.",
    ]
    if failing:
        findings.append("Reglas que más fallan: " + ", ".join(f"{k} ({v})" for k, v in failing.most_common(4)) + ".")
    for rule in latest_gate.get("rules") or []:
        if rule.get("status") == "fail":
            findings.append(f"En la última: {rule.get('name')} — {rule.get('reason')}.")
    passed = results.get("PASS", 0)
    headline = (
        f"{passed} de {len(evaluated)} ejecuciones aprueban la política."
        if passed
        else f"Ninguna de las {len(evaluated)} ejecuciones evaluadas aprueba la política."
    )
    return {
        "headline": headline,
        "findings": findings,
        "metrics": {"evaluadas": len(evaluated), **{k.lower(): v for k, v in results.items() if k}},
        "status": "ok" if passed == len(evaluated) else "warn",
        "failing_rules": dict(failing),
    }


def _compare(load: list[dict]) -> dict:
    measured = [r for r in load if r.get("metrics") and r["metrics"].get("functional_success") is not None]
    latest: dict[str, dict] = {}
    for run in measured:  # vienen del más reciente al más antiguo
        latest.setdefault(run.get("agent_id") or "?", run)
    findings: list[str] = []
    pair = None
    if len(latest) >= 2:
        ranked = sorted(latest.values(), key=lambda r: r["metrics"]["functional_success"])
        pair = (ranked[0], ranked[-1])
    elif len(measured) >= 2:
        pair = (measured[-1], measured[0])  # el más antiguo contra el más reciente
    if pair is None:
        return _empty("compare", "Necesito al menos dos ejecuciones medidas para comparar.")
    base, cand = pair
    report = compare_runs(base, cand)
    bm, cm = base["metrics"], cand["metrics"]
    delta = cm["functional_success"] - bm["functional_success"]
    findings.append(f"Base {_label(base)} ({_variant(base)}): éxito {pct(bm['functional_success'])}, p95 {ms(bm.get('p95_ms'))}.")
    findings.append(f"Candidato {_label(cand)} ({_variant(cand)}): éxito {pct(cm['functional_success'])}, p95 {ms(cm.get('p95_ms'))}.")
    findings.append(f"Diferencia de éxito funcional: {delta * 100:+.0f} puntos.")
    for warning in (report.get("warnings") or [])[:3]:
        findings.append(f"Ojo: {warning.lower()}, la comparación no es pareja.")
    if abs(delta) < 0.05:
        headline = "Las dos ejecuciones rinden prácticamente igual."
    else:
        better = cand if delta > 0 else base
        headline = f"{_label(better)} ({_variant(better)}) es {abs(delta) * 100:.0f} puntos mejor en éxito funcional."
    return {
        "headline": headline,
        "findings": findings,
        "metrics": {"base": base.get("id"), "candidato": cand.get("id"), "delta_exito": delta},
        "status": "ok",
        "pair": [base.get("id"), cand.get("id")],
    }


def _empty(agent_id: str, text: str) -> dict:
    return {"headline": text, "findings": [text], "metrics": {}, "status": "idle"}


# ---------------------------------------------------------------- recomendaciones

def _recommendations(runs: list[dict], sections: dict[str, dict], load: list[dict]) -> list[dict]:
    recs: list[dict] = []

    def add(priority: str, agent: str, text: str) -> None:
        recs.append({"priority": priority, "agent": AGENT_BY_ID[agent]["name"], "text": text})

    if not runs:
        add("alta", "stress", "Ejecutar el Demo Lab (baseline, chaos y recovery) para tener datos medidos que analizar.")
        return recs
    chaos = sections["chaos"]
    weak = [k[len("exito_"):] for k, v in chaos["metrics"].items() if k.startswith("exito_") and v < SUCCESS_TARGET]
    if weak:
        add("alta", "chaos", f"Agregar reintentos con backoff en lecturas idempotentes para {', '.join(weak)}: bajo fallas el éxito cae por debajo de {pct(SUCCESS_TARGET)}.")
    if not any(_chaos(r) != "none" for r in load):
        add("media", "chaos", "Correr al menos una prueba con http_500 o timeout inyectado antes de aprobar un agente.")
    stress = sections["stress"]
    if (stress["metrics"].get("p95_max_ms") or 0) > P95_TARGET_MS:
        add("alta", "stress", f"Bajar la latencia de cola: el p95 llegó a {ms(stress['metrics']['p95_max_ms'])}. Revisar timeouts de herramientas y reutilizar conexiones HTTP.")
    failing = sections["gate"].get("failing_rules") or {}
    if "min_evaluated_tasks" in failing:
        add("media", "gate", "Subir la cantidad de tareas por prueba al mínimo de la política (20) para que el veredicto sea concluyente.")
    if "min_functional_success" in failing:
        add("alta", "gate", "No promover a producción: hay ejecuciones bajo el éxito funcional mínimo de la política.")
    if "max_p95_ms" in failing:
        add("media", "gate", "Ajustar el umbral de p95 solo si el negocio lo acepta; si no, optimizar antes de liberar.")
    if sections["gate"]["status"] == "idle":
        add("media", "gate", "Asignar una política (por ejemplo demo-policy) a las pruebas para obtener un veredicto PASS/FAIL.")
    blackbox = sections["blackbox"]
    if blackbox["metrics"].get("flujos_fallidos"):
        add("media", "blackbox", "Revisar los selectores de los flujos web fallidos y re-ejecutarlos desde la Terminal.")
    if blackbox["metrics"].get("errores"):
        add("media", "blackbox", "Abrir en Z-BlackBox las trazas del error dominante y confirmar si coincide con el chaos inyectado o es un fallo propio.")
    for run in load[:20]:
        metrics = run.get("metrics") or {}
        if metrics.get("cost_coverage") in (None, 0) and metrics.get("tasks_completed"):
            add("baja", "gate", "Reportar el costo por tarea desde el agente para habilitar la regla de costo del gate.")
            break
    if sections["compare"]["status"] == "idle":
        add("baja", "compare", "Guardar una ejecución base y repetir con la misma semilla para medir mejoras con Z-Compare.")
    if not recs:
        add("baja", "gate", "Todo dentro de los objetivos. Mantener estas pruebas como regresión antes de cada despliegue.")
    order = {"alta": 0, "media": 1, "baja": 2}
    return sorted(recs, key=lambda item: order[item["priority"]])


# ---------------------------------------------------------------- briefing

def build_briefing(runs: list[dict], gates: dict[str, dict] | None = None, failures: list[dict] | None = None, agent_filter: str | None = None) -> dict:
    """runs: más reciente primero (run_dict). gates: run_id -> último gate. failures: muestras fallidas con facts."""
    gates = gates or {}
    failures = failures or []
    runs = [r for r in runs if r.get("status") in FINISHED]
    load = [r for r in runs if r.get("mode") != "flow"]
    flows = [r for r in runs if r.get("mode") == "flow"]
    sections = {
        "stress": _stress(load),
        "chaos": _chaos_agent(load),
        "blackbox": _blackbox(runs, failures),
        "gate": _gate(runs, gates),
        "compare": _compare(load),
    }
    statuses = Counter(r.get("status") for r in runs)
    successes = [r["metrics"]["functional_success"] for r in load if (r.get("metrics") or {}).get("functional_success") is not None]
    gate_results = Counter(gates[r["id"]].get("result") for r in runs if r.get("id") in gates)
    summary = {
        "runs_total": len(runs),
        "load_runs": len(load),
        "flow_runs": len(flows),
        "completed": statuses.get("completed", 0),
        "failed": statuses.get("failed", 0),
        "cancelled": statuses.get("cancelled", 0),
        "mean_success": mean(successes) if successes else None,
        "gate": dict(gate_results),
        "from": runs[-1].get("created_at") if runs else None,
        "to": runs[0].get("created_at") if runs else None,
        "agent_id": agent_filter,
    }
    recommendations = _recommendations(runs, sections, load)
    visuals = _visuals(runs, load, gates, sections)
    agents = []
    for meta in AGENTS:
        section = {k: v for k, v in sections[meta["id"]].items() if not k.startswith("_")}
        agents.append({**meta, **section, "speech": _speech(meta, section), "visual": visuals[meta["id"]]})
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "summary": summary,
        "overview": _overview(summary),
        "agents": agents,
        "recommendations": recommendations,
        "runs": [_row(r, gates.get(r.get("id"))) for r in runs],
        "method": "Análisis determinista sobre métricas, gates y trazas guardadas. No usa un modelo de lenguaje ni inventa datos faltantes.",
    }


def _short(run: dict) -> str:
    return str(run.get("name") or run.get("id", "")[:8])[:18]


def _visuals(runs: list[dict], load: list[dict], gates: dict[str, dict], sections: dict[str, dict]) -> dict[str, dict]:
    """Datos para la "pantalla compartida" de cada agente. Solo valores medidos; None si falta."""
    measured = [r for r in load if r.get("metrics")][:10][::-1]  # cronológico
    stress = {
        "kind": "bars",
        "title": "p95 y éxito por prueba",
        "unit": "ms",
        "target": P95_TARGET_MS,
        "items": [{"label": _short(r), "value": r["metrics"].get("p95_ms"), "success": r["metrics"].get("functional_success")} for r in measured],
    }
    by_variant: dict[str, list[float]] = {}
    for run in load:
        value = (run.get("metrics") or {}).get("functional_success")
        if value is not None and _chaos(run) != "none":
            by_variant.setdefault(_variant(run), []).append(value)
    chaos = {
        "kind": "bars",
        "title": "Éxito bajo fallas por variante",
        "unit": "%",
        "target": SUCCESS_TARGET * 100,
        "items": [{"label": k, "value": round(mean(v) * 100, 1), "count": len(v)} for k, v in sorted(by_variant.items())],
    }
    errors: Counter = Counter()
    for run in runs:
        errors.update((run.get("metrics") or {}).get("errors") or {})
    blackbox = {"kind": "ranking", "title": "Errores más frecuentes", "unit": "casos", "items": [{"label": k, "value": v} for k, v in errors.most_common(6)]}
    results = Counter(gates[r["id"]].get("result") for r in runs if r.get("id") in gates)
    failing = sections["gate"].get("failing_rules") or {}
    gate = {
        "kind": "verdict",
        "title": "Veredictos del gate",
        "items": [{"label": k, "value": results.get(k, 0)} for k in ("PASS", "FAIL", "INCONCLUSIVE")],
        "rules": [{"label": k, "value": v} for k, v in sorted(failing.items(), key=lambda item: -item[1])[:5]],
    }
    compare = {"kind": "pair", "title": "Base contra candidato", "items": []}
    pair = sections["compare"].get("pair")
    if pair:
        by_id = {r.get("id"): r for r in load}
        base, cand = by_id.get(pair[0]), by_id.get(pair[1])
        if base and cand:
            bm, cm = base["metrics"], cand["metrics"]
            compare["base"], compare["candidate"] = f"{_short(base)} ({_variant(base)})", f"{_short(cand)} ({_variant(cand)})"
            compare["items"] = [
                {"label": "Éxito funcional", "unit": "%", "base": _round(bm.get("functional_success"), 100), "candidate": _round(cm.get("functional_success"), 100), "higher_is_better": True},
                {"label": "p95", "unit": "ms", "base": _round(bm.get("p95_ms")), "candidate": _round(cm.get("p95_ms")), "higher_is_better": False},
                {"label": "Throughput", "unit": "tareas/s", "base": _round(bm.get("throughput_per_s")), "candidate": _round(cm.get("throughput_per_s")), "higher_is_better": True},
            ]
    return {"stress": stress, "chaos": chaos, "blackbox": blackbox, "gate": gate, "compare": compare}


def _round(value: float | None, factor: float = 1) -> float | None:
    return None if value is None else round(value * factor, 1)


def _overview(summary: dict) -> str:
    if not summary["runs_total"]:
        return "Todavía no hay ejecuciones terminadas. Corran el Demo Lab o una prueba de Z-Stress y vuelvan a la sala."
    parts = [
        f"Revisamos {_plural(summary['runs_total'], 'ejecución', 'ejecuciones')}: {summary['load_runs']} de carga y {summary['flow_runs']} de flujos web.",
    ]
    if summary["mean_success"] is not None:
        parts.append(f"El éxito funcional promedio fue {pct(summary['mean_success'])}.")
    if summary["gate"]:
        parts.append("Veredictos del gate: " + ", ".join(f"{k} {v}" for k, v in summary["gate"].items()) + ".")
    return " ".join(parts)


def _speech(meta: dict, section: dict) -> str:
    """Texto para leer en voz alta: presentación + titular + hasta dos hallazgos."""
    lines = [f"Soy {meta['name']}, me ocupo de {meta['role'].lower()}.", section["headline"]]
    extra = [f for f in section["findings"] if f != section["headline"]][:2]
    return " ".join(lines + extra)


def _row(run: dict, gate: dict | None) -> dict:
    metrics = run.get("metrics") or {}
    flow = (run.get("config") or {}).get("flow") or {}
    return {
        "id": run.get("id"),
        "name": run.get("name"),
        "agent_id": run.get("agent_id"),
        "mode": run.get("mode"),
        "status": run.get("status"),
        "created_at": run.get("created_at"),
        "success": metrics.get("functional_success"),
        "p95_ms": metrics.get("p95_ms"),
        "throughput": metrics.get("throughput_per_s"),
        "tasks": metrics.get("tasks_completed"),
        "chaos": _chaos(run) if run.get("mode") != "flow" else None,
        "flow_status": flow.get("status"),
        "gate": (gate or {}).get("result"),
    }


# ---------------------------------------------------------------- preguntas

TOPICS = [
    ("chaos", ["chaos", "falla", "fallas", "resilien", "inyect", "reintento", "500", "timeout", "robust"]),
    ("stress", ["latencia", "p95", "p50", "p99", "carga", "rendimiento", "throughput", "usuarios", "lento", "rapido", "velocidad", "concurren"]),
    ("gate", ["gate", "aprob", "aprueba", "pasa", "pasan", "politica", "regla", "produccion", "veredicto", "liberar", "acept"]),
    ("compare", ["compar", "mejor", "peor", "diferencia", "antes", "despues", "versus", " vs", "evolucion"]),
    ("blackbox", ["error", "errores", "traza", "por que", "causa", "fallo", "fallaron", "flujo", "paso", "diagnost"]),
]
RECO_WORDS = ["recomend", "recomiend", "sugier", "que hago", "que hacemos", "mejorar", "suger", "consejo", "siguiente paso", "accion"]
SUMMARY_WORDS = ["resumen", "como fue", "como salio", "explica", "ejecuciones", "que paso", "estado", "general"]


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def answer(question: str, briefing: dict) -> dict:
    """Elige qué agente responde según el tema y arma la respuesta con los datos del briefing."""
    q = _norm(question or "").strip()
    agents = {a["id"]: a for a in briefing["agents"]}
    if not q:
        return _reply("gate", agents, "No te escuché bien. Podés preguntar por latencia, fallas, errores, el gate o pedir recomendaciones.")
    run = _mentioned_run(q, briefing["runs"])
    if run is not None:
        return _reply("blackbox", agents, _explain_run(run))
    if any(word in q for word in RECO_WORDS):
        recs = briefing["recommendations"][:4]
        text = "Estas son nuestras recomendaciones: " + " ".join(f"{i + 1}. ({r['priority']}) {r['text']}" for i, r in enumerate(recs))
        return _reply("gate", agents, text, recs=recs)
    # La primera palabra de cada tema es la principal y vale doble ("compará el resiliente" es Compare, no Chaos).
    scores = {topic: sum((2 if i == 0 else 1) for i, word in enumerate(words) if word in q) for topic, words in TOPICS}
    topic, score = max(scores.items(), key=lambda item: item[1])
    if score == 0:
        if any(word in q for word in SUMMARY_WORDS):
            return _reply("stress", agents, briefing["overview"] + " " + " ".join(a["headline"] for a in briefing["agents"][1:3]))
        return _reply("gate", agents, briefing["overview"] + " Pregúntenme por latencia, fallas, errores, el gate, comparaciones o recomendaciones.")
    section = agents[topic]
    recs = [r for r in briefing["recommendations"] if r["agent"] == section["name"]][:2]
    text = section["headline"] + " " + " ".join(section["findings"][:3])
    if recs:
        text += " Mi recomendación: " + " ".join(r["text"] for r in recs)
    return _reply(topic, agents, text, recs=recs)


# Quién agrega algo después de cada agente (una conversación entre ellos, no un monólogo).
CHIME = {"chaos": "compare", "stress": "gate", "gate": "blackbox", "compare": "chaos", "blackbox": "chaos"}
CHIME_INTRO = {
    "compare": "Para ponerlo en números:",
    "gate": "Desde el gate:",
    "blackbox": "En las trazas se ve el motivo:",
    "chaos": "Y bajo fallas:",
}
FOLLOWUPS = {
    "stress": ["¿Qué prueba fue la más lenta?", "¿Aprueba el gate?", "¿Qué recomiendan?"],
    "chaos": ["Compará frágil contra resiliente", "¿Qué errores aparecieron?", "¿Qué recomiendan?"],
    "blackbox": ["¿Cómo resistió las fallas?", "¿Por qué falló el gate?", "¿Qué recomiendan?"],
    "gate": ["¿Qué reglas fallan?", "¿Cuál fue la latencia?", "¿Qué recomiendan?"],
    "compare": ["¿Cómo resistió las fallas?", "¿Aprueba el gate?", "¿Qué recomiendan?"],
}


def _reply(agent_id: str, agents: dict, text: str, recs: list | None = None) -> dict:
    agent = agents.get(agent_id) or AGENT_BY_ID[agent_id]
    reply = {"agent_id": agent_id, "agent": agent["name"], "text": text.strip(), "recommendations": recs or [], "followups": FOLLOWUPS.get(agent_id, []), "chime": None}
    other = agents.get(CHIME.get(agent_id, ""))
    if other and other.get("status") != "idle" and other.get("headline"):
        reply["chime"] = {"agent_id": other["id"], "agent": other["name"], "text": f"{CHIME_INTRO[other['id']]} {other['headline']}"}
    return reply


def _mentioned_run(q: str, rows: list[dict]) -> dict | None:
    for row in rows:
        rid = str(row.get("id") or "")
        name = _norm(str(row.get("name") or ""))
        if rid and rid[:8] in q:
            return row
        if len(name) >= 5 and re.search(rf"\b{re.escape(name)}\b", q):
            return row
    return None


def _explain_run(row: dict) -> str:
    if row.get("mode") == "flow":
        return f"La ejecución {row['name']} es un flujo web que terminó {row.get('flow_status') or row.get('status')}, con éxito por paso de {pct(row.get('success'))}."
    chaos = f" con chaos {row['chaos']}" if row.get("chaos") and row["chaos"] != "none" else " sin chaos"
    gate = f" El gate dio {row['gate']}." if row.get("gate") else " No tenía política asignada."
    return (
        f"La ejecución {row['name']} corrió {row.get('tasks') or 0} tareas{chaos}. "
        f"Éxito funcional {pct(row.get('success'))}, p95 {ms(row.get('p95_ms'))} y {_num(row.get('throughput'))} tareas por segundo.{gate}"
    )

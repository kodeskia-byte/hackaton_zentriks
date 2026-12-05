# PLAN — ZENTRIKS AI Reliability Infrastructure

Hackathon track 05. Producto ejecutable, no una propuesta.
Paleta visual tomada de zentriks.cl y zentriks.cl/conoce-robots
(fondo hielo, tinta navy, acento #1B17FF), en lugar de la paleta oscura del prompt maestro.

## Fase 1 — Esqueleto y servicios base
- Repositorio, configuración, SQLite, health.
- agent-demo y tools-demo con datos ficticios.
- Criterio: `GET /health` responde y ambos servicios arrancan en local.

## Fase 2 — Runner, escenarios y evaluación
- Registro de agentes y escenarios.
- Motor asyncio de concurrencia (fixed-count, steady, ramp-up, cancelación).
- Evaluador funcional (HTTP 200 con salida incorrecta cuenta como fallo).
- Criterio: un run local termina con muestras y métricas reales.

## Fase 3 — Chaos, trazas, gate y comparación
- Inyección reproducible en tools-demo.
- Spans, gate explicable y comparación de dos runs.
- Criterio: baseline frágil, chaos y recovery resiliente producen métricas distintas y medibles.

## Fase 4 — Landing y consola
- Landing, catálogo, docs y 404.
- AppShell, Demo Lab y detalle de run con métricas en vivo.
- Criterio: `/` no entra directo al dashboard; Demo Lab ejecuta el motor real.

## Fase 5 — Resto de la consola
- Agentes, escenarios, historial, BlackBox, Gate, Compare y ajustes.
- Criterio: cada ruta de `/app` renderiza estados vacíos, de carga o datos reales.

## Fase 6 — Cierre
- Tests P0, Docker Compose, README, limitaciones y guion de demo.
- Criterio: pytest en verde y smoke documentado con resultados reales.

## Fuera de alcance (roadmap)
Workers distribuidos, SSO multi-tenant, OTLP, billing, marketplace, certificación.
Modo LLM solo si existe `LLM_API_KEY`; si no, se muestra "LLM no configurado".

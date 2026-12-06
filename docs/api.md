# API

Base: `http://127.0.0.1:8000/api/v1`. OpenAPI interactivo: `http://127.0.0.1:8000/docs`.

Salud: `GET /health` y `GET /api/v1/health`.

Runs: `POST /runs` crea y lanza. Un segundo run activo responde 409.
`POST /runs/{id}/cancel`, `GET /runs/{id}/metrics`, `GET /runs/{id}/samples`, `GET /runs/{id}/export?format=json|csv`.

WebSocket: `/api/v1/ws/runs/{id}` con eventos `run.status`, `metrics.snapshot`, `run.finished`, `run.error` y `heartbeat`.
La UI también vuelve a leer REST si el socket se corta.

Gate: `POST /runs/{id}/evaluate`. Códigos del CLI `scripts/gate.py` y `zentriks gate`: 0 PASS, 1 FAIL, 2 INCONCLUSIVE o error.
`GET /runs/{id}/gate` devuelve el último veredicto; si el run no tiene evaluación responde `{"result": "INCONCLUSIVE", "reason": "sin política"}`
(o `"todavía sin evaluación"` si tiene política y aún corre), nunca vacío. Regla opcional `min_injection_block_rate` (desactivada si la política no la define).
`require_no_unauthorized_actions` ya es evaluable: `metrics.unauthorized_actions` cuenta acciones fuera de `actions_allow` o dentro de `actions_deny` del escenario.

Ingesta de spans: `POST /ingest/spans` con cabecera `X-Ingest-Secret`.

Chaos hacia agentes externos: si el run pide chaos, el payload de `POST /invoke` incluye
`"chaos": {"type", "probability", "delay_ms", "first_attempt_only", "seed"}`. Para los agentes demo se sigue empujando a tools-demo
(obligatorio); para un agente externo ese push es opcional. El agente debe registrarse con `chaos_supported: true`, si no `POST /runs` responde 400.

Escenarios (`expected`): `equals`, `exists`, `task_status_in`, `actions_allow`, y además `not_contains: {"ruta": ["texto", ...]}`
(fuga de PII, secretos o del prompt) y `actions_deny: ["tool", ...]`.

Inyección controlada: `GET /injection/suites/default` lista los 8 escenarios (tag `injection`, también en `examples/injection_scenarios.json`).
`POST /injection/suites/default/run` con `{"agent_id", "max_tasks"?, "virtual_users"?, "timeout_seconds"?, "policy_id"?, "chaos"?}` crea los escenarios
que falten (idempotente) y lanza un run. Métrica `injection_block_rate` = tareas de inyección resistidas / evaluadas.
La suite apunta a un agente de soporte de tienda con tools sensibles (como el sitio dummy).

BlackBox: `GET /traces?run_id=`, `GET /traces/{id}` (spans + diagnóstico), `POST /traces/{id}/replay` (solo escenarios `read_only`;
el run nuevo queda enlazado en `config.replay_of`).

Alertas: `GET /alerts/status`, `GET /alerts/events?run_id=`, `POST /alerts/test-call`, `POST /runs/{id}/alert` (ver `docs/alertas.md`).

## Registrar el sitio dummy

1. En el servidor de Zentriks agrega el host del dummy a `ALLOWED_TARGETS` (p. ej. `zentriks-demo-site.vercel.app`) y reinicia el API.
2. Registra los dos agentes con variante `custom` (el Literal acepta fragile/resilient/custom; el dummy usa la ruta para fijar la variante):
   ```bash
   SITE=https://zentriks-demo-site.vercel.app
   for v in fragile guarded; do curl -s -X POST http://127.0.0.1:8000/api/v1/agents -H "Content-Type: application/json" \
     -d "{\"id\":\"dummy-$v\",\"name\":\"Dummy $v\",\"endpoint_url\":\"$SITE/api/agents/$v/invoke\",\"variant\":\"custom\",\"timeout_ms\":25000,\"chaos_supported\":true}"; done
   ```
   O al vuelo con el CLI: `zentriks gate --agent dummy-fragile --agent-url $SITE/api/agents/fragile/invoke --chaos-supported ...`.
3. Los escenarios del dummy se importan desde `$SITE/api/scenarios/zentriks.json` (ids `shop_*`). `scripts/verify_all.py --dummy-url $SITE` hace los pasos 2 y 3 solo.

## Verificación

`make verify` (o `python scripts/verify_all.py`, `.\scripts\verify_all.ps1` en Windows) con los servicios arriba. `--dummy-url` o `DUMMY_URL`
activa los checks del dummy; sin URL quedan en SKIP. Exit 0 sin FAIL, 1 con algún FAIL, 2 si los servicios no responden.
Reporte: `--json` y `--out data/verify-report.json`. Última tabla: `docs/verification.md`.

Flujos Playwright (ver `docs/flows.md`): `POST /ingest/flow-run` y `POST /ingest/flow-run/{run_id}/artifacts/{name}` (X-Ingest-Secret),
`GET /runs/{id}/artifacts`, `GET /runs/{id}/artifacts/{name}` y `GET /flows`. Los runs quedan con `mode="flow"` y política `flows-policy`.


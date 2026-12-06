# API

Base: `http://127.0.0.1:8000/api/v1`. OpenAPI interactivo: `/api/docs` (y `/api/v1/openapi.json`); `/docs` redirige. Quedan bajo `/api`, así que también se ven detrás del nginx del frontend.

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

1. En el servidor de Zentral Agent agrega el host del dummy a `ALLOWED_TARGETS` (p. ej. `zentriks-demo-site.vercel.app`) y reinicia el API.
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

## API para integraciones

### Autenticación

`API_AUTH` (en `.env`) controla qué exige API key:

| Modo | GET | POST/PATCH/DELETE | Uso |
|---|---|---|---|
| `off` (default) | abierto | abierto, salvo que exista `ZENTRIKS_API_TOKEN` | demo local |
| `writes` | abierto | API key con scope `write` | intranet de confianza |
| `all` | API key `read` | API key `write` | despliegue compartido (OCI, intranet) |

La clave va en `Authorization: Bearer zk_…` o `X-API-Key: zk_…`. Scopes: `read` ⊂ `write` ⊂ `admin`; `/api-keys` exige `admin`
(salvo en `off`). `ZENTRIKS_API_TOKEN` sigue valiendo como clave admin legacy y sirve para crear la primera key. Sin key:
`/api/v1/health`, `/api/v1/ingest/*` (usan `X-Ingest-Secret`), `/api/v1/alerts/audio/*` y la documentación OpenAPI.
Rate limit: `API_RATE_LIMIT_PER_MIN` (60) por clave, en memoria. En modo `all` la consola pide la key en una pantalla y la guarda solo en el navegador.

- `POST /api-keys` `{name, scopes}` → devuelve `key` **una sola vez** (solo se guarda su hash SHA-256 con pepper).
- `GET /api-keys` (sin clave ni hash) · `DELETE /api-keys/{id}` (revoca).

### Datos (todas las listas: `limit`/`offset` → `{items, total, limit, offset}`)

| Endpoint | Filtros | Qué devuelve |
|---|---|---|
| `GET /runs` | `agent_id`, `status`, `mode`, `q`, `since`/`until` (o `from`/`to`, AAAA-MM-DD) | runs |
| `GET /runs/{id}/results` | `passed` | muestras con evaluación y `evaluation_reason` |
| `GET /runs/{id}/metrics`, `GET /runs/{id}/gate` | | métricas y último veredicto |
| `GET /gate/verdicts` | `agent_id`, `result`, `from`, `to` (ISO 8601) | veredictos con reglas fallidas |
| `GET /metrics/summary?window=7d` | `24h`, `7d`, `30d`… | por agente: runs, éxito medio, p95 medio, tasa de FAIL |
| `GET /runs/{id}/export?format=json\|csv` | | un run |
| `GET /export/runs?format=csv\|json` | `agent_id`, `status`, `from`, `to` | runs; CSV con cabecera estable |

En los CSV, las celdas que empiezan con `= + - @` se prefijan con `'` (anti CSV injection).

### Webhooks

`POST /webhooks` `{url, events}` con eventos `run.finished`, `gate.failed`, `gate.passed`, `alert.fired` → devuelve `secret`
**una sola vez**. `GET /webhooks`, `DELETE /webhooks/{id}`, `POST /webhooks/{id}/test`, `GET /webhooks/{id}/deliveries`.

Cada entrega: `POST` JSON `{event, run_id, agent_id, status, gate_result, metrics, at}` con cabecera
`X-Zentriks-Signature: sha256=<HMAC-SHA256 del cuerpo crudo con el secret>`. Verificación (Python):
`hmac.compare_digest("sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest(), header)` o
`zentriks_sdk.api.verify_signature(body, header, secret)`. Anti-SSRF: el destino debe estar en `WEBHOOK_ALLOWED_HOSTS`
(o en `ALLOWED_TARGETS` si esa lista está vacía) y no puede ser metadata ni link-local; sin redirecciones, timeout 5 s,
3 reintentos con backoff 1 s / 5 s / 15 s. Nunca bloquea el runner.

### Códigos de error

400 parámetro o destino inválido · 401 sin API key o inválida / secreto de ingesta inválido · 403 scope insuficiente u origen
no permitido · 404 no existe · 409 ya existe / run activo · 413 cuerpo demasiado grande · 422 validación · 429 rate limit.

### SDK y CLI

`zentriks_sdk.api.ZentriksAPI(base_url, api_key)`: `list_runs()`, `get_run()`, `run_results()`, `gate_verdicts()`,
`metrics_summary()`, `export_csv()`, `create_webhook()`, `create_key()` y `verify_signature()`. CLI: `zentriks runs list`,
`zentriks runs export <id> --format csv`, `zentriks keys create --name ci --scopes read` (usa `ZENTRIKS_API_KEY` o
`ZENTRIKS_API_TOKEN`). Ejemplos en `examples/integration/`.


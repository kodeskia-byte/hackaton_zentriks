# EXECUTION_LOG

Fecha de verificación: 2026-12-05. Modo de agente probado: determinista. No hubo llamada LLM. `LLM_API_KEY` está vacía y Ajustes muestra «LLM no configurado».

## Qué quedó implementado

Repositorio en `zentriks-ai/`: API FastAPI, runner de un solo proceso, agent-demo (frágil y resiliente), tools-demo con chaos reproducible, SDK local (`pip install -e ./sdk`, no está en PyPI), landing y consola React, Docker Compose, tests y docs.

La paleta de la interfaz sale de zentriks.cl y zentriks.cl/conoce-robots (`#F7FBFF`, `#06163B`, `#1B17FF`), no del tema oscuro del prompt. El símbolo de la consola es una Z geométrica temporal.

Rutas de producto: `/`, `/tools`, `/docs`, `/app` (resumen, agentes, escenarios, Z-Stress, Z-Chaos, ejecuciones, Z-BlackBox, Z-Gate, Z-Compare, Demo Lab, ajustes) y 404.

## Cómo se levantó

Stack local, sin Compose, porque los puertos de la demo ya estaban tomados por estos procesos:

- tools-demo en `127.0.0.1:8082`
- agent-demo en `127.0.0.1:8081`
- API en `127.0.0.1:8000` con SQLite en `data/zentriks.db`
- Vite en `127.0.0.1:5173`

`docker compose config` termina sin error. `docker compose up --build` no se ejecutó en esta sesión.

## Corrección de esta pasada

Uvicorn estaba instalado sin librería de WebSocket y respondía 404 al upgrade (`No supported WebSocket library detected`). Se fijó `websockets==13.1` en `backend/requirements.txt` y `backend/pyproject.toml`, y se reinició el API. El handshake devuelve `101 Switching Protocols`.

La consola armaba la URL como `ws//host` (sin los dos puntos del esquema). El navegador la resolvía como ruta relativa y el indicador se quedaba en «rest». Quedó `ws:` / `wss:`. Tras recargar, el detalle de run muestra «Medido · ws». Nginx del frontend ahora solo manda `Connection: upgrade` cuando el cliente pide upgrade.

## Tests

| Suite | Resultado |
| --- | --- |
| `backend` pytest | 9 passed in 9.57s |
| `tools-demo` pytest | 2 passed in 0.46s |
| `agent-demo` pytest | 4 passed in 0.11s |
| `sdk` pytest | 1 passed in 0.09s |
| frontend vitest | 2 passed |
| `npm run build` | ok. Aviso de chunk de 653 kB, sin fallo |

`scripts/smoke_test.py` salió 0. Run `3fbf3dc6-11e7-4947-acc9-d9a737d54934`, estado completed, 12/12 tareas, éxito funcional 1.0, p95 342.6 ms, pico de concurrencia 3, 12 muestras exportadas. El gate de ese run es FAIL: `min_evaluated_tasks` observó 12 y el umbral es 20. El script imprime el gate y sale 0 si el run terminó con muestras; el FAIL es el veredicto de la política, no un fallo de arranque.

`scripts/run_demo.py` salió 0:

| Paso | ID | Éxito funcional | p95 |
| --- | --- | --- | --- |
| baseline | `da2aa5f0-09bd-4fc3-9c06-6a94b301135e` | 1.0 | 64.9 ms |
| chaos | `28ef6097-da5b-4086-9b91-d1019e0143b0` | 0.4667 | 80.0 ms |
| recovery | `a835e039-ed8e-4fef-9763-f5571bb8be0a` | 1.0 | 264.6 ms |

La comparación que hace el script (baseline contra recovery) da delta de éxito 0.0 y avisa que el agente, la variante y el chaos no coinciden. Esos dos runs miden casos distintos: el baseline no inyecta fallos y el recovery usa el agente resiliente.

## Runs vistos en la consola

Misma receta de Demo Lab (30 tareas, semilla 42). Chaos: `http_500`, probabilidad 0.3, `first_attempt_only`.

| Paso | ID | Éxito funcional | p95 | Notas |
| --- | --- | --- | --- | --- |
| baseline | `aa0eaf8f-66e9-4f2f-80d2-bdce20704c76` | 1.0 | 73.8 ms | pico 3 |
| chaos | `6d7419ef-ab47-4a39-9506-ce711c19f5b5` | 0.4667 | 123.9 ms | pico 4, 16 `functional_assertion` |
| recovery | `d039e5b6-8765-4a77-9809-747f5cb17998` | 1.0 | 195.6 ms | agente resiliente, mismo chaos |

Traza `14af9000-5758-464e-bffc-dda38e38948b` (muestra 0 del chaos): span `get_order` en error `http_5xx`, con `chaos=http_500`. Z-Gate sobre el chaos, política `demo-policy`, resultado FAIL porque el éxito funcional 0.467 está bajo 0.95. Cobertura, p95 y reintentos pasan. Z-Compare de ese chaos contra el recovery muestra éxito funcional 0.4667 → 1, delta absoluto 0.5333 (114.3%).

También se abrieron Ajustes (versión 0.1.0, API/agent/tools ok) y la ruta inexistente `/no-existe`.

## Compose, 2026-12-05

`docker compose up --build -d` construyó y dejó sanos los cuatro servicios. El backend publica `127.0.0.1:8000` y el frontend `127.0.0.1:5173`. `CHAOS_PROXY_UPSTREAM` apunta a `http://tools-demo:8082` dentro de la red de Compose.

`GET /api/v1/health` respondió `ok` (database, agent_demo y tools_demo ok; `llm_configured` false). `GET /api/v1/alerts/status` respondió modo efectivo `mock`. El frontend nginx devolvió 200 y el proxy `/api/v1/health` también.

`scripts/smoke_test.py` contra ese stack salió 0. Run `c278c321-ee87-48fc-b36a-8bc5854991fb`, 12/12 tareas, éxito funcional 1.0, p95 292.8 ms, pico 3. El gate de la política demo es FAIL porque `min_evaluated_tasks` vio 12 y el umbral es 20.

Tests después de unir `develop`: backend 12, tools 2, agent 4, SDK 1.

## Sprint consola, 2026-12-05

Quedó en `SPRINT.md`. Se implementó el menú plegable, breadcrumbs, selector de agente, avisos locales y filtros de historial (estado, agente, modo, nombre y fechas `since`/`until`). Playwright `frontend/e2e/console.spec.ts` pasó en Chrome contra Vite en el puerto 5174. `PLAN.md` y `EXECUTION_LOG.md` en la raíz son enlaces a `docs/internal/`.

## Sprint claridad de vistas, 2026-12-05

Feedback: Resumen, Demo Lab, Ejecuciones y el resto no se entendían.

- Cada ruta de `/app` muestra un recuadro «Para qué sirve» y «Qué puedes hacer aquí», con copy en español llano (ES/EN en `frontend/src/i18n/dictionary.ts`).
- Los formularios llevan hint por campo. Los filtros del historial usan etiquetas legibles.
- Resumen incluye un mapa de la consola con enlace y una línea por pantalla.
- Vitest deja de recoger `e2e/` (`vitest.config.ts`). `frontend/test-results/` está en `.gitignore`.
- Frontend Docker reconstruido: `docker compose up --build -d frontend`. Consola en http://127.0.0.1:5173.

Tests de esta pasada: backend 13, tools 2, agent 4, SDK 1. `npx tsc --noEmit` ok. Vitest 2 passed tras excluir e2e. La descarga de Chromium para Playwright falló por timeout; el spec e2e no se re-ejecutó aquí.

## Pendiente

- Ninguna llamada a un proveedor LLM. Las alertas telefónicas quedan en mock.
- Chromium de Playwright no descargado (timeout). El paquete `@playwright/test` sí está en el frontend.

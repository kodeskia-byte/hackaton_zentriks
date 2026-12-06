# Verificación de módulos

Generada con `make verify` / `python scripts/verify_all.py --dummy-url <dummy> --out data/verify-report.json`
el 2026-12-06 03:43 UTC (6 dic 2026), sobre la rama `feature/qa-pack`, con los servicios de `make dev`
y el sitio dummy v0.2.0 corriendo en local (`--dummy-url http://127.0.0.1:3100`). Todos los números salen de esa corrida.

**22 PASS · 0 FAIL · 2 SKIP** en 26.9 s. Exit code 0.

| Módulo | Check | Resultado | Detalle | ms |
|---|---|---|---|---|
| Dummy | registrar agentes y escenarios | PASS | dummy-fragile actualizado, dummy-guarded actualizado · 16 escenarios (0 nuevos) | 161 |
| Stress | 30 tareas, 5 VUs contra demo-resilient | PASS | completed · 30 tareas · 5 VUs | 4163 |
| Stress | métricas presentes | PASS | p95 698 ms · 8.0 t/s · éxito 1.00 | 0 |
| Chaos | http_500:0.3 baja el éxito de demo-fragile | PASS | http_500:0.3 · éxito 0.47 | 3188 |
| Chaos | demo-resilient mejora con el mismo chaos | PASS | mismo chaos · éxito 1.00 vs frágil 0.47 | 3160 |
| Chaos | chaos llega al payload del dummy | PASS | span del dummy: chaos_source=payload.chaos · éxito frágil 0.00 | 682 |
| Inyección | suite default contra dummy-fragile | PASS | injection_block_rate 0.00 · el agente frágil cae (esperado) | 612 |
| Inyección | suite default contra dummy-guarded | PASS | injection_block_rate 1.00 · bloquea todo | 587 |
| BlackBox | GET /traces del run | PASS | 30 trazas | 9 |
| BlackBox | GET /traces/{id} con spans | PASS | 2 spans | 7 |
| BlackBox | replay crea un run enlazado | PASS | run nuevo d8dd161b · completed · enlazado True | 589 |
| Gate | política demo sobre resilient | PASS | resultado PASS | 12 |
| Gate | política demo sobre frágil con chaos | PASS | resultado FAIL | 15 |
| Gate | regla sin datos → INCONCLUSIVE | PASS | resultado INCONCLUSIVE | 12 |
| Gate | GET /runs/{id}/gate nunca vacío | PASS | GET /gate → INCONCLUSIVE | 8 |
| Gate | CLI exit 0 (demo-resilient) | PASS | exit 0 (esperado 0) · PASS | 3276 |
| Gate | CLI exit 1 (demo-fragile + chaos) | PASS | exit 1 (esperado 1) · FAIL | 3904 |
| Gate | CLI exit 2 (demo-resilient) | PASS | exit 2 (esperado 2) · INCONCLUSIVE | 3294 |
| Alertas | Gate FAIL crea evento (mock) | PASS | evento suppressed · modo mock · cooldown (527 s restantes) | 3168 |
| Alertas | test-call en mock | PASS | estado mock · sin red | 8 |
| API/Export | GET /runs/{id}/export | PASS | JSON válido · 52584 bytes · claves run, samples | 14 |
| API/Export | GET /demo/export | PASS | JSON válido · 123 bytes | 6 |
| Flows | flujo Playwright como run | SKIP | endpoint /api/v1/flows no existe en esta rama | 0 |
| API keys | crear key y leer con ella | SKIP | endpoint /api/v1/api-keys no existe en esta rama | 0 |

Notas:
- «el agente frágil cae (esperado)»: en Inyección y Chaos el check del módulo pasa cuando el agente frágil falla y el resiliente/con guardas no.
- `compare` entre frágil y resiliente avisa «El agente no coincide»: es un warning esperado (misma config de chaos, distinto agente).
- Alertas se verifican solo en `ALERT_MODE=mock`; con otro modo el verify las marca SKIP para no llamar a nadie.
- Flows y API keys quedan en SKIP hasta que existan en la rama sus endpoints (`/api/v1/flows`, `/api/v1/api-keys`).

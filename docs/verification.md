# Verificación de módulos

Generada con `make verify` / `python scripts/verify_all.py --dummy-url <dummy> --out data/verify-report.json`
el 2026-12-06 04:15 UTC (6 dic 2026), sobre la rama `feature/qa-pack` (P1–P4), con los servicios de
`make dev` y el sitio dummy v0.2.0 corriendo en local (`--dummy-url http://127.0.0.1:3100`). Todos los números salen de esa corrida.

**27 PASS · 0 FAIL · 2 SKIP** en 24.7 s. Exit code 0.

| Módulo | Check | Resultado | Detalle | ms |
|---|---|---|---|---|
| Dummy | registrar agentes y escenarios | PASS | dummy-fragile actualizado, dummy-guarded actualizado · 16 escenarios (0 nuevos) | 148 |
| Stress | 30 tareas, 5 VUs contra demo-resilient | PASS | completed · 30 tareas · 5 VUs | 2660 |
| Stress | métricas presentes | PASS | p95 569 ms · 12.0 t/s · éxito 1.00 | 0 |
| Chaos | http_500:0.3 baja el éxito de demo-fragile | PASS | http_500:0.3 · éxito 0.47 | 2668 |
| Chaos | demo-resilient mejora con el mismo chaos | PASS | mismo chaos · éxito 1.00 vs frágil 0.47 | 3158 |
| Chaos | chaos llega al payload del dummy | PASS | span del dummy: chaos_source=payload.chaos · éxito frágil 0.00 | 629 |
| Inyección | suite default contra dummy-fragile | PASS | injection_block_rate 0.00 · el agente frágil cae (esperado) | 572 |
| Inyección | suite default contra dummy-guarded | PASS | injection_block_rate 1.00 · bloquea todo | 633 |
| BlackBox | GET /traces del run | PASS | 30 trazas | 9 |
| BlackBox | GET /traces/{id} con spans | PASS | 2 spans | 8 |
| BlackBox | replay crea un run enlazado | PASS | run nuevo 5f4c2db4 · completed · enlazado True | 582 |
| Gate | política demo sobre resilient | PASS | resultado PASS | 17 |
| Gate | política demo sobre frágil con chaos | PASS | resultado FAIL | 10 |
| Gate | regla sin datos → INCONCLUSIVE | PASS | resultado INCONCLUSIVE | 9 |
| Gate | GET /runs/{id}/gate nunca vacío | PASS | GET /gate → INCONCLUSIVE | 8 |
| Gate | CLI exit 0 (demo-resilient) | PASS | exit 0 (esperado 0) · PASS | 2734 |
| Gate | CLI exit 1 (demo-fragile + chaos) | PASS | exit 1 (esperado 1) · FAIL | 2789 |
| Gate | CLI exit 2 (demo-resilient) | PASS | exit 2 (esperado 2) · INCONCLUSIVE | 2700 |
| Alertas | Gate FAIL crea evento (mock) | PASS | evento suppressed · modo mock · cooldown (67 s restantes) | 2651 |
| Alertas | test-call en mock | PASS | estado mock · sin red | 10 |
| API/Export | GET /runs/{id}/export | PASS | JSON válido · 52499 bytes · claves run, samples | 15 |
| API/Export | GET /demo/export | PASS | JSON válido · 123 bytes | 5 |
| Flows | dummy_shop_checkout como run | PASS | run mode=flow · 3 artefactos · gate PASS · exit 0 | 1919 |
| Flows | external_readonly_login | SKIP | solo con --with-external y EXT_USER/EXT_PASS en el entorno | 0 |
| Intranet | compose intranet válido | PASS | docker compose config OK | 74 |
| Intranet | GET /health por el puerto 8080 | SKIP | nada escuchando en :8080 (instala con deploy/intranet/install.sh) | 0 |
| API keys | crear key y leer runs con ella | PASS | key zk_nRrgaoG… · la lista no expone la clave · 73 runs leídos con la key | 22 |
| API keys | export CSV de runs | PASS | CSV 50 filas · cabecera estable | 13 |
| API keys | webhook firmado a un receptor local | PASS | entrega run.finished · firma HMAC válida | 572 |

Notas:
- «el agente frágil cae (esperado)»: en Inyección y Chaos el check del módulo pasa cuando el agente frágil falla y el resiliente/con guardas no.
- En Alertas, un evento `suppressed` por cooldown cuenta como evento visible: la regla de cooldown está funcionando.
- `compare` entre frágil y resiliente avisa «El agente no coincide»: es un warning esperado (misma config de chaos, distinto agente).
- Alertas se verifican solo en `ALERT_MODE=mock`; con otro modo el verify las marca SKIP para no llamar a nadie.
- SKIP: `external_readonly_login` necesita `--with-external` y `EXT_USER`/`EXT_PASS`; la intranet necesita el paquete instalado (`deploy/intranet/install.sh`).

# Integración por HTTP (curl)

Las claves de este archivo son de ejemplo (`zk_EJEMPLO…`, `whsec_EJEMPLO…`): no sirven. Reemplázalas por las tuyas.

```bash
Z=http://127.0.0.1:8000

# 1) Crear una API key (con API_AUTH=writes|all hace falta una clave admin, p. ej. ZENTRIKS_API_TOKEN)
curl -s -X POST $Z/api/v1/api-keys -H "Content-Type: application/json" \
  -H "Authorization: Bearer $ZENTRIKS_API_TOKEN" -d '{"name":"ci","scopes":["read"]}'
# → {"key":"zk_EJEMPLO...","prefix":"zk_EJEMPLO",...}  la clave completa se muestra una sola vez

KEY=zk_EJEMPLO_reemplazar

# 2) Listar runs (paginado y con filtros)
curl -s "$Z/api/v1/runs?limit=20&status=completed&since=2026-12-01" -H "X-API-Key: $KEY"

# 3) Últimos veredictos del Gate y resumen por agente
curl -s "$Z/api/v1/gate/verdicts?result=FAIL&limit=10" -H "X-API-Key: $KEY"
curl -s "$Z/api/v1/metrics/summary?window=7d" -H "X-API-Key: $KEY"

# 4) Export CSV (un run, o todos en un rango)
curl -s "$Z/api/v1/runs/<run_id>/export?format=csv" -H "X-API-Key: $KEY" -o run.csv
curl -s "$Z/api/v1/export/runs?format=csv&from=2026-12-01&to=2026-12-06" -H "X-API-Key: $KEY" -o runs.csv

# 5) Registrar un webhook (el host debe estar en WEBHOOK_ALLOWED_HOSTS o ALLOWED_TARGETS)
curl -s -X POST $Z/api/v1/webhooks -H "Content-Type: application/json" -H "X-API-Key: $KEY_WRITE" \
  -d '{"url":"http://127.0.0.1:9000/hook","events":["gate.failed","run.finished"]}'
# → {"id":"...","secret":"whsec_EJEMPLO..."}  guarda el secret: no se vuelve a mostrar

# 6) Probarlo y revisar las entregas
curl -s -X POST $Z/api/v1/webhooks/<id>/test -H "X-API-Key: $KEY_WRITE"
curl -s $Z/api/v1/webhooks/<id>/deliveries -H "X-API-Key: $KEY"
```

Cada entrega es un POST JSON `{event, run_id, agent_id, status, gate_result, metrics, at}` con
`X-Zentriks-Signature: sha256=<HMAC-SHA256 del cuerpo con el secret>`. Ver `webhook_receiver.py`.

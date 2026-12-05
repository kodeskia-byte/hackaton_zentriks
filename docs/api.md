# API

Base: `http://127.0.0.1:8000/api/v1`. OpenAPI interactivo: `http://127.0.0.1:8000/docs`.

Salud: `GET /health` y `GET /api/v1/health`.

Runs: `POST /runs` crea y lanza. Un segundo run activo responde 409.
`POST /runs/{id}/cancel`, `GET /runs/{id}/metrics`, `GET /runs/{id}/samples`, `GET /runs/{id}/export?format=json|csv`.

WebSocket: `/api/v1/ws/runs/{id}` con eventos `run.status`, `metrics.snapshot`, `run.finished`, `run.error` y `heartbeat`.
La UI también vuelve a leer REST si el socket se corta.

Gate: `POST /runs/{id}/evaluate`. Códigos del CLI `scripts/gate.py`: 0 PASS, 1 FAIL, 2 INCONCLUSIVE o error.

Ingesta de spans: `POST /ingest/spans` con cabecera `X-Ingest-Secret`.

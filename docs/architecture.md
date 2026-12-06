# Arquitectura

```text
navegador -> frontend (mismo origen /api)
frontend -> backend FastAPI
backend runner -> agent-demo POST /invoke
agent-demo -> tools-demo POST /tools/*
tools-demo aplica chaos por run_id
agent-demo -> backend POST /api/v1/ingest/spans (best effort)
```

Un solo proceso runner. SQLite con WAL guarda agentes, escenarios, runs, muestras, spans y gates.
Los percentiles usan interpolación lineal sobre la latencia monotónica de las tareas finalizadas.
Chaos decide con SHA-256 de `seed|scenario|task_index|tool|attempt`, no con un RNG global.

La variante frágil no reintenta. Si `get_order` falla en `order_status`, responde HTTP 200 con `status=processing`.
La variante resiliente hace hasta dos reintentos de lecturas y no fabrica un pedido correcto.

## Chaos-proxy para herramientas externas

```text
agente (ej. ElevenLabs) -> backend /api/v1/chaos-proxy/<run_id>/<ruta> -> CHAOS_PROXY_UPSTREAM/<ruta> (herramienta real)
```

El proxy lee `config["chaos"]` del run (404 si no existe o no está activo), decide con el mismo hash estable que tools-demo e inyecta http_500, http_429, latency, timeout o invalid_json. Cada llamada queda como span `tool` en BlackBox con `chaos_applied`.
El upstream debe estar en `ALLOWED_TARGETS`; no sigue redirects, corta cuerpos sobre 256 KB y espera 10 s como máximo.
Para ElevenLabs: crea un run con chaos y cambia la URL de cada webhook tool a `http://<host>:8000/api/v1/chaos-proxy/<run_id>/<ruta>`.
Headers opcionales para reproducibilidad: `X-Zentriks-Scenario-Id`, `X-Zentriks-Task-Index`, `X-Zentriks-Attempt`, `X-Zentriks-Trace-Id`. Sin ellos se usa el orden de llamada.
Si `ZENTRIKS_API_TOKEN` está activo, envía `Authorization: Bearer <token>` para Zentral Agent y el token de la herramienta en `X-Upstream-Authorization`.

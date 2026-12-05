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

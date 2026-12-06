# Zentral Agent AI Reliability Infrastructure

Prueba tus agentes antes de que fallen en producción. El motor local ejecuta tareas HTTP contra un agente de demostración, inyecta fallos solo en `tools-demo`, mide el resultado funcional y deja trazas, un gate explicable y una comparación entre ejecuciones.

La consola usa la paleta de [zentriks.cl](https://zentriks.cl) y [conoce-robots](https://zentriks.cl/conoce-robots): fondo `#F7FBFF`, tinta `#06163B`, acento `#1B17FF`. El símbolo geométrico de la consola es una marca temporal, no el logotipo corporativo. Las fuentes (Inter, Manrope, Space Grotesk) van empaquetadas con `@fontsource`, así que la demo no depende de una fuente remota.

No publiques este stack en internet. No hay login.

## Inicio rápido

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt -r agent-demo/requirements.txt -r tools-demo/requirements.txt -e ./sdk
cd frontend && npm ci && cd ..
make dev
```

`make dev` crea `.env` desde `.env.example` si no existe (con un `INGEST_SECRET` aleatorio), levanta tools-demo (8082), agent-demo (8081) y el API (8000) en segundo plano y el frontend en primer plano. Ctrl+C detiene todo; los logs quedan en `data/*.log`. Abre http://127.0.0.1:5173/app/demo y comprueba http://127.0.0.1:8000/api/v1/health.

En Windows (sin `make`), el equivalente es:

```powershell
.\scripts\dev.ps1
```

`-NoFrontend` deja solo los servicios en segundo plano y `-Stop` los detiene. La Terminal de flujos está en http://127.0.0.1:5173/app/terminal.

La **Sala de agentes** (http://127.0.0.1:5173/app/meeting) reúne a Z-Stress, Z-Chaos, Z-BlackBox, Z-Gate y Z-Compare: cada uno explica las últimas ejecuciones en voz alta, responde preguntas por micrófono o chat y el botón «Informe PDF» descarga el análisis completo con la transcripción. Los agentes hablan con voces de ElevenLabs (una distinta por agente) cuando `ELEVENLABS_API_KEY` está en `.env`; sin clave, o si ElevenLabs responde con error, la sala avisa y usa la voz del navegador. El reconocimiento de voz usa la Web Speech API (Chrome o Edge); el análisis es determinista y sale de las métricas, gates y trazas guardadas.

## Verificación y extensiones

- `make verify` recorre Stress, Chaos, inyección controlada, BlackBox, Gate (API y CLI), alertas mock, export, flujos y API keys, y deja la tabla en `docs/verification.md`.
- Flujos web con Playwright: [docs/flows.md](docs/flows.md). API para integraciones (API keys, webhooks, CSV): [docs/api.md](docs/api.md).
- Instalación en intranet sin internet: [deploy/intranet/README-INTRANET.md](deploy/intranet/README-INTRANET.md).

## Requisitos

- Python 3.12
- Node.js 20
- Docker Compose 2, solo si arrancas con contenedores

## Variables

```bash
cp .env.example .env
```

Cambia `INGEST_SECRET` (el placeholder `REEMPLAZAR_CON_VALOR_ALEATORIO`) por un valor aleatorio. Con `APP_ENV` distinto de `local`, el API no arranca si el secreto sigue en su valor por defecto. El mismo valor tiene que estar en el API y en agent-demo. `LLM_API_KEY` se deja vacía: sin clave el producto responde «LLM no configurado» y no simula un modelo. `ALLOWED_TARGETS` limita a dónde puede llamar el runner.

## Arranque local manual

Desde la raíz del repositorio, con el virtualenv ya creado:

```bash
.venv/bin/pip install -r backend/requirements.txt -r agent-demo/requirements.txt -r tools-demo/requirements.txt
.venv/bin/pip install -e ./sdk
cd frontend && npm ci && cd ..
```

El SDK no está en PyPI. Se instala desde `./sdk`.

Cuatro procesos, en este orden:

```bash
PYTHONPATH=tools-demo .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8082
PYTHONPATH=agent-demo DEMO_TOOLS_URL=http://127.0.0.1:8082 \
  INGEST_URL=http://127.0.0.1:8000/api/v1/ingest/spans \
  INGEST_SECRET=<tu INGEST_SECRET> \
  .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8081
PYTHONPATH=backend \
  DATABASE_URL=sqlite+aiosqlite:///$(pwd)/data/zentriks.db \
  ALLOWED_TARGETS=127.0.0.1,localhost \
  DEMO_AGENT_URL=http://127.0.0.1:8081/invoke \
  DEMO_TOOLS_URL=http://127.0.0.1:8082 \
  INGEST_SECRET=<tu INGEST_SECRET> \
  CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173 \
  .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
cd frontend && npm run dev
```

`backend/requirements.txt` incluye `websockets`. Sin esa librería Uvicorn responde 404 a `/api/v1/ws/runs/{id}` y la consola se queda en «rest».

## Arranque con Docker

Los contenedores hablan por nombre de servicio (`agent-demo`, `tools-demo`, `backend`), no por `localhost`.

```bash
cp .env.example .env
docker compose up --build -d
docker compose ps
python scripts/smoke_test.py
python scripts/run_demo.py
docker compose down
```

`docker compose config` valida el archivo. No levantes Compose si los puertos 5173 y 8000 ya están ocupados por el arranque local.

En Compose el frontend publica `127.0.0.1:5173` (nginx) y el API `127.0.0.1:8000`. Agent-demo y tools-demo no publican puertos al host.

## URLs

| Superficie | URL |
| --- | --- |
| Landing | http://127.0.0.1:5173/ |
| Consola | http://127.0.0.1:5173/app |
| Demo Lab | http://127.0.0.1:5173/app/demo |
| Salud del API | http://127.0.0.1:8000/api/v1/health |
| Agent-demo (solo local) | http://127.0.0.1:8081/health |
| Tools-demo (solo local) | http://127.0.0.1:8082/health |

## Comandos

```bash
make test
.venv/bin/python scripts/smoke_test.py
.venv/bin/python scripts/run_demo.py
.venv/bin/python scripts/gate.py --run-id <id> --policy examples/gate_policy.json
```

`scripts/gate.py` sale 0 si el gate es PASS, 1 si es FAIL y 2 si es INCONCLUSIVE o hay un error. No es una certificación.

## Límites

Un solo run activo (otro lanzamiento responde 409). Como máximo 20 usuarios virtuales, 1000 tareas y 180 segundos. Chaos solo dentro de tools-demo. El detalle está en [docs/limitations.md](docs/limitations.md). El guion de tres minutos está en [docs/demo-script.md](docs/demo-script.md).

## Si algo falla

- `GET /api/v1/health` en `degraded`: agent-demo o tools-demo no responde. Arranca esos dos antes que el API.
- 409 al crear un run: espera a que el run activo termine o cancélalo.
- La consola dice «rest» o «reconnecting»: confirma que el API tiene `websockets` instalado y que el proceso se reinició después de instalarlo.
- «LLM no configurado» en Ajustes es el estado esperado sin `LLM_API_KEY`.
- «Origin no permitido»: el origen del navegador tiene que estar en `CORS_ORIGINS`.

---

Hecho por Equipo Zentral Agent · Hack Infra Futuro 2026

# Zentral Agent en tu intranet (sin internet)

Paquete para instalar Zentral Agent en una red local con un solo comando. Funcionan Stress, Chaos, inyección controlada,
BlackBox, Gate y alertas en modo simulado usando los agentes demo incluidos; el LLM es opcional y puede ser un modelo
local compatible con OpenAI (por ejemplo Ollama).

## Requisitos

- Docker 24+ con Docker Compose v2 (`docker compose version`).
- 2 GB de RAM libres y ~1,5 GB de disco para las imágenes.
- Linux, macOS o Windows (PowerShell + Docker Desktop).

## Instalar

```bash
unzip zentriks-intranet-<versión>.zip && cd zentriks-intranet-<versión>
./install.sh                 # Windows: .\install.ps1
```

El instalador verifica el checksum, carga las imágenes (`docker load`), crea `.env` desde `.env.intranet.example` con un
`INGEST_SECRET` aleatorio (no lo imprime), agrega la IP de la máquina a `CORS_ORIGINS`, levanta los servicios y espera a
que respondan. Al final muestra la URL, por ejemplo `http://192.168.1.50:8080/app`. Puedes correrlo de nuevo sin riesgo.

Desde el repositorio (con internet) también funciona: `deploy/intranet/install.sh` construye las imágenes si no hay tar.

## Configuración (`.env`)

| Variable | Para qué |
|---|---|
| `ZENTRIKS_PORT` | Puerto de la consola en la LAN (default 8080). |
| `CORS_ORIGINS` / `PUBLIC_ORIGIN` | Direcciones desde las que se abre la consola. Acepta comodines: `http://*.local:8080`. Si el navegador muestra «Origin no permitido», agrega aquí su dirección. |
| `API_AUTH` | `off` (default), `writes` o `all`. En una red compartida usa `all` y crea la primera key con `ZENTRIKS_API_TOKEN`. |
| `ALLOWED_TARGETS` | Hosts que Zentral Agent puede probar. Agrega la IP:puerto de tus agentes internos. |
| `ALERT_MODE` | `mock` sin internet. Para avisar dentro de la LAN usa webhooks (`POST /api/v1/webhooks`, evento `alert.fired`). |
| `LLM_PROVIDER`, `LLM_BASE_URL`, `LLM_MODEL` | LLM opcional (ver abajo). |

Después de editar `.env`: `docker compose -f docker-compose.intranet.yml up -d`.

## LLM local (Ollama)

```bash
ollama serve &              # en la máquina anfitriona
ollama pull llama3.1
```

En `.env`: `LLM_PROVIDER=openai_compatible`, `LLM_BASE_URL=http://host.docker.internal:11434/v1`, `LLM_MODEL=llama3.1`,
`LLM_API_KEY=` (vacía). Los contenedores llegan al host por `host.docker.internal`.

## Probar un agente interno

1. Agrega su host a `ALLOWED_TARGETS` (p. ej. `ALLOWED_TARGETS=agent-demo:8081,tools-demo:8082,10.0.0.20:9000`) y reinicia.
2. En la consola: Avanzado → Agentes → nuevo, con la URL de su endpoint `/invoke` (contrato en `docs/api.md`).
3. Lanza un run desde Z-Stress o Z-Chaos y evalúalo con Z-Gate.

## Respaldo, actualización y desinstalación

- Respaldo de datos (SQLite y artefactos):
  `docker run --rm -v zentriks-intranet_zentriks-data:/data -v "$PWD":/backup alpine tar czf /backup/zentriks-data.tgz -C /data .`
- Actualizar: descomprime la versión nueva, copia tu `.env` y corre `./install.sh`. Los datos del volumen se conservan.
- Desinstalar: `./uninstall.sh` (conserva datos) o `./uninstall.sh --purge` (borra el volumen). En Windows: `.\uninstall.ps1 [-Purge]`.

## Qué funciona sin internet

| Funciona sin internet | Requiere internet |
|---|---|
| Consola, Demo Lab, Stress, Chaos, inyección controlada, BlackBox, Gate, Compare | Llamadas reales con Twilio o ElevenLabs (`ALERT_MODE` distinto de mock) |
| Agentes demo, chaos-proxy hacia herramientas internas | Construir las imágenes (`export-images.sh`) |
| Alertas en modo mock y webhooks dentro de la LAN | Probar agentes o sitios fuera de la red |
| LLM local compatible con OpenAI | LLM en la nube (OpenAI u otro proveedor) |
| API, API keys, export CSV, flujos Playwright contra sitios de la LAN (runner aparte) | Descargar Chromium para los flujos (`playwright install`) |

---

Equipo Zentral Agent · Hack Infra Futuro 2026

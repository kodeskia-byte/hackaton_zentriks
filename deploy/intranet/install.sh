#!/usr/bin/env bash
# Instala Zentriks en la intranet con un comando. Idempotente.
#   ./install.sh            usa images/zentriks-images.tar si existe (offline); si no, construye las imágenes (requiere el repo)
set -euo pipefail
cd "$(dirname "$0")"
COMPOSE_FILE=docker-compose.intranet.yml

fail() { echo "error: $*" >&2; exit 1; }
command -v docker >/dev/null 2>&1 || fail "Docker no está instalado (se requiere Docker 24+)."
docker compose version >/dev/null 2>&1 || fail "Falta Docker Compose v2 (docker compose)."
docker info >/dev/null 2>&1 || fail "El daemon de Docker no responde. Inícialo e intenta de nuevo."

# 1) Imágenes: offline desde el tar, o construidas desde el repo.
if [ -f images/zentriks-images.tar ]; then
  if [ -f images/SHA256SUMS ] && command -v sha256sum >/dev/null 2>&1; then
    (cd images && sha256sum -c SHA256SUMS) || fail "El checksum de images/zentriks-images.tar no coincide."
  fi
  echo "Cargando imágenes desde images/zentriks-images.tar…"
  docker load -i images/zentriks-images.tar
elif [ -f ../../backend/Dockerfile ]; then
  echo "No hay images/zentriks-images.tar: construyendo las imágenes desde el repo (requiere acceso a PyPI/npm)…"
  ./export-images.sh --build-only
else
  fail "No hay images/zentriks-images.tar ni código fuente para construir."
fi

# 2) .env: se crea una vez; INGEST_SECRET aleatorio si falta (nunca se imprime).
[ -f .env ] || cp .env.intranet.example .env
sed -i.bak 's/\r$//' .env && rm -f .env.bak
current_secret=$(grep -E '^INGEST_SECRET=' .env | cut -d= -f2- || true)
if [ -z "$current_secret" ] || [ "$current_secret" = "REEMPLAZAR_CON_VALOR_ALEATORIO" ]; then
  secret=$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')
  if grep -qE '^INGEST_SECRET=' .env; then
    sed -i.bak "s/^INGEST_SECRET=.*/INGEST_SECRET=${secret}/" .env && rm -f .env.bak
  else
    echo "INGEST_SECRET=${secret}" >> .env
  fi
  echo "INGEST_SECRET generado en .env."
fi

# 3) Puerto e IP LAN → CORS_ORIGINS.
port=$(grep -E '^ZENTRIKS_PORT=' .env | cut -d= -f2- || true); port=${port:-8080}
ip=""
if command -v hostname >/dev/null 2>&1 && hostname -I >/dev/null 2>&1; then ip=$(hostname -I | awk '{print $1}'); fi
if [ -z "$ip" ] && command -v ipconfig >/dev/null 2>&1; then ip=$(ipconfig getifaddr en0 2>/dev/null || true); fi
origins=$(grep -E '^CORS_ORIGINS=' .env | cut -d= -f2- || true)
for origin in "http://localhost:${port}" "http://127.0.0.1:${port}" ${ip:+"http://${ip}:${port}"}; do
  case ",${origins}," in *",${origin},"*) ;; *) origins="${origins:+${origins},}${origin}" ;; esac
done
if grep -qE '^CORS_ORIGINS=' .env; then
  sed -i.bak "s#^CORS_ORIGINS=.*#CORS_ORIGINS=${origins}#" .env && rm -f .env.bak
else
  echo "CORS_ORIGINS=${origins}" >> .env
fi

# 4) Levantar y esperar /health.
docker compose -f "$COMPOSE_FILE" --env-file .env up -d
echo -n "Esperando a Zentriks"
for _ in $(seq 1 60); do
  if curl -fsS "http://127.0.0.1:${port}/api/v1/health" >/dev/null 2>&1; then
    echo
    echo "Zentriks listo: http://${ip:-localhost}:${port}/app"
    echo "Salud del API: http://${ip:-localhost}:${port}/api/v1/health"
    exit 0
  fi
  echo -n "."; sleep 2
done
echo
fail "Zentriks no respondió en 120 s. Revisa: docker compose -f ${COMPOSE_FILE} logs --tail 50"

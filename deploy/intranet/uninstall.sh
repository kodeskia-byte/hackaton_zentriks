#!/usr/bin/env bash
# Detiene Zentriks. Conserva los datos (volumen zentriks-data) salvo con --purge.
set -euo pipefail
cd "$(dirname "$0")"
if [ "${1:-}" = "--purge" ]; then
  docker compose -f docker-compose.intranet.yml down -v
  echo "Zentriks detenido y datos borrados."
else
  docker compose -f docker-compose.intranet.yml down
  echo "Zentriks detenido. Los datos se conservan (usa --purge para borrarlos)."
fi

#!/usr/bin/env bash
set -euo pipefail

if [ $# -lt 1 ] || [ -z "${1:-}" ]; then
  echo "Usage: $0 <image-tag>" >&2
  exit 1
fi

NEW_TAG="$1"
APP_DIR="/opt/zentriks"
COMPOSE_FILE="$APP_DIR/docker-compose.prod.yml"
LAST_GOOD_FILE="$APP_DIR/.last_good_tag"
CURRENT_TAG_FILE="$APP_DIR/.current_tag"

cd "$APP_DIR"

if [ ! -f "$APP_DIR/.env" ]; then
  echo "ERROR: $APP_DIR/.env not found" >&2
  exit 1
fi

if [ ! -f "$COMPOSE_FILE" ]; then
  echo "ERROR: $COMPOSE_FILE not found" >&2
  exit 1
fi

if [ "${GHCR_LOGIN:-0}" = "1" ] && [ -n "${GHCR_USER:-}" ]; then
  docker login ghcr.io -u "$GHCR_USER" --password-stdin
  trap 'docker logout ghcr.io >/dev/null 2>&1 || true' EXIT
fi

PREV_TAG=""
if [ -f "$LAST_GOOD_FILE" ]; then
  PREV_TAG="$(tr -d '[:space:]' < "$LAST_GOOD_FILE")"
fi

echo "Deploying IMAGE_TAG=$NEW_TAG (previous healthy: ${PREV_TAG:-none})"

IMAGE_TAG="$NEW_TAG" docker compose -f "$COMPOSE_FILE" pull
IMAGE_TAG="$NEW_TAG" docker compose -f "$COMPOSE_FILE" up -d --remove-orphans

healthy=0
for _ in $(seq 1 45); do
  if curl -fsS http://127.0.0.1:8000/api/v1/health | grep -q '"status":"ok"'; then
    running_services="$(IMAGE_TAG="$NEW_TAG" docker compose -f "$COMPOSE_FILE" ps --status running --services)"
    if echo "$running_services" | grep -qx "frontend" && echo "$running_services" | grep -qx "caddy"; then
      healthy=1
      break
    fi
  fi
  sleep 2
done

if [ "$healthy" -ne 1 ]; then
  echo "ERROR: Health check failed for IMAGE_TAG=$NEW_TAG" >&2
  IMAGE_TAG="$NEW_TAG" docker compose -f "$COMPOSE_FILE" logs --tail=50 || true
  if [ -n "$PREV_TAG" ] && [ "$PREV_TAG" != "$NEW_TAG" ]; then
    echo "Rolling back to IMAGE_TAG=$PREV_TAG..." >&2
    IMAGE_TAG="$PREV_TAG" docker compose -f "$COMPOSE_FILE" up -d --remove-orphans || true
  fi
  exit 1
fi

printf '%s\n' "$NEW_TAG" > "$LAST_GOOD_FILE"
printf '%s\n' "$NEW_TAG" > "$CURRENT_TAG_FILE"

docker image prune -f --filter "until=24h" >/dev/null 2>&1 || true
IMAGE_TAG="$NEW_TAG" docker compose -f "$COMPOSE_FILE" ps
echo "Deploy succeeded: IMAGE_TAG=$NEW_TAG"

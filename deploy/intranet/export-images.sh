#!/usr/bin/env bash
# Construye las 4 imágenes y las exporta para instalar sin internet.
#   ./export-images.sh               → images/zentriks-images.tar + images/SHA256SUMS
#   ./export-images.sh --build-only  → solo construye (lo usa install.sh)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
VERSION="${ZENTRIKS_VERSION:-$(git -C "$ROOT" describe --tags --always 2>/dev/null || echo latest)}"
SERVICES=(backend agent-demo tools-demo frontend)
cd "$ROOT"
images=()
for svc in "${SERVICES[@]}"; do
  echo "Construyendo zentriks/${svc}:${VERSION}…"
  docker build -q -t "zentriks/${svc}:${VERSION}" -t "zentriks/${svc}:latest" -f "${svc}/Dockerfile" .
  images+=("zentriks/${svc}:${VERSION}" "zentriks/${svc}:latest")
done
[ "${1:-}" = "--build-only" ] && exit 0
mkdir -p "$HERE/images"
docker save -o "$HERE/images/zentriks-images.tar" "${images[@]}"
(cd "$HERE/images" && sha256sum zentriks-images.tar > SHA256SUMS)
echo "Listo: $HERE/images/zentriks-images.tar ($(du -h "$HERE/images/zentriks-images.tar" | cut -f1)) · versión ${VERSION}"

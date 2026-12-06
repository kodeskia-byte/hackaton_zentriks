#!/usr/bin/env bash
# Arma dist-intranet/zentriks-intranet-<version>.zip para copiar a una red sin internet.
# Corre antes ./export-images.sh para incluir las imágenes (si no, el zip sale sin ellas).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
VERSION="${ZENTRIKS_VERSION:-$(git -C "$ROOT" describe --tags --always 2>/dev/null || echo latest)}"
NAME="zentriks-intranet-${VERSION}"
OUT="$ROOT/dist-intranet/$NAME"
rm -rf "$OUT" && mkdir -p "$OUT"
cp "$HERE"/docker-compose.intranet.yml "$HERE"/.env.intranet.example "$HERE"/README-INTRANET.md "$OUT"/
cp "$HERE"/install.sh "$HERE"/uninstall.sh "$HERE"/install.ps1 "$HERE"/uninstall.ps1 "$OUT"/
if [ -f "$HERE/images/zentriks-images.tar" ]; then
  mkdir -p "$OUT/images" && cp "$HERE"/images/zentriks-images.tar "$HERE"/images/SHA256SUMS "$OUT/images/"
else
  echo "aviso: sin images/zentriks-images.tar (corre ./export-images.sh); el bundle no servirá offline." >&2
fi
cp -r "$ROOT/examples" "$ROOT/docs" "$OUT/"
chmod +x "$OUT"/*.sh
(cd "$ROOT/dist-intranet" && rm -f "$NAME.zip" && zip -qr "$NAME.zip" "$NAME" && sha256sum "$NAME.zip" > "$NAME.zip.sha256")
echo "Listo: dist-intranet/$NAME.zip"

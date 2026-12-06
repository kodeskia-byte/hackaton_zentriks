# Arma dist-intranet\zentriks-intranet-<version>.zip. Corre antes .\export-images.ps1 para incluir las imágenes.
$ErrorActionPreference = "Stop"
$here = $PSScriptRoot
$root = (Resolve-Path (Join-Path $here "..\..")).Path
$version = if ($env:ZENTRIKS_VERSION) { $env:ZENTRIKS_VERSION } else { (git -C $root describe --tags --always 2>$null) }
if (-not $version) { $version = "latest" }
$name = "zentriks-intranet-$version"
$out = Join-Path $root "dist-intranet\$name"
if (Test-Path $out) { Remove-Item -Recurse -Force $out }
New-Item -ItemType Directory -Force -Path $out | Out-Null
foreach ($f in @("docker-compose.intranet.yml", ".env.intranet.example", "README-INTRANET.md", "install.sh", "uninstall.sh", "install.ps1", "uninstall.ps1")) {
  Copy-Item (Join-Path $here $f) $out
}
if (Test-Path (Join-Path $here "images\zentriks-images.tar")) {
  New-Item -ItemType Directory -Force -Path (Join-Path $out "images") | Out-Null
  Copy-Item (Join-Path $here "images\zentriks-images.tar"), (Join-Path $here "images\SHA256SUMS") (Join-Path $out "images")
} else {
  Write-Warning "Sin images\zentriks-images.tar (corre .\export-images.ps1); el bundle no servirá offline."
}
Copy-Item -Recurse (Join-Path $root "examples"), (Join-Path $root "docs") $out
$zip = Join-Path $root "dist-intranet\$name.zip"
if (Test-Path $zip) { Remove-Item -Force $zip }
Compress-Archive -Path $out -DestinationPath $zip
$hash = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLower()
Set-Content -Path "$zip.sha256" -Value "$hash  $name.zip" -Encoding ascii
Write-Host "Listo: dist-intranet\$name.zip"

# Construye las 4 imágenes y las exporta para instalar sin internet.
#   .\export-images.ps1             -> images\zentriks-images.tar + images\SHA256SUMS
#   .\export-images.ps1 -BuildOnly  -> solo construye (lo usa install.ps1)
param([switch]$BuildOnly)
$ErrorActionPreference = "Stop"
$here = $PSScriptRoot
$root = (Resolve-Path (Join-Path $here "..\..")).Path
$version = if ($env:ZENTRIKS_VERSION) { $env:ZENTRIKS_VERSION } else { (git -C $root describe --tags --always 2>$null) }
if (-not $version) { $version = "latest" }
Push-Location $root
try {
  $images = @()
  foreach ($svc in @("backend", "agent-demo", "tools-demo", "frontend")) {
    Write-Host "Construyendo zentriks/${svc}:$version…"
    docker build -q -t "zentriks/${svc}:$version" -t "zentriks/${svc}:latest" -f "$svc/Dockerfile" .
    if ($LASTEXITCODE -ne 0) { throw "docker build falló para $svc" }
    $images += "zentriks/${svc}:$version", "zentriks/${svc}:latest"
  }
} finally { Pop-Location }
if ($BuildOnly) { exit 0 }
New-Item -ItemType Directory -Force -Path (Join-Path $here "images") | Out-Null
$tar = Join-Path $here "images\zentriks-images.tar"
docker save -o $tar @images
$hash = (Get-FileHash $tar -Algorithm SHA256).Hash.ToLower()
Set-Content -Path (Join-Path $here "images\SHA256SUMS") -Value "$hash  zentriks-images.tar" -Encoding ascii
Write-Host "Listo: $tar · versión $version"

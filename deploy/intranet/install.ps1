# Instala Zentriks en la intranet (Windows/PowerShell). Idempotente.
#   .\install.ps1     usa images\zentriks-images.tar si existe (offline); si no, construye desde el repo
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot
$ComposeFile = "docker-compose.intranet.yml"

function Fail($message) { Write-Error $message; exit 1 }
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { Fail "Docker no está instalado (se requiere Docker 24+)." }
docker compose version *> $null; if ($LASTEXITCODE -ne 0) { Fail "Falta Docker Compose v2 (docker compose)." }
docker info *> $null; if ($LASTEXITCODE -ne 0) { Fail "El daemon de Docker no responde. Inicia Docker Desktop." }

# 1) Imágenes
if (Test-Path "images\zentriks-images.tar") {
  if (Test-Path "images\SHA256SUMS") {
    $expected = ((Get-Content "images\SHA256SUMS" -Raw) -split '\s+')[0].ToLower()
    $actual = (Get-FileHash "images\zentriks-images.tar" -Algorithm SHA256).Hash.ToLower()
    if ($expected -ne $actual) { Fail "El checksum de images\zentriks-images.tar no coincide." }
  }
  Write-Host "Cargando imágenes desde images\zentriks-images.tar…"
  docker load -i "images\zentriks-images.tar"
} elseif (Test-Path "..\..\backend\Dockerfile") {
  Write-Host "No hay images\zentriks-images.tar: construyendo desde el repo (requiere acceso a PyPI/npm)…"
  & "$PSScriptRoot\export-images.ps1" -BuildOnly
} else {
  Fail "No hay images\zentriks-images.tar ni código fuente para construir."
}

# 2) .env con INGEST_SECRET aleatorio (nunca se imprime)
if (-not (Test-Path ".env")) { Copy-Item ".env.intranet.example" ".env" }
$lines = Get-Content ".env"
$secretLine = $lines | Where-Object { $_ -match '^INGEST_SECRET=' } | Select-Object -First 1
$secret = if ($secretLine) { ($secretLine -split '=', 2)[1].Trim() } else { "" }
if (-not $secret -or $secret -eq "REEMPLAZAR_CON_VALOR_ALEATORIO") {
  $bytes = New-Object byte[] 32
  [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
  $new = -join ($bytes | ForEach-Object { $_.ToString("x2") })
  if ($secretLine) { $lines = $lines | ForEach-Object { if ($_ -match '^INGEST_SECRET=') { "INGEST_SECRET=$new" } else { $_ } } }
  else { $lines += "INGEST_SECRET=$new" }
  Write-Host "INGEST_SECRET generado en .env."
}

# 3) Puerto e IP LAN -> CORS_ORIGINS
$portLine = $lines | Where-Object { $_ -match '^ZENTRIKS_PORT=' } | Select-Object -First 1
$port = if ($portLine) { ($portLine -split '=', 2)[1].Trim() } else { "8080" }
if (-not $port) { $port = "8080" }
$ip = $null
try {
  $ip = (Get-NetIPAddress -AddressFamily IPv4 -ErrorAction Stop |
    Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" -and $_.PrefixOrigin -ne "WellKnown" } |
    Select-Object -First 1).IPAddress
} catch { $ip = $null }
$originsLine = $lines | Where-Object { $_ -match '^CORS_ORIGINS=' } | Select-Object -First 1
$origins = if ($originsLine) { @((($originsLine -split '=', 2)[1]).Split(',') | Where-Object { $_ }) } else { @() }
foreach ($origin in @("http://localhost:$port", "http://127.0.0.1:$port") + $(if ($ip) { @("http://${ip}:$port") } else { @() })) {
  if ($origins -notcontains $origin) { $origins += $origin }
}
$joined = "CORS_ORIGINS=" + ($origins -join ',')
if ($originsLine) { $lines = $lines | ForEach-Object { if ($_ -match '^CORS_ORIGINS=') { $joined } else { $_ } } } else { $lines += $joined }
Set-Content -Path ".env" -Value $lines -Encoding ascii

# 4) Levantar y esperar /health
docker compose -f $ComposeFile --env-file .env up -d
if ($LASTEXITCODE -ne 0) { Fail "docker compose up falló." }
Write-Host -NoNewline "Esperando a Zentriks"
for ($i = 0; $i -lt 60; $i++) {
  try {
    Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 "http://127.0.0.1:$port/api/v1/health" | Out-Null
    $hostName = if ($ip) { $ip } else { "localhost" }
    Write-Host ""
    Write-Host "Zentriks listo: http://${hostName}:$port/app"
    exit 0
  } catch { Write-Host -NoNewline "."; Start-Sleep -Seconds 2 }
}
Fail "Zentriks no respondió en 120 s. Revisa: docker compose -f $ComposeFile logs --tail 50"

# Arranque local en Windows (equivalente a `make dev`).
#   .\scripts\dev.ps1              servicios + frontend (Ctrl+C detiene todo)
#   .\scripts\dev.ps1 -NoFrontend  solo tools-demo, agent-demo y API en segundo plano
#   .\scripts\dev.ps1 -Stop        detiene lo que quedó corriendo en 8000/8081/8082 y 5173
param([switch]$NoFrontend, [switch]$Stop)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "No existe .venv. Crealo con: python -m venv .venv ; .venv\Scripts\pip install -r backend\requirements.txt -r flows\requirements.txt" }

function Stop-Port([int]$port) {
    Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
        ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
}

# El frontend también: un Vite viejo en 5173 haría que el nuevo se mude de puerto y la API rechace sus POST.
$ports = @(8082, 8081, 8000)
if ($Stop -or -not $NoFrontend) { $ports += 5173 }
foreach ($port in $ports) { Stop-Port $port }
if ($Stop -or -not $NoFrontend) {
    # Vites de este proyecto que se mudaron a 5174, 5175... porque el 5173 estaba ocupado.
    $frontendDir = Join-Path $root "frontend"
    Get-CimInstance Win32_Process -Filter "Name='node.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -and $_.CommandLine.Contains($frontendDir) -and $_.CommandLine -match "vite" } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}
# Si un puerto sigue tomado, el health check lo respondería el proceso viejo y parecería que arrancó bien.
Start-Sleep -Milliseconds 500
foreach ($port in $ports) {
    $busy = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($busy) { throw "El puerto $port sigue ocupado por el proceso $($busy.OwningProcess). Cerralo (Stop-Process -Id $($busy.OwningProcess) -Force) y volvé a correr el script." }
}
Write-Host "Puertos $($ports -join "/") libres."
if ($Stop) { Write-Host "Servicios detenidos."; return }

if (-not (Test-Path ".env")) {
    $secret = & $python -c "import secrets; print(secrets.token_hex(32))"
    (Get-Content ".env.example") -replace "REEMPLAZAR_CON_VALOR_ALEATORIO", $secret | Set-Content ".env" -Encoding utf8
    Write-Host ".env creado desde .env.example con un INGEST_SECRET aleatorio"
}
foreach ($line in Get-Content ".env") {
    if ($line -match '^\s*#' -or $line -notmatch '=') { continue }
    $name, $value = $line -split '=', 2
    [Environment]::SetEnvironmentVariable($name.Trim(), $value.Trim(), "Process")
}
New-Item -ItemType Directory -Force data | Out-Null

function Start-Service([string]$name, [string]$dir, [int]$port, [hashtable]$extra = @{}) {
    $env:PYTHONPATH = Join-Path $root $dir
    foreach ($key in $extra.Keys) { [Environment]::SetEnvironmentVariable($key, $extra[$key], "Process") }
    $proc = Start-Process -FilePath $python -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", $port `
        -WorkingDirectory $root -RedirectStandardOutput "data\$name.log" -RedirectStandardError "data\$name.err.log" -WindowStyle Hidden -PassThru
    Set-Content "data\$name.pid" $proc.Id
    return $proc
}

$procs = @(
    (Start-Service "tools-demo" "tools-demo" 8082),
    (Start-Service "agent-demo" "agent-demo" 8081 @{ INGEST_URL = "http://127.0.0.1:8000/api/v1/ingest/spans" }),
    (Start-Service "backend" "backend" 8000)
)

$deadline = (Get-Date).AddSeconds(30)
do {
    Start-Sleep -Milliseconds 500
    try { $health = Invoke-RestMethod "http://127.0.0.1:8000/api/v1/health" -TimeoutSec 2 } catch { $health = $null }
} until (($health -and $health.status -eq "ok") -or (Get-Date) -gt $deadline)
if ($health) { Write-Host "API $($health.status) · agente $($health.agent_demo) · tools $($health.tools_demo)" }
else { Write-Warning "El API no respondió en 30 s. Revisá data\backend.err.log" }
Write-Host "Consola http://127.0.0.1:5173/app · Terminal http://127.0.0.1:5173/app/terminal"

if ($NoFrontend) { return }
try {
    Set-Location (Join-Path $root "frontend")
    npm run dev
} finally {
    Set-Location $root
    $procs | ForEach-Object { Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue }
}

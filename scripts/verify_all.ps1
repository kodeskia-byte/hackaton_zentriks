# Verificación de punta a punta en Windows. Requiere los servicios arriba (make dev).
# Uso: .\scripts\verify_all.ps1 [--dummy-url https://zentriks-demo-site.vercel.app] [--out data/verify-report.json]
$python = if (Test-Path ".venv\Scripts\python.exe") { ".venv\Scripts\python.exe" } else { "python" }
& $python scripts/verify_all.py @args
exit $LASTEXITCODE

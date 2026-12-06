# Corre un flujo Playwright en Windows: .\scripts\flows.ps1 dummy_shop_checkout [--base-url http://127.0.0.1:3000]
# Lee DUMMY_URL, INGEST_SECRET, ZENTRIKS_URL y EXT_* desde .env (sin imprimirlos).
param([Parameter(Position = 0)][string]$Flow = "dummy_shop_checkout", [Parameter(ValueFromRemainingArguments = $true)]$Rest)
if (Test-Path ".env") {
  Get-Content ".env" | Where-Object { $_ -match '^[A-Za-z_][A-Za-z0-9_]*=' } | ForEach-Object {
    $name, $value = $_ -split '=', 2
    [Environment]::SetEnvironmentVariable($name.Trim(), $value.Trim(), "Process")
  }
}
$env:PYTHONPATH = "flows"
$python = if (Test-Path ".venv\Scripts\python.exe") { ".venv\Scripts\python.exe" } else { "python" }
& $python -m zentriks_flows run "flows/definitions/$Flow.yaml" @Rest
exit $LASTEXITCODE

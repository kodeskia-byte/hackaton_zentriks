# Detiene Zentriks. Conserva los datos salvo con -Purge.
param([switch]$Purge)
Set-Location -Path $PSScriptRoot
if ($Purge) {
  docker compose -f docker-compose.intranet.yml down -v
  Write-Host "Zentriks detenido y datos borrados."
} else {
  docker compose -f docker-compose.intranet.yml down
  Write-Host "Zentriks detenido. Los datos se conservan (usa -Purge para borrarlos)."
}

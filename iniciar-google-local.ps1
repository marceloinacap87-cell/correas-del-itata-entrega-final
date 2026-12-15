param([switch]$ConGmail)
$ErrorActionPreference = 'Stop'
$backendGoogle = Join-Path $PSScriptRoot 'backend'
$pythonGoogle = Join-Path $backendGoogle '.venv\Scripts\python.exe'
$settingsGoogle = if ($ConGmail) { 'config.settings.gmail_local' } else { 'config.settings.google_local' }
Push-Location $backendGoogle
try {
    & $pythonGoogle manage.py preparar_demo "--settings=$settingsGoogle"
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo preparar la prueba local de Google.' }
    Write-Host 'Ingreso con Google: http://localhost:8000/ingresar/'
    & $pythonGoogle manage.py runserver localhost:8000 --noreload "--settings=$settingsGoogle"
} finally {
    Pop-Location
}

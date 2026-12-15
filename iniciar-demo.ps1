$ErrorActionPreference = 'Stop'
$backendDemo = Join-Path $PSScriptRoot 'backend'
$pythonDemo = Join-Path $backendDemo '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonDemo)) {
    throw 'Falta el entorno backend/.venv. Instala las dependencias antes de iniciar la demo.'
}
Push-Location $backendDemo
try {
    & $pythonDemo manage.py preparar_demo --settings=config.settings.demo
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo preparar la base de demostración.' }
    Write-Host 'Catálogo de prueba: http://127.0.0.1:8010/catalogo/'
    & $pythonDemo manage.py runserver 127.0.0.1:8010 --noreload --settings=config.settings.demo
} finally {
    Pop-Location
}

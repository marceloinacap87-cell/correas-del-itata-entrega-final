$ErrorActionPreference = 'Stop'
$nombrePrueba = 'codex-hu84-' + [guid]::NewGuid().ToString('N').Substring(0, 10)
$contenedorPrueba = $null
$urlAnterior = $env:DATABASE_URL
try {
    $contenedorPrueba = docker run --detach --pull=never --name $nombrePrueba --label codex.task=hu84 --memory=512m -e POSTGRES_HOST_AUTH_METHOD=trust -e POSTGRES_DB=hu84 -p 127.0.0.1::5432 postgres:17
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo crear PostgreSQL temporal.' }
    $contenedorPrueba = $contenedorPrueba.Trim()
    $puertoPrueba = docker inspect --format '{{(index (index .NetworkSettings.Ports "5432/tcp") 0).HostPort}}' $contenedorPrueba
    $listo = $false
    for ($intentoPrueba = 0; $intentoPrueba -lt 40; $intentoPrueba++) {
        docker exec $contenedorPrueba pg_isready -U postgres *> $null
        if ($LASTEXITCODE -eq 0) { $listo = $true; break }
        Start-Sleep -Milliseconds 300
    }
    if (-not $listo) { throw 'PostgreSQL temporal no estuvo disponible a tiempo.' }
    $env:DATABASE_URL = "postgres://postgres@127.0.0.1:$($puertoPrueba.Trim())/hu84"
    & .\.venv\Scripts\python.exe -m pytest tests/indicadores tests/compras tests/inventario tests/produccion/test_merma_reserva.py tests/tienda/test_topes_y_reserva.py tests/tienda/test_robustez_pago.py tests/notificaciones -q 2>&1 | Tee-Object -FilePath evidencia/hu84/pruebas_postgres.txt
    if ($LASTEXITCODE -ne 0) { throw 'Fallaron pruebas PostgreSQL; consultar evidencia.' }
}
finally {
    $env:DATABASE_URL = $urlAnterior
    if ($contenedorPrueba) {
        $etiquetaPrueba = docker inspect --format '{{index .Config.Labels "codex.task"}}' $contenedorPrueba
        if ($LASTEXITCODE -eq 0 -and $etiquetaPrueba.Trim() -eq 'hu84') {
            docker rm --force --volumes $contenedorPrueba | Out-Null
            Write-Output 'Contenedor temporal HU-84 eliminado; bases existentes intactas.'
        }
    }
}

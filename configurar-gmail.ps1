$ErrorActionPreference = 'Stop'
$archivoGmail = Join-Path $PSScriptRoot '.env.gmail.local'
Write-Host 'Introduce la contraseña de aplicación generada en Google para Talabartería Chillán.'
Write-Host 'La entrada está oculta y se guardará únicamente en .env.gmail.local, excluido de Git.'
$claveGmail = Read-Host 'Contraseña de aplicación (no la contraseña habitual)' -AsSecureString
$punteroGmail = [IntPtr]::Zero
try {
    $punteroGmail = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($claveGmail)
    $textoGmail = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($punteroGmail).Replace(' ', '')
    if ($textoGmail -notmatch '^[a-zA-Z0-9_-]{8,128}$') {
        throw 'La contraseña de aplicación tiene un formato inesperado; no se guardó.'
    }
    [IO.File]::WriteAllText($archivoGmail, "EMAIL_HOST_PASSWORD=$textoGmail`n", [Text.UTF8Encoding]::new($false))
    Write-Host 'Credencial guardada. Inicia la prueba con: ./iniciar-google-local.ps1 -ConGmail'
} finally {
    if ($punteroGmail -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($punteroGmail) }
    $textoGmail = $null
    if ($claveGmail) { $claveGmail.Dispose() }
}

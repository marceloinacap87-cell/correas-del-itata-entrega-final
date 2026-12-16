# Acceso de presentación en las demos

## Configuración vigente desde el 13-11-2026

Por autorización expresa del usuario, todas las cuentas de prueba de la demo local (7)
y del servidor (8) usan **la clave compartida de demostración (entregada al docente; variable CLAVE_PERFILES_DEMO)**. Se omiten los códigos por correo, la verificación de
correo y TOTP en estos entornos. El usuario autorizó explícitamente la omisión de TOTP
después del bloqueo inicial de la revisión automática. No se borran autenticadores.

`DEMO_ACCESO_DIRECTO=True` solo tiene efecto con `ES_DEMO_LOCAL` o
`ES_DESARROLLO_LOCAL`. Los perfiles demo, demo_servidor y dev desactivan también la
verificación de correo de allauth. HTTPS, cookies seguras del servidor, roles, permisos,
separación de accesos y límites de intentos se conservan. Producción habitual no recibe
la excepción. El correo transaccional y Google no se eliminan de la configuración.

Desde backend, normalizar las cuentas existentes de la base aislada:

```powershell
.\.venv\Scripts\python.exe manage.py configurar_accesos_demo --settings=config.settings.demo
```

`preparar_demo` lo ejecuta automáticamente. Solo admite la base SQLite separada de demo;
no cambia cuentas de la base habitual. Si la contraseña ya coincide conserva su hash.
Las cuentas inactivas no se reactivan. Las sesiones abiertas con una clave anterior
deberán volver a ingresar. No había servidor local activo al aplicar el cambio.

Validación: 85 pruebas locales de acceso y MFA, siete ingresos en la base local,
ocho ingresos por rol en el servidor sin correos y acceso del dueño por HTTPS público
a su panel privado. Servicios web, worker y beat activos. Los 1.218 pedidos remotos
se conservan. Respaldo final: `/var/backups/correas-itata/acceso-directo-1794621634967233510`.

## Configuración anterior, sustituida para las demos

Lo que sigue documenta el flujo de correo anterior, conservado para referencia.

En desarrollo local y en las demos local y del servidor, dueño y administración ingresan con contraseña y un código
de seis dígitos enviado a las dos bandejas de prueba autorizadas. Los operarios y
clientes conservan su acceso habitual. El código vence en cinco minutos y tres
intentos incorrectos cancelan el ingreso pendiente. El reenvío usa los límites de allauth.

El flujo usa LoginByCodeStage de allauth y sus registros de autenticación: no se
abre la sesión completa antes de confirmar el código. Las sesiones antiguas sin
confirmación por correo deben volver a ingresar. Las claves TOTP existentes se
conservan, pero no se solicitan mientras este modo de demo esté habilitado.

Configuración privada en el entorno de la demo:

```
DEMO_SEGUNDO_FACTOR_CORREO=true
DEMO_DESTINATARIOS_ACCESO=primer-correo,segundo-correo
```

El modo requiere ES_DEMO_LOCAL o ES_DESARROLLO_LOCAL; no modifica la autenticación de producción.
Ambas bandejas pueden completar el acceso de cualquiera de los perfiles internos
protegidos de esta demo. No usar esta distribución compartida en producción.

En local, `.env.acceso.local` contiene las dos variables indicadas. Se reutiliza
la contraseña de aplicación de `.env.gmail.local`, sin copiarla a código ni documentos.
`config.settings.dev`, `demo`, `google_local` y `gmail_local` usan este flujo cuando
la configuración privada está presente. Si se habilita sin destinatarios o sin
credenciales Gmail, la configuración falla con un mensaje explícito.
La demo mantiene su base SQLite aislada y los pagos simulados; el correo de acceso
es real. Iniciar con `iniciar-demo.ps1` o `iniciar-google-local.ps1 -ConGmail`.

Pruebas: `tests/cuentas/test_codigo_correo_demo.py`, junto con accesos separados,
seguridad de ingreso y activación MFA. Los tests usan correo en memoria.

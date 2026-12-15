# HU-80 Protección de datos y servicios Google

Estado al 11-11-2026: controles técnicos locales construidos; aprobación empresarial y jurídica pendiente. No se certifica cumplimiento integral. La base normal y los servicios publicados no se modificaron. La demo tiene una política identificada como ejemplo; producción no admite esa política.

## Uso local

Reiniciar con `iniciar-google-local.ps1` o `iniciar-google-local.ps1 -ConGmail`. El script prepara y migra exclusivamente `backend/datos_demo/catalogo.sqlite3`. Desde CMD se puede invocar con `powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\iniciar-google-local.ps1" -ConGmail`; el permiso de ejecución solo afecta a ese proceso.

- Cliente: **Mi cuenta → Mis datos y derechos**, `/mi-cuenta/privacidad/`.
- Dueño: **Configuración → Privacidad y derechos**, `/gestion-privacidad/`. Conserva el segundo factor existente.
- Inventarios e incidentes: administración Django → Privacidad y derechos. Requiere cuenta del dueño con acceso administrativo; el módulo no se habilita a otros roles.
- Política e historial: `/privacidad/` y `/privacidad/version/<version>/`.

Las cuentas anteriores no reciben aceptaciones ficticias. Se muestra que no consta versión y se ofrece revisar la vigente. Publicar una versión añade evidencia; editar el borrador de la configuración del sitio no cambia una versión publicada. La navegación pública permanece disponible.

## Matriz de implementación y evidencia

| Criterio | Control local | Evidencia / límite |
|---|---|---|
| CA-80.1 Información | `Politica`, publicación exclusiva del dueño, historial público, enlace de contacto alternativo | Texto demo marcado; texto real y datos empresariales pendientes |
| CA-80.2 Aceptación | `Aceptacion`, token firmado con ID y huella de versión, validación de cambio durante el registro, aviso de versión pendiente | Correo y Google comprobados; no se crean consentimientos opcionales inexistentes |
| CA-80.3 Derechos | `Solicitud`, todos los tipos definidos, comprobante UUID, titular fijado por servidor, bandeja del dueño, plazo explícito, verificación, respuesta, historial y control de edición concurrente | No existe un plazo legal inventado: configurar regla aplicable o fijar cada vencimiento; canal alternativo por correo |
| CA-80.4 Entrega | Exportación JSON por lista positiva; enlace ligado al titular, diez minutos y un uso; autenticación reciente; respuestas no cacheables | Exportación de cuenta, no reemplaza portabilidad/acceso exhaustivos; otros datos se entregan después de revisión de titularidad |
| CA-80.5 Cierre | Confirmación, bloqueo con pedidos pendientes, desactivación, seudonimización de nombre/correo de cuenta, invalidación de sesiones, retirada de Google y enlaces | No elimina pedidos, pagos, documentos, solicitudes ni evidencia; conservación pendiente de reglas aprobadas |
| CA-80.6 Google | Permisos de identidad existentes; sin tokens; minimización de extra_data; desconexión exige contraseña y correo verificado; guardia adicional para cuentas Google sin contraseña | Revisar o retirar permisos en Google es una acción del titular; la desconexión local no afirma revocar permisos remotamente |
| CA-80.7 Operación | `Proveedor`, `Tratamiento`, `Incidente`, validaciones de aprobación/cierre, registro de cambios del dueño; simulación y limpieza de enlaces vencidos | Inventario y contratos reales pendientes; no se ejecuta borrado comercial ni limpieza general sin reglas aprobadas |
| CA-80.8 Evidencia | `tests/cuentas/test_privacidad.py`, registro Google versionado en `test_registro_clientes.py`, controles de tipos, migraciones y pruebas generales | Suite local completa: 1105 aprobadas, 26 omitidas, 12 E2E excluidas; cobertura 92,63 %. Después se ampliaron y ejecutaron las pruebas específicas: 22 aprobadas; cobertura acumulada 93,50 %. PostgreSQL, PDF y verificación de producción pendientes |

La inmutabilidad se protege en el ORM para todas las bases. PostgreSQL incorpora triggers contra UPDATE/DELETE en política, aceptación, evento y cierre; no se verificaron sobre PostgreSQL en esta ejecución. En SQLite no se debe conceder acceso directo al archivo. Los privilegios de base y la protección de los respaldos siguen siendo controles operativos.

## Procedimiento de derechos

1. Recibir por el centro de privacidad o correo. Si llega por correo, acordar un canal seguro y registrar la referencia en «Registrar solicitud recibida por otro canal» de la bandeja; no pedir contraseñas ni copias de identidad indiscriminadas. El centro autenticado cubre al titular de la cuenta; representación, datos compartidos y solicitudes externas requieren comprobación adicional. No se vincula una solicitud externa automáticamente por coincidencia de correo.
2. Identificar tratamiento, derecho, norma y plazo aplicable. Definir vencimiento y responsable en la bandeja. La falta de configuración se muestra como pendiente, nunca como cumplimiento de plazo.
3. Verificar identidad y legitimación proporcionalmente. No resolver definitivamente sin registrar esa verificación.
4. Ejecutar las operaciones pertinentes mediante los servicios existentes, revisar documentos retenidos y excluir datos de terceros. Una respuesta escrita por sí sola no rectifica ni suprime información.
5. Entregar por sesión autenticada o canal seguro acordado, registrar respuesta fundada y conservar evidencia mínima. Registrar denegaciones/excepciones con fundamento. La respuesta del centro solo puede verla su titular y el dueño.

## Conservación, limpieza y restauración

Registrar por tratamiento categorías, ubicación, fundamento, responsable, plazo y excepciones, limpieza, tratamiento de respaldos y referencia de aprobación. El modelo rechaza aprobar registros incompletos. No se presupone que todas las categorías tengan el mismo plazo ni que cerrar la cuenta elimine los documentos tributarios.

Comandos desde backend, con el perfil local elegido:

```cmd
.venv\Scripts\python.exe manage.py comprobar_privacidad --settings=config.settings.google_local
.venv\Scripts\python.exe manage.py limpiar_privacidad --settings=config.settings.google_local
.venv\Scripts\python.exe manage.py limpiar_privacidad --aplicar --settings=config.settings.google_local
```

La limpieza implementada solo retira enlaces de exportación vencidos: es idempotente y no persiste archivos JSON. El cierre limpia identidad y accesos de la cuenta inmediatamente tras la confirmación; conserva una huella HMAC del correo para evitar reapertura automática y evidencias relacionadas. Esa huella es dato seudonimizado, no anonimización irreversible; su conservación y las claves criptográficas deben incluirse en el inventario. No se elimina automáticamente información comercial mientras no exista regla aprobada.

Antes de restaurar: aislar el respaldo, verificar integridad y permisos, identificar cierres y supresiones posteriores al respaldo en el registro operativo protegido, reaplicar restricciones antes de abrir el acceso y probar que no reaparecen enlaces o cuentas cerradas. La empresa debe definir ubicación y protección del registro fuera del respaldo restaurado y comprobar el procedimiento con su infraestructura. No se declara validada una restauración productiva.

## Proveedores e incidentes

Inventariar Google Sign-In y SMTP Gmail por separado, hosting, base/respaldos, pagos, documentos y despacho. Registrar categorías, países conocidos, contrato, garantías, revisión de transferencias y pendientes; no inventar ubicaciones ni marcar evaluaciones como aprobadas sin respaldo.

Ante un posible incidente: registrar detección y responsable; contener y preservar evidencia sin copiar secretos; identificar categorías/alcance; evaluar riesgo; decidir y fundamentar si corresponde notificar a autoridad y/o titulares y en qué plazos; realizar y registrar las comunicaciones autorizadas; recuperar y revisar medidas. El registro impide cerrar sin evaluación, contención, decisión y evidencia. Por defecto un registro es simulacro para evitar confundir ejercicios con hechos reales.

Ejercicio local propuesto: enlace de exportación reenviado a otra cuenta. La prueba automática confirma que la otra cuenta no descarga los datos y que el enlace vence y no se reutiliza. El responsable debe ensayar además detección, escalamiento, decisión y comunicación; ninguna prueba envía avisos reales automáticamente.

## Decisiones pendientes para cerrar HU-80

- Aprobar texto definitivo y fundamentos por tratamiento, responsables y canal alternativo.
- Definir y aprobar plazos, excepciones, supresión de datos comerciales y retención de evidencia.
- Completar inventario, contratos y transferencias, almacenamiento seguro y ejercicio operativo.
- Publicar la URL de política en Google y comprobar requisitos de apertura pública; continúa el modo de prueba.
- Validar jurídicamente y verificar normativa vigente antes de publicar. No considerar una propuesta de postergación como ley publicada.

Fuentes para la revisión: [Ley 19.628](https://www.bcn.cl/leychile/navegar?idNorma=141599), [Ley 21.719](https://www.bcn.cl/leychile/navegar?i=1209272), [política de datos de Google](https://developers.google.com/terms/api-services-user-data-policy), [políticas OAuth](https://developers.google.com/identity/protocols/oauth2/policies).


## Complemento construido: edad, deudas, avisos y restauración

Detalle de la revisión: `docs/ACTUALIZACION_HU80_2026-11-11.md`. Los modelos agregados son `Usuario.mayoria_edad_declarada_en`, `AvisoCierre` y `BloqueoRestauracion`; migraciones cuentas/0006 y privacidad/0007. No rellenan evidencia histórica ni eliminan documentos comerciales.

La declaración de 18 años o más es obligatoria para registro correo/Google y nuevas solicitudes mayoristas. El servicio de cierre consulta el saldo de cobranza incluso para pedidos entregados. La bandeja de avisos se crea atómicamente con el cierre, se procesa después del commit y borra su destinatario tras el envío confirmado. Consultar pendientes con `comprobar_privacidad`; `reenviar_avisos_cierre` solo lista, mientras `--aplicar` sí envía mediante el perfil activo. En producción debe programarse su procesamiento y monitoreo. No hay garantía de entrega exactamente una vez ante caída posterior al envío SMTP; los reintentos pueden duplicar el aviso.

### Procedimiento de restauración (operador autorizado, sin tráfico público)

1. Configurar `PRIVACIDAD_RESTAURACION_CLAVE` independiente y secreta, de al menos 32 caracteres, y `PRIVACIDAD_RESTAURACION_ENTORNO` estable y exclusivo de ese entorno. Conservar de forma segura las claves necesarias para verificar HMAC y firmas; no rotarlas sin un plan de compatibilidad. Los perfiles locales no deben compartir el identificador ni la clave de producción.
2. En la base vigente exportar con `python manage.py reconciliar_privacidad RUTA_NUEVA --exportar --settings=PERFIL`. No sobrescribe archivos. Custodiar el archivo fuera de la base y fuera del conjunto de respaldos restaurables, con cifrado y permisos restringidos. Contiene huellas seudonimizadas, no datos anónimos; la firma no cifra el contenido.
3. Mantener exportaciones posteriores a cada cierre o procedimiento equivalente que garantice cobertura. Registrar fecha, cantidad y evidencia de custodia. El comando por sí solo no programa ni garantiza esa actualización. Una exportación firmada antigua puede ser válida criptográficamente y estar incompleta.
4. Restaurar en un entorno aislado. Aplicar migraciones; comprobar la última exportación íntegra y completa contra el registro operativo independiente. Ejecutar `python manage.py reconciliar_privacidad RUTA --settings=PERFIL`: simula sin cambios, muestra solo cantidades y rechaza firma, versión, entorno o clave HMAC incompatibles.
5. Revisar resultados y ejecutar el mismo comando con `--aplicar`. La conciliación conserva huellas de cuentas ausentes, reaplica cierres por correo o Google, revoca identidades, tokens y descargas y aumenta la versión de sesión. No envía avisos nuevos por cierres restaurados ni borra pedidos o pagos. Si coincide una cuenta interna se detiene toda la transacción para revisión.
6. Repetir la simulación: no deben quedar cuentas coincidentes. Comprobar bloqueo de registro y sesiones en un simulacro con cuentas sintéticas, preservar evidencia y aprobar la reapertura. La conciliación de otros derechos (rectificación, bloqueo temporal o supresión de archivos externos) requiere procedimiento específico; este comando cubre cierres de cuenta.

Pruebas: `tests/cuentas/test_privacidad_complementos.py` (nueve pruebas) y suite general de 1.119 aprobadas, 26 omitidas y 12 excluidas. No se enviaron correos reales. Pendientes: custodia y programación reales, límite de conservación para avisos SMTP fallidos, simulacro operativo, PostgreSQL, aprobación empresarial y jurídica. Los reintentos mantienen el correo mientras el aviso permanezca pendiente; se requiere resolver los fallos y aprobar un plazo para esa cola.

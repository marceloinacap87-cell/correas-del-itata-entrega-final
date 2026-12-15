# Centro de notificaciones por perfil

## Uso

El centro está en `/notificaciones/`, con una campana visible después de ingresar. Cada cuenta recibe los avisos permitidos por su rol y su relación con el pedido, lote o solicitud. El dueño dispone además de historial operativo y configuración; los clientes no acceden a las alertas internas.

La campana distingue avisos no leídos de problemas urgentes. La bandeja filtra por fecha, área, prioridad, lectura y atención pendiente. Leer o archivar solo cambia la recepción personal; una alerta abierta sigue pendiente. «Tomar atención» registra responsable y motivo. «Resolver» exige versión vigente, permiso, motivo y una comprobación del estado de negocio cuando ese estado puede verificarse automáticamente.

Los faltantes no se resuelven al aprobar una compra. La alerta de abastecimiento y los saldos deben dejar de indicar el problema. Mermas, diferencias de recepción y conflictos admiten revisión humana fundamentada; esta no borra el hecho ni modifica por sí sola stock, pagos o producción. El sistema conserva episodios de reapertura y rechaza acciones desactualizadas.

## Eventos integrados

| Fuente | Avisos y alcance |
|---|---|
| Registro/solicitud de pedido y checkout | Confirmación de registro para cuentas vinculadas; revisión interna si corresponde |
| Aprobación, confirmación y cancelación | Cambios de estado del pedido para cuentas autorizadas |
| Webpay y pagos manuales | Validación, rechazo y conciliación; nunca incluye token, monto, contacto ni texto libre del proveedor |
| Inventario | Movimientos aplicados y ajustes por aprobar para personal autorizado |
| Compras | Aprobación, emisión, recepción y diferencias; aprobar no equivale a recibir |
| Abastecimiento | Riesgo y faltante por material, agrupado por episodio; lotes con material pendiente para operarios asignados |
| Producción | Orden/lotes disponibles, avances agrupados por lote y día, defectos/mermas |
| Sincronización | Conflictos para responsables internos y el operario del evento |
| Despachos y mayoristas | Estados comunicables del pedido; revisión mayorista restringida al dueño y resultado para su titular |

Los mensajes provienen de una lista positiva; no se replica la bitácora ni el texto libre de una excepción. Los permisos se comprueban al distribuir y de nuevo al consultar. Los destinatarios conservan su rol al publicarse el hecho; un cambio de rol revoca las recepciones de ese rol anterior. Para compras de tienda la propiedad es por cuenta, no por coincidencia de correo ni por compartir un cliente.

## Prioridad y actualización

Rojo significa acción urgente; ámbar, revisar; azul, información; verde, completado. Cada nivel incluye texto e icono. Un faltante actual es urgente. La merma no es crítica por defecto: el dueño puede configurar un umbral en `/notificaciones/configurar/`. También puede acordar un plazo de escalamiento. Sin ese plazo no se supone un compromiso de atención automática.

El contador consulta un endpoint privado sin caché, inicialmente cada 30 segundos, y respeta el intervalo configurado (10–300 segundos). Las páginas de negocio no agregan consultas de conteo al renderizar. La bandeja se actualiza al navegar o recargar; el contador no sustituye la revisión del detalle. Sin conexión se conserva la última información y se advierte su antigüedad. No se persiste contenido de notificaciones en IndexedDB ni se habilitan correo, SMS, WhatsApp o push.

El parámetro de conservación registra el acuerdo pendiente de operación; no ejecuta borrados ni cambia las obligaciones de la bitácora. Los valores de merma, escalamiento y conservación comienzan vacíos. Su definición empresarial y la prueba física de tablet permanecen separadas del desarrollo local.

## Entrega durable y recuperación

`EventoNotificacion` se guarda dentro de la transacción de negocio. Después de confirmar se intenta distribuir. Un error de distribución conserva el evento pendiente para reintento; un rollback no publica nada. La clave del hecho y la recepción por aviso/cuenta/rol evitan duplicados. Los bloqueos serializan la distribución y la atención; la secuencia del último evento evita que una confirmación tardía revierta un estado más reciente.

La bitácora de acciones críticas sigue siendo independiente del estado de lectura. Los problemas compartidos se representan en `Aviso`, y `Recepcion` conserva lectura/archivo por cuenta. `Seguimiento` registra atención, motivo e idempotencia. Los procesos de reconciliación cierran solo condiciones de negocio verificables; no cierran automáticamente revisiones humanas.

## Activación por entorno

Con el perfil correcto seleccionado y un respaldo previo:

```powershell
python manage.py migrate notificaciones --settings=config.settings.demo
python manage.py programar_notificaciones --settings=config.settings.demo
python manage.py procesar_notificaciones --incluir-alertas --settings=config.settings.demo
```

`programar_notificaciones` configura un reintento cada minuto en Celery Beat. Requiere worker y beat del mismo entorno activos. Si no existen, se puede ejecutar `procesar_notificaciones` manualmente o con el programador del entorno; la confirmación de nuevas operaciones también intenta distribuir sus avisos. No se considera garantizada la recuperación automática si no está activo alguno de esos mecanismos de reintento.

`--incluir-alertas` incorpora las alertas vigentes como estado actual. No reconstruye compras, pagos o producción pasados ni inventa una fecha histórica de notificación. Ejecutarlo nuevamente no duplica los hechos existentes.

En la demo local se aplicaron las migraciones después de un respaldo SQLite consistente. No se migró ni desplegó el servidor remoto. Un proceso local iniciado con `--noreload` debe reiniciarse para cargar el código y el nuevo manifest de Vite. Cada entorno requiere su propia migración y configuración de tareas.

## Verificación y límites

Pruebas en `tests/notificaciones/`, `tests/e2e/test_notificaciones.py` y `frontend/src/comun/notificaciones.test.ts`. Se verifican aislamiento, lectura independiente, recuperación, rollback, agrupación, reapertura, versiones, permisos, configuración y eventos fuera de orden. La prueba de concurrencia requiere PostgreSQL real. El script `tests/notificaciones/verificar_postgres.ps1` crea una base temporal desde una imagen PostgreSQL 17 local y elimina únicamente su contenedor etiquetado al finalizar; no descarga imágenes ni modifica bases existentes.

Las capturas por rol y cobertura se guardan en `backend/evidencia/hu81/`. Los resultados exactos y la secuencia de comprobaciones se registran en `BITACORA_DESARROLLO.md`. La validación local no acredita entrega de canales externos, atención permanente, tablet física ni operación productiva.

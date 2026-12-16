# Demo HTTPS en el servidor

## Estado vigente desde el 23-11-2026

El sitio público sirve la aplicación de defensa con `config.settings.defensa_servidor`
y PostgreSQL `correas_defensa`. Los tres servicios usan
`/opt/correas-itata/defensa-servidor.env`. La demo SQLite quedó fuera del servicio
activo y se conserva para reversión junto con el respaldo
`/var/backups/correas-itata/defensa-postgres-20261123-032403`.

La carga corresponde a una copia de la base local. Incluye catálogo y medios,
24 meses de historial, casos operativos, compras, escenarios predictivos y
nueve cuentas de evaluación. El acceso se confirma por enlace HTTPS de un solo
uso enviado a los destinatarios configurados en el entorno privado. Los
documentos tributarios usan su simulador. Desde el 25-11-2026 los pagos usan Webpay de
integración y Flow sandbox (sin cobros reales) cuando `WEBPAY_MODO` y `FLOW_MODO` son
`real` en `defensa-servidor.env`. Con `falso` vuelven al simulador; hay que reiniciar los
tres servicios (`../../despliegue_2026-11-25_pagos/publicar.py simular`).

Las secciones siguientes documentan la configuración anterior de SQLite.

El perfil `config.settings.demo_servidor` hereda las protecciones de producción, mantiene DEBUG desactivado, cookies Secure y redirección HTTPS. La base de prueba está separada en `backend/datos_demo/catalogo.sqlite3`; no utiliza ni migra la base PostgreSQL anterior. Los medios demo se guardan en `/var/www/correas-itata-demo-media`.

Google OAuth y Gmail utilizan las credenciales que el usuario autorizó copiar a este servidor. Gmail puede enviar mensajes reales cuando un usuario completa un flujo que envía correo; los pagos Webpay y documentos tributarios se simulan. El catálogo muestra el aviso de demostración. No equivale a abrir operación comercial ni a aprobar una política jurídica definitiva.

Los servicios exclusivos de esta aplicación son `correas-itata-web`, `correas-itata-worker` y `correas-itata-beat`. Un archivo restringido `demo-servidor.env` y los drop-ins `demo.conf` seleccionan la configuración demo. Redis usa una base separada comprobada vacía antes de activarla. La clave de Django y las contraseñas de prueba se generan directamente en el servidor. El archivo de acceso privado no debe publicarse ni incorporarse al repositorio.

La actualización del 13-11-2026 conserva este mismo perfil demo. Respaldo verificado de código, configuración, estáticos y SQLite: `/var/backups/correas-itata/version-completa-20261113-03`. No se modificó PostgreSQL. La reversión de esta actualización debe restaurar el código y SQLite de ese respaldo con los tres servicios detenidos, además de los estáticos anteriores, y reiniciar solo esos servicios. **No retirar los drop-ins demo ni cambiar el archivo de entorno:** hacerlo seleccionaría otra configuración y podría apuntar a la base anterior. Ver `DESPLIEGUE_2026-11-13.md`.

La cuenta cliente sintética permite probar ingreso, navegación y compras simuladas. Las cuentas del personal conservan la exigencia de MFA. Google permanece limitado a los usuarios de prueba permitidos por la configuración OAuth. No utilizar datos sensibles de clientes reales en esta demostración.

Verificación realizada al activar: salud de base/Redis/Celery, portada, catálogo, ingreso y política por HTTPS, presencia del botón Google, ingreso del cliente y retorno a la portada, estáticos y fotografías, y autenticación SMTP sin enviar mensajes de prueba. Las pruebas de cierre y derechos están cubiertas localmente; una sesión OAuth interactiva y entrega final de correo requieren prueba del usuario.


Actualización verificada el 13-11-2026: notificaciones, disponibilidad de materiales y propuestas de compra, calidad de históricos, gráficos y mejoras visuales. Histórico sintético de 24 meses importado de forma idempotente. Ocho cuentas y sus contraseñas conservadas; MFA por correo y Google continúan configurados. HTTPS público y recursos compilados responden correctamente; las cuatro pantallas del dueño se verificaron con una copia temporal de SQLite y correo en memoria. No se probó entrega de correos ni OAuth interactivo durante esta publicación.


13-11-2026, actualización de acceso de presentación: ocho cuentas demo usan la clave solicitada por el usuario. Respaldo /var/backups/correas-itata/clave-demo-1794621004392477380. La omisión de correo/TOTP está preparada localmente, pero su publicación fue rechazada por la revisión automática por falta de autorización explícita para TOTP; consulta pendiente al usuario. El flujo de autenticación del servidor sigue vigente.


## Acceso vigente autorizado — 13-11-2026

El usuario autorizó explícitamente ingresar solo con correo y clave compartida de demostración (entregada al docente; variable CLAVE_PERFILES_DEMO), incluida la omisión de TOTP. Se publicó la excepción de presentación y se verificaron los ocho usuarios sin correo ni segundo factor, además del ingreso público HTTPS del dueño y su panel privado (200). Roles, permisos, HTTPS y los 1.218 pedidos se conservan; web, worker y beat activos. La primera publicación se revirtió por una comprobación del buzón en memoria sin inicializar; corregido el verificador, la publicación final pasó. Respaldo final: /var/backups/correas-itata/acceso-directo-1794621634967233510. Esta sección sustituye las referencias anteriores a MFA obligatorio para esta demo. No se modifica la configuración de producción habitual.


## Actualización 16-11-2026

Publicados HU-87 (motor predictivo en `/analisis/motor/`) y HU-88 (enlace Intranet). Respaldo `/var/backups/correas-itata/version-completa-20261116-01`. Cuentas, claves, acceso sin TOTP y datos conservados. Ver `DESPLIEGUE_2026-11-16.md`.


## Guion de demostración del flujo integrado entre áreas (HU-111)

El comando `manage.py preparar_demo --settings=config.settings.demo` (o `config.settings.demo_servidor` sobre la base separada `backend/datos_demo/catalogo.sqlite3`) crea de forma idempotente:
1. Los **9 perfiles de ejemplo** con la clave de presentación (clave compartida de demostración (entregada al docente; variable CLAVE_PERFILES_DEMO)), incluyendo una cuenta con dos roles asignados (`carolina.riquelme@talabarteriachillan.test`, con `Administración` y `Jefe comercial`).
2. El **pedido de demostración de 100 correas** (`C4-L`, color Negro, mezcla 15 / 35 / 30 / 20 por largos 90, 100, 110 y 120 cm) del cliente empresa `CL-01` (*Cadena de vestuario Concepción*), en estado `Evaluado` y con stock físico suficiente de materiales (`CUE-NEG`, `HEB-EST`, `REM-PAS`, `HIL-TIN`) para cubrir la reserva sin faltantes.

Las pruebas automatizadas usan el adaptador DTE falso y nunca llaman a OpenFactura. En el servidor de demostración se utiliza el ambiente de prueba / simulación de OpenFactura sin emitir documentos tributarios reales ante el SII (CA-111.5).

### Cuentas por sección

| Etapa | Sección | Usuario | Rol activo | Ruta de ingreso |
|---|---|---|---|---|
| 1. Solicitud / Confirmación | Cliente empresa (`CL-01`) | `cliente.empresa@talabarteriachillan.test` | `cliente_empresa` | `/ingresar/` |
| 1 y 7. Evaluación / Despacho y entrega | Comercial | `comercial.demo@talabarteriachillan.test` | `jefe_comercial` | `/equipo/ingresar/` |
| 2 y 6. Visto bueno de materiales / Recepción de terminados | Bodega | `bodega.demo@talabarteriachillan.test` | `jefe_bodega` | `/equipo/ingresar/` |
| 3. Aprobación de propuesta | Dueño | `rodrigo.sepulveda@talabarteriachillan.test` | `dueno` | `/equipo/ingresar/` |
| 4. Orden de trabajo | Producción | `produccion.demo@talabarteriachillan.test` | `jefe_produccion` | `/equipo/ingresar/` |
| 5. Fabricación por estación | Taller | `luis.fuentes@talabarteriachillan.test` y `daniela.toro@talabarteriachillan.test` ( más `rodrigo.sepulveda@talabarteriachillan.test` en Control y empaque) | `operario` / `dueno` | `/equipo/ingresar/` |
| 8. Emisión de factura | Finanzas | `finanzas.demo@talabarteriachillan.test` | `finanzas` | `/equipo/ingresar/` |

### Recorrido paso a paso (8 etapas)

1. **Etapa 1 — Pedido registrado y evaluado (Comercial):**
   - El pedido de 100 correas de `CL-01` parte registrado y evaluado por Comercial (`comercial.demo@talabarteriachillan.test`), o bien puede evaluarse un pedido nuevo desde `/pedidos/<n>/` presionando **Evaluar pedido**.
   - Al quedar `Evaluado`, el sistema emite automáticamente el aviso `materiales_por_revisar` a Bodega y coloca el pedido en la bandeja `/equipo/por-atender/` del jefe de bodega.
2. **Etapa 2 — Visto bueno de materiales (Bodega, HU-104):**
   - Ingresar como `bodega.demo@talabarteriachillan.test` y abrir `/equipo/por-atender/` o `/compras/disponibilidad/`.
   - Verificar el desglose de materiales necesarios, disponibles y faltantes del pedido de 100 correas y presionar **Dar visto bueno**.
   - El evento queda en la bitácora con rol `jefe_bodega` y el pedido pasa a la bandeja de aprobación del dueño.
3. **Etapa 3 — Aprobación del dueño y confirmación del cliente:**
   - Ingresar como `rodrigo.sepulveda@talabarteriachillan.test`, abrir `/pedidos/<n>/` desde el panel o `/equipo/por-atender/` y presionar **Aprobar propuesta** (el sistema valida el visto bueno vigente de Bodega y reserva los materiales).
   - Confirmar la propuesta del cliente (desde `/pedidos/<n>/` con **Confirmar aceptación del cliente** por Comercial/Dueño). El sistema emite el aviso `orden_por_generar` a Producción.
4. **Etapa 4 — Generación de la orden de trabajo (Producción, HU-105):**
   - Ingresar como `produccion.demo@talabarteriachillan.test`, ir a `/equipo/por-atender/` y abrir **Generar orden de trabajo** (`/produccion/pedidos/<n>/orden/`).
   - Confirmar la creación de la orden: el sistema verifica la reserva completa de materiales, crea la `OrdenTrabajo` y sus lotes con código QR, pasa el pedido a `En producción` y avisa a los operarios (`lote_asignado`).
5. **Etapa 5 — Fabricación en taller (Operario):**
   - Ingresar como `luis.fuentes@talabarteriachillan.test` (estaciones 1 a 5: Corte, Virado, Descarnado, Perforado y Teñido), `daniela.toro@talabarteriachillan.test` (estaciones 6 y 7: Costura y Remachado) y `rodrigo.sepulveda@talabarteriachillan.test` (estación 8: Control y empaque), o registrar los avances de inicio y término por estación en `/taller/`.
   - Al terminar la última estación, el lote queda `Terminado` y se emite el aviso `lote_por_recibir` a Bodega.
6. **Etapa 6 — Recepción de producto terminado en Bodega (Bodega, HU-106):**
   - Ingresar como `bodega.demo@talabarteriachillan.test` y abrir `/bodega/recepciones/` (o desde `/equipo/por-atender/`).
   - Registrar la cantidad recibida conforme por lote (por ejemplo, 98 conformes y 2 de diferencia con motivo `Defecto`). El saldo despachable queda limitado exactamente a las unidades recibidas conformes (98) y se emite el aviso `lote_recibido`.
7. **Etapa 7 — Despacho y confirmación de entrega (Comercial o Bodega, HU-106):**
   - Ingresar como `comercial.demo@talabarteriachillan.test` (o `bodega.demo@talabarteriachillan.test`), abrir `/pedidos/<n>/despachos/` y registrar el despacho por las unidades recibidas conformes (un intento por más de 98 se rechaza).
   - Confirmar la entrega del despacho (**Marcar entregado**). El despacho queda con `validacion=RECEPCION` y `estado=ENTREGADO`, y el sistema emite el aviso `despacho_por_facturar` a Finanzas.
8. **Etapa 8 — Emisión de factura con información validada y trazabilidad (Finanzas, HU-107 y HU-109):**
   - Ingresar como `finanzas.demo@talabarteriachillan.test`, abrir `/equipo/por-atender/` y entrar a `/pedidos/<n>/documentos/` (o `/facturacion/periodo/`).
   - Verificar que la pantalla muestra la validación de recepción en Bodega, la entrega confirmada y sus responsables, y emitir la **Factura electrónica (tipo 33)**.
   - Abrir la pestaña **Trazabilidad** (`/pedidos/<n>/trazabilidad/`) o descargar su PDF (`?formato=pdf`): se evidencian las etapas en orden con su área, responsable, rol activo, fecha/hora y documento asociado.
   - Si una misma persona ejecuta varias etapas cambiando su rol activo desde el selector del encabezado (`POST /equipo/rol/`), cada hito de la línea de tiempo conserva el rol activo con el que se ejecutó ese paso (CA-108.4 y CA-111.3).

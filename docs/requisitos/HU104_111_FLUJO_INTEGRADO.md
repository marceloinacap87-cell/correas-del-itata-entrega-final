# HU-104 a HU-111 — Flujo integrado entre áreas

Registro: 20-11-2026, por instrucción del usuario. Origen: observación del académico guía del 20-11-2026 (audio de la revisión). Los módulos no deben trabajar aislados: cada área ve lo suyo, pero entrega información validada a la siguiente. Ejemplo dado: Finanzas emite la factura solo después de que Bodega confirma que los artículos existen. El sistema debe estar listo para que el taller crezca hasta tener un departamento por área, y el flujo tiene que verse completo: «que se evidencie absolutamente todo».

Estas historias complementan I12 (HU-89, HU-90, HU-91 y HU-103, en desarrollo el 20-11-2026) y anteceden a HU-92. No cambian los roles ni el menú que define HU-90: agregan los traspasos entre las secciones que HU-90 separa.

Antes de redactarlas se contrastó el código vigente al 20-11-2026:

| Paso del flujo | Estado al 20-11-2026 |
|---|---|
| Ventas registra y evalúa el pedido | Existe (`ventas.registrar_pedido` y `ventas.evaluar_pedido`, permiso de dueño y jefe comercial) |
| Bodega revisa los materiales del pedido | No existe como paso de Bodega. La evaluación calcula los faltantes y la reserva se hace sola cuando aprueba el dueño (`inventario/reservas.py`) |
| Producción genera la orden de trabajo | Solo el dueño (`produccion.generar_orden`); el jefe de producción ve las órdenes y registra avances |
| Bodega recibe el producto terminado | No existe. El saldo despachable se calcula con el término en la última estación (`ventas/despachos.py`, `saldos_despacho`) |
| Despacho | Lo registran el dueño y el jefe comercial (`ventas.registrar_despacho`) |
| Finanzas factura | Existe: un documento por despacho entregado (`facturacion/documentos.py`). No muestra quién validó cada etapa |
| Aviso a la sección siguiente | Parcial: los avisos se reparten por categoría y rol (`notificaciones/models.py`), pero no hay una bandeja de tareas recibidas por etapa |
| Historial del pedido | Parcial: la bitácora inmutable (`cuentas.Bitacora`) registra acciones críticas, pero solo la ve el dueño y no se presenta por pedido |

## Requisito funcional nuevo

| RF | Descripción | Prioridad | Historias |
|---|---|---|---|
| RF-34 | Conectar Ventas, Bodega, Producción, Despacho y Finanzas en un flujo con traspasos validados por cada sección, avisos a la sección siguiente y trazabilidad completa de cada pedido | Must | HU-104 a HU-111 |

## Historias

| ID | Historia | Criterios | Necesidad | RF | Prioridad | Puntos | Incremento |
|---|---|---|---|---|---|---|---|
| HU-104 | Como jefe de bodega, quiero revisar los materiales de cada pedido evaluado y dar mi visto bueno o informar el faltante, para que el pedido no se apruebe sin respaldo de bodega. | CA-104.0 a CA-104.6 | N-04, N-05 | RF-34, RF-05 | Must | 5 | I16 |
| HU-105 | Como jefe de producción, quiero recibir los pedidos confirmados con materiales reservados y generar sus órdenes de trabajo, para iniciar la fabricación sin depender del dueño. | CA-105.1 a CA-105.5 | N-09 | RF-34, RF-03 | Must | 5 | I16 |
| HU-106 | Como jefe de bodega, quiero recibir y contar las correas terminadas de cada lote antes del despacho, para que solo salga lo que bodega confirmó. | CA-106.1 a CA-106.7 | N-09, N-11 | RF-34, RF-07 | Must | 8 | I16 |
| HU-107 | Como persona de finanzas, quiero que cada despacho por facturar muestre la confirmación de bodega y la entrega, y que el sistema impida facturar lo no validado, para emitir con información verificada. | CA-107.1 a CA-107.5 | N-12 | RF-34, RF-29 | Must | 3 | I16 |
| HU-108 | Como trabajador de una sección, quiero ver en mi bandeja lo que me entregó la sección anterior y recibir un aviso, para que ninguna etapa quede esperando sin saberlo. | CA-108.1 a CA-108.6 | N-06, N-09 | RF-34 | Must | 5 | I16 |
| HU-109 | Como dueño o jefe de sección, quiero ver la línea de tiempo de un pedido con cada etapa, área, responsable, fecha y documento, para evidenciar el flujo de punta a punta. | CA-109.1 a CA-109.6 | N-05, N-12 | RF-34, RF-09 | Must | 5 | I16 |
| HU-110 | Como dueño, quiero un tablero con los pedidos por etapa y los detenidos más tiempo del esperado, para detectar dónde se atasca el flujo. | CA-110.1 a CA-110.4 | N-13 | RF-34, RF-10 | Should | 3 | I16 |
| HU-111 | Como dueño, quiero un caso de demostración y una prueba de punta a punta de un pedido de 100 correas que pase por todas las secciones, para mostrar que el sistema funciona integrado. | CA-111.1 a CA-111.5 | N-06, N-12 | RF-34 | Must | 3 | I16 |

Total: 8 historias y 37 puntos (34 Must y 3 Should). A 1,7 h por punto equivalen a unas 63 h.

## Flujo objetivo

| Etapa | Sección | Entrega validada a la siguiente | Historia |
|---|---|---|---|
| 1. Pedido registrado y evaluado | Comercial | Pedido con líneas, fecha propuesta y faltantes calculados | Existente |
| 2. Materiales revisados | Bodega | Visto bueno o faltante con propuesta de compra | HU-104 |
| 3. Pedido aprobado y confirmado | Dueño y cliente | Reserva de materiales (D-04, sin cambio) | Existente |
| 4. Orden de trabajo generada | Producción | Órdenes y lotes con QR | HU-105 |
| 5. Fabricación | Operario | Avances por estación | Existente |
| 6. Producto terminado recibido | Bodega | Cantidad conforme por lote | HU-106 |
| 7. Despacho y entrega | Comercial o Bodega | Guía y entrega confirmada | Existente, ajustado por HU-106 |
| 8. Factura | Finanzas | Documento tributario con las validaciones anteriores | HU-107 y HU-92 |

Cada traspaso usa HU-108 (bandeja y aviso) y queda en la línea de tiempo de HU-109.

## Criterios de aceptación

### HU-104 Visto bueno de bodega sobre los materiales

- CA-104.0: aplica a los pedidos que pasan por evaluación y aprobación del dueño. Los encargos de la tienda siguen reservando al pagar (D-44) y no esperan el visto bueno.
- CA-104.1: cada pedido evaluado aparece en la bandeja del jefe de bodega con los materiales necesarios, el disponible y el faltante por material.
- CA-104.2: el jefe de bodega da su visto bueno o informa un faltante. El faltante crea o actualiza la propuesta de compra existente (HU-82) y registra la fecha estimada de reposición.
- CA-104.3: el dueño no puede aprobar un pedido sin el visto bueno de bodega, salvo una excepción con motivo, que queda en la bitácora (RF-09).
- CA-104.4: la reserva sigue haciéndose al aprobar el dueño y se libera si el cliente rechaza o no responde (D-04). El visto bueno no reserva.
- CA-104.5: si entre el visto bueno y la aprobación el disponible baja del necesario, el sistema avisa a Bodega y pide un nuevo visto bueno.
- CA-104.6: el visto bueno queda en la bitácora con el responsable, la fecha y el rol activo.

### HU-105 Órdenes de trabajo por producción

- CA-105.1: los pedidos confirmados con la reserva completa aparecen en la bandeja del jefe de producción.
- CA-105.2: el jefe de producción genera las órdenes de trabajo y los lotes con QR con el servicio existente (`produccion/services.py`, `generar_orden`). El dueño conserva el permiso.
- CA-105.3: no se puede generar una orden de un pedido sin reserva completa, salvo una excepción del dueño con motivo.
- CA-105.4: la generación avisa a los operarios asignados y deja el pedido en «En producción».
- CA-105.5: la matriz de permisos de HU-90 (`01_DISENO.md` §2) se actualiza y su prueba parametrizada sigue en verde.

### HU-106 Recepción de producto terminado en bodega

- CA-106.1: cuando un lote termina la última estación, aparece en la bandeja del jefe de bodega como «Por recibir».
- CA-106.2: el jefe de bodega registra la cantidad recibida conforme y la diferencia, si la hay, con su motivo: faltante o defecto. El defecto usa el registro existente (HU de defectos, RF-15).
- CA-106.3: el saldo despachable de `saldos_despacho` se calcula con lo recibido conforme y no con el término en la estación.
- CA-106.4: no se puede despachar más de lo recibido conforme. La regla se cumple en el servicio y también ante dos solicitudes simultáneas.
- CA-106.5: la recepción queda registrada por lote (cantidad conforme, diferencia, responsable y fecha) sin borrar ni editar registros: una corrección es una recepción nueva con motivo. El inventario de materiales no cambia, porque las correas se fabrican por pedido y no se guardan como stock.
- CA-106.6: el jefe de bodega puede registrar despachos, además del dueño y del jefe comercial.
- CA-106.7: la recepción es idempotente por clave; un reintento desde la PWA o el navegador no duplica la entrada.

### HU-107 Factura con información validada

- CA-107.1: la lista de despachos facturables, tanto por despacho como por período (HU-92), incluye solo despachos con recepción de bodega y entrega confirmada.
- CA-107.2: cada despacho muestra a Finanzas el pedido, la recepción de bodega, la entrega y sus responsables, con enlace a la línea de tiempo (HU-109).
- CA-107.3: solicitar un documento de un despacho sin esas validaciones responde con un mensaje claro y no llama al adaptador DTE.
- CA-107.4: los despachos anteriores a esta historia se tratan como validados por una migración de datos marcada con su origen, para no bloquear su facturación.
- CA-107.5: HU-92 reutiliza la misma regla de facturable, sin duplicarla.

### HU-108 Bandeja de traspasos y avisos

- CA-108.1: cada rol de sección tiene una bandeja «Por atender» con lo que le entregó la etapa anterior: Bodega (visto bueno y recepción), Producción (pedidos por iniciar), Comercial (despachos por registrar) y Finanzas (despachos por facturar).
- CA-108.2: cada traspaso genera un aviso en el centro de notificaciones (HU-81) para el rol que recibe.
- CA-108.3: el pedido muestra en qué etapa está, qué sección lo tiene y desde cuándo.
- CA-108.4: si una misma persona tiene los dos roles del traspaso (HU-89), el traspaso igual queda registrado con el rol activo de cada paso.
- CA-108.5: si un rol no tiene ninguna persona asignada, la tarea va al dueño y el panel del dueño lo indica.
- CA-108.6: cada bandeja muestra solo lo de su sección; ningún enlace responde 403 al rol que lo ve.

### HU-109 Línea de tiempo del pedido

- CA-109.1: el detalle del pedido tiene una pestaña «Trazabilidad» con cada etapa en orden: registro, evaluación, visto bueno de bodega, aprobación, confirmación del cliente, órdenes, avances, recepción, despachos, entrega y documentos.
- CA-109.2: cada etapa muestra la sección, el responsable, el rol activo, la fecha y hora, y el documento o registro asociado con su enlace.
- CA-109.3: la línea de tiempo lee de la bitácora inmutable y de los registros existentes, sin una copia aparte que pueda quedar desactualizada.
- CA-109.4: el dueño ve todo. Cada jefe de sección ve la línea completa, pero los importes solo si su rol puede verlos (`ventas.ver_importes`).
- CA-109.5: las etapas pendientes se muestran como pendientes, con la sección responsable.
- CA-109.6: la línea de tiempo se puede exportar a PDF para adjuntarla como evidencia.

### HU-110 Tablero del flujo

- CA-110.1: el panel del dueño (HU-91) suma un indicador con la cantidad de pedidos en cada etapa.
- CA-110.2: un pedido se marca detenido cuando supera en una etapa el tiempo de referencia, configurable por etapa.
- CA-110.3: desde el indicador se abre la lista de pedidos detenidos con su sección y su antigüedad.
- CA-110.4: el indicador respeta los permisos: cada jefe de sección ve solo las etapas de su área.

### HU-111 Caso de demostración del flujo integrado

- CA-111.1: `preparar_demo` crea un pedido de 100 correas de un cliente empresa listo para recorrer el flujo, y los usuarios de demo de cada sección (HU-103).
- CA-111.2: una prueba E2E en Playwright recorre las ocho etapas del flujo objetivo con un usuario distinto en cada una y comprueba la línea de tiempo al final.
- CA-111.3: una segunda prueba recorre el mismo flujo con una sola persona que tiene varios roles, cambiando el rol activo (HU-89).
- CA-111.4: `docs/DEMO_SERVIDOR.md` describe el guion de la demostración paso a paso, con el usuario de cada etapa.
- CA-111.5: las pruebas usan el adaptador DTE falso y no llaman a OpenFactura. La demostración en el servidor usa el ambiente de prueba de OpenFactura y no emite documentos reales.

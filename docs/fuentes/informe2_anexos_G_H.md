INACAP

ANEXOS DOCUMENTALES

Desarrollo e Implementación del Proyecto de Título

Correas del Itata SpA – Del taller a la fábrica

Asignatura: Proyecto de Título (TIHI84)

Integrantes: Marcelo Moyano y José Ravanal

Fecha: noviembre de 2026

Presentación

Este volumen reúne el material de apoyo del informe de desarrollo e implementación. Los anexos E y F se entregan como archivos separados, porque corresponden a una planilla y a una carpeta de diagramas.


# Índice de anexos

- Anexo E. Evaluación económica: archivo Factibilidad_Economica_Correas_del_Itata.xlsx.
- Anexo F. Diagramas: carpeta Anexo_Diagramas, con formatos PNG, PDF y SVG.
- Anexo G. Especificación de casos de uso: en este volumen.
- Anexo H. Diccionario de datos: en este volumen.

# Anexo G. Especificación de casos de uso

Este anexo describe los 28 casos de uso del sistema. Cada especificación identifica el actor, el objetivo, las condiciones, los flujos y la forma de verificación.

Tabla G.1

Especificación de CU-01 Solicitar pedido

| Actor | Cliente empresa |
|---|---|
| Historias | HU-02, HU-03 |
| Objetivo | Enviar una solicitud sin depender de mensajes |
| Precondición | Cliente autenticado y con productos disponibles |
| Flujo básico | 1. El cliente abre el portal. 2. Selecciona producto, color, largo y cantidad. 3. Revisa el carro y la fecha estimada. 4. Envía la solicitud. 5. El sistema asigna número correlativo y estado pendiente de revisión. |
| Flujo alternativo | Si la cantidad es menor que 50 correas, el sistema informa el pedido mínimo. Si se pierde la conexión, la solicitud no se registra y el cliente debe reintentar. |
| Postcondición | Solicitud registrada, sin fecha confirmada. |
| Verificación | CA-01 |

Tabla G.2

Especificación de CU-02 Consultar estado

| Actor | Cliente empresa |
|---|---|
| Historias | HU-04 |
| Objetivo | Conocer el avance de sus pedidos sin llamar |
| Precondición | Cliente autenticado |
| Flujo básico | 1. El cliente abre sus pedidos. 2. El sistema muestra solo los pedidos de ese cliente. 3. El cliente selecciona uno. 4. El sistema muestra estado, fecha comprometida y entregas. |
| Flujo alternativo | Si intenta abrir un pedido ajeno, el acceso se rechaza y queda registrado. |
| Postcondición | El cliente visualiza su información, sin costos ni datos de otros clientes. |
| Verificación | CA-09 |

Tabla G.3

Especificación de CU-03 Registrar pedido

| Actor | Administración |
|---|---|
| Historias | HU-01, HU-05 |
| Objetivo | Registrar pedidos recibidos por teléfono, WhatsApp o presencialmente |
| Precondición | Usuario administrativo autenticado |
| Flujo básico | 1. Selecciona o crea el cliente. 2. Indica canal, productos y cantidades. 3. Registra abono si corresponde. 4. El sistema asigna número correlativo. 5. El pedido queda pendiente de revisión. |
| Flujo alternativo | En encargos de consumidores, el sistema los agrupa en el lote semanal y controla el cupo. Si faltan datos obligatorios, no permite guardar. |
| Postcondición | Pedido registrado en la lista común. |
| Verificación | CA-01 |

Tabla G.4

Especificación de CU-04 Evaluar pedido

| Actor | Dueño |
|---|---|
| Historias | HU-09, HU-24 |
| Objetivo | Obtener una recomendación sobre una solicitud |
| Precondición | Pedido registrado; productos, tiempos y materiales configurados |
| Flujo básico | 1. El dueño abre la solicitud. 2. El sistema calcula materiales y saldo disponible. 3. Programa el pedido en la cola. 4. Verifica topes de proveedor y cupo. 5. Muestra fecha, limitante, margen y alternativas. |
| Flujo alternativo | Si falta material, muestra la compra requerida y su efecto en la fecha. Si faltan parámetros, indica cuáles. |
| Postcondición | La evaluación queda registrada y no modifica el stock. |
| Verificación | CA-02, CA-03, RNF-03 |

Tabla G.5

Especificación de CU-05 Calcular fecha

| Actor | Sistema, incluido en CU-04 y CU-08 |
|---|---|
| Historias | HU-23 |
| Objetivo | Determinar una fecha factible |
| Precondición | Existen tiempos, calendario y cola de trabajo |
| Flujo básico | 1. Obtiene tiempos por estación. 2. Considera preparación y secado. 3. Ubica el pedido en la cola con capacidad finita. 4. Agrega el plazo de reposición si falta material. 5. Entrega fecha y limitante. |
| Flujo alternativo | Si un parámetro falta o la capacidad no alcanza en el horizonte definido, informa la causa y no entrega una fecha. |
| Postcondición | Fecha calculada sin modificar la programación vigente. |
| Verificación | CA-02, CA-03, RNF-03 |

Tabla G.6

Especificación de CU-06 Aprobar fecha

| Actor | Dueño |
|---|---|
| Historias | HU-25 |
| Objetivo | Confirmar la propuesta y reservar lo necesario |
| Precondición | Pedido evaluado |
| Flujo básico | 1. El dueño revisa la recomendación. 2. Aprueba o ajusta la fecha. 3. El sistema vuelve a comprobar el saldo. 4. Reserva los materiales en una transacción. 5. Deja la propuesta lista para comunicar. |
| Flujo alternativo | Si el saldo cambió, rechaza la reserva y solicita una nueva evaluación. Si excede el cupo, exige autorización. |
| Postcondición | Stock disponible actualizado y aprobación registrada. |
| Verificación | CA-05, CA-10 |

Tabla G.7

Especificación de CU-07 Reservar materiales

| Actor | Sistema, incluido en CU-06 |
|---|---|
| Historias | HU-11 |
| Objetivo | Separar el material de un pedido aprobado |
| Precondición | Fecha aprobada y saldo disponible suficiente |
| Flujo básico | 1. Inicia una transacción. 2. Bloquea los saldos afectados. 3. Comprueba el disponible. 4. Registra la reserva. 5. Confirma la transacción. |
| Flujo alternativo | Si otro usuario reservó antes, se revierte la operación y se solicita una nueva evaluación. Si el cliente rechaza o no responde, la reserva se libera. |
| Postcondición | Reserva vigente; el stock disponible nunca queda negativo. |
| Verificación | CA-05, RNF-06 |

Tabla G.8

Especificación de CU-08 Simular pedido urgente

| Actor | Dueño |
|---|---|
| Historias | HU-26 |
| Objetivo | Conocer el efecto de adelantar un pedido |
| Precondición | Existen pedidos programados |
| Flujo básico | 1. El dueño indica pedido y prioridad. 2. El sistema recalcula la cola en memoria. 3. Compara fechas nuevas y vigentes. 4. Muestra pedidos afectados y días de atraso. |
| Flujo alternativo | Si decide aplicar el cambio, debe registrar el motivo y aprobarlo. |
| Postcondición | Sin aplicación, ningún dato cambia. |
| Verificación | CA-04 |

Tabla G.9

Especificación de CU-09 Cambiar o cancelar pedido

| Actor | Dueño |
|---|---|
| Historias | HU-27, HU-28 |
| Objetivo | Modificar un compromiso con historial |
| Precondición | Pedido aprobado y no entregado por completo |
| Flujo básico | 1. Selecciona el pedido. 2. Indica el cambio y el motivo. 3. El sistema evalúa el efecto. 4. El dueño confirma. 5. Se actualizan fechas y reservas. 6. Se avisa a los afectados. |
| Flujo alternativo | Si existe material consumido, solo libera lo no usado. Si ya está terminado, se trata como devolución o ajuste comercial. |
| Postcondición | Cambio registrado sin borrar el historial. |
| Verificación | CA-08 |

Tabla G.10

Especificación de CU-10 Proyectar demanda

| Actor | Dueño |
|---|---|
| Historias | HU-19, HU-20 |
| Objetivo | Anticipar la demanda de los próximos meses |
| Precondición | Existen al menos 24 meses de historial |
| Flujo básico | 1. Selecciona período y productos. 2. El sistema calcula promedio móvil ponderado e índice estacional. 3. Muestra la proyección y su error. 4. Traduce la demanda en materiales y capacidad. |
| Flujo alternativo | Si el historial es insuficiente, informa la limitación. El dueño puede crear escenarios con otros valores. |
| Postcondición | Proyección disponible para abastecimiento y temporada. |
| Verificación | CA-11 |

Tabla G.11

Especificación de CU-11 Revisar alertas

| Actor | Dueño |
|---|---|
| Historias | HU-14, HU-16 |
| Objetivo | Conocer riesgos de falta de material |
| Precondición | Materiales con punto de reorden definido |
| Flujo básico | 1. El sistema revisa saldos y proyección. 2. Genera alertas por material. 3. El dueño abre una alerta. 4. Visualiza fecha estimada de quiebre, pedidos afectados y compra sugerida. |
| Flujo alternativo | Si una hebilla de fragua supera el tope mensual, la alerta lo indica como restricción del proveedor. |
| Postcondición | Alerta revisada o convertida en compra. |
| Verificación | CA-02, CA-11 |

Tabla G.12

Especificación de CU-12 Aprobar compra sugerida

| Actor | Dueño |
|---|---|
| Historias | HU-15 |
| Objetivo | Decidir una compra con respaldo |
| Precondición | Material bajo el punto de reorden |
| Flujo básico | 1. El sistema muestra cantidad, proveedor, costo, plazo y entregas. 2. El dueño revisa y aprueba. 3. La administración recibe la compra para emitir la orden. |
| Flujo alternativo | Si no cabe en bodega o supera el crédito, propone dividir entregas. El dueño puede descartar la sugerencia. |
| Postcondición | Compra aprobada o descartada con registro. |
| Verificación | CA-03, CA-11 |

Tabla G.13

Especificación de CU-13 Recibir materiales

| Actor | Administración |
|---|---|
| Historias | HU-10, HU-17 |
| Objetivo | Registrar lo que llega y su condición |
| Precondición | Orden de compra emitida |
| Flujo básico | 1. Selecciona la orden. 2. Registra cantidades recibidas. 3. Marca conformidad. 4. El sistema actualiza stock y deuda con el proveedor. |
| Flujo alternativo | Si hay diferencia o falla, registra motivo y cantidad aceptada. Si no existe orden, solicita un ajuste autorizado. |
| Postcondición | Stock físico y compra actualizados. |
| Verificación | CA-03 |

Tabla G.14

Especificación de CU-14 Generar orden y lotes

| Actor | Dueño |
|---|---|
| Historias | HU-31 |
| Objetivo | Convertir un pedido en trabajo identificable |
| Precondición | Pedido aceptado por el cliente |
| Flujo básico | 1. El sistema propone lotes. 2. El dueño revisa cantidades y prioridad. 3. Confirma. 4. El sistema crea la orden y sus lotes. |
| Flujo alternativo | Si la operación se repite por una falla de red, el sistema no genera una segunda orden. |
| Postcondición | Orden vinculada al pedido. |
| Verificación | CA-07 |

Tabla G.15

Especificación de CU-15 Imprimir QR

| Actor | Administración |
|---|---|
| Historias | HU-32 |
| Objetivo | Identificar físicamente cada lote |
| Precondición | Lote creado |
| Flujo básico | 1. Selecciona el lote. 2. El sistema genera una etiqueta con código opaco y datos mínimos. 3. La administración imprime. 4. Registra la impresión. |
| Flujo alternativo | Si la etiqueta se daña, puede reimprimir el mismo código sin crear otro lote. |
| Postcondición | Lote identificado. |
| Verificación | CA-06 |

Tabla G.16

Especificación de CU-16 Sugerir corte

| Actor | Dueño |
|---|---|
| Historias | HU-34 |
| Objetivo | Aprovechar mejor las pieles |
| Precondición | Orden con productos, colores y largos definidos |
| Flujo básico | 1. El sistema agrupa por color y ancho. 2. Combina largos que cumplen la regla de 250 cm. 3. Estima pieles y retazos. 4. El dueño revisa y publica el plan. |
| Flujo alternativo | Si una piel presenta fallas, el operario registra el rendimiento real y el sistema ajusta el consumo. |
| Postcondición | Plan de corte disponible para el lote. |
| Verificación | CA-12 |

Tabla G.17

Especificación de CU-17 Registrar avance

| Actor | Operario |
|---|---|
| Historias | HU-33 |
| Objetivo | Informar el estado de un lote |
| Precondición | Lote con QR y operario autenticado |
| Flujo básico | 1. Escanea el QR. 2. Selecciona su estación si es necesario. 3. Registra inicio o término y cantidad. 4. El sistema actualiza el avance y las fechas. |
| Flujo alternativo | Si no hay señal, continúa con CU-18. Si la cantidad supera lo disponible, el sistema la rechaza. |
| Postcondición | Avance registrado en máximo tres toques. |
| Verificación | CA-06, RNF-04 |

Tabla G.18

Especificación de CU-18 Trabajar sin conexión

| Actor | Operario |
|---|---|
| Historias | HU-41, HU-42 |
| Objetivo | Registrar avance durante un corte de señal |
| Precondición | Sesión iniciada y datos del lote disponibles en la tablet |
| Flujo básico | 1. El operario escanea el QR. 2. Registra inicio o término. 3. La PWA guarda el registro con clave única. 4. Muestra que está pendiente. 5. Al volver la red, lo envía. 6. El servidor valida y confirma. |
| Flujo alternativo | Si la clave ya existe, el servidor no repite la operación. Si el lote cambió, marca un conflicto para revisión. |
| Postcondición | Registro aplicado una sola vez. |
| Verificación | CA-06, CA-07, RNF-05 |

Tabla G.19

Especificación de CU-19 Registrar defecto

| Actor | Operario |
|---|---|
| Historias | HU-36 |
| Objetivo | Identificar pérdidas y causas |
| Precondición | Lote en proceso |
| Flujo básico | 1. Escanea el QR. 2. Selecciona causa y cantidad. 3. Indica si se repara o se descarta. 4. El sistema descuenta material y actualiza el lote. |
| Flujo alternativo | Sin conexión, el registro entra a la cola local. Si afecta la fecha, se avisa al dueño. |
| Postcondición | Defecto vinculado a lote y estación. |
| Verificación | CA-17 |

Tabla G.20

Especificación de CU-20 Comprar en tienda

| Actor | Consumidor |
|---|---|
| Historias | HU-43 |
| Objetivo | Hacer un encargo desde la tienda |
| Precondición | Producto publicado y cupo semanal disponible |
| Flujo básico | 1. Elige variante y cantidad. 2. Revisa plazo y condiciones. 3. Ingresa datos de entrega. 4. Selecciona abono o pago total. 5. Continúa al pago. |
| Flujo alternativo | Si el cupo semanal está completo, informa el siguiente plazo. Si cancela el pago, el encargo no se confirma. |
| Postcondición | Encargo pendiente de pago. |
| Verificación | CA-14 |

Tabla G.21

Especificación de CU-21 Pagar con Webpay

| Actor | Consumidor y Webpay |
|---|---|
| Historias | HU-44 |
| Objetivo | Pagar sin que la empresa reciba datos de tarjeta |
| Precondición | Encargo creado |
| Flujo básico | 1. El sistema crea la transacción. 2. Redirige a Webpay. 3. El consumidor paga. 4. Webpay devuelve el token. 5. El servidor confirma la transacción. 6. Registra el pago y confirma el encargo. |
| Flujo alternativo | Si la respuesta no está autorizada, se anula o se adultera, el encargo no se confirma. |
| Postcondición | Pago vinculado al encargo. |
| Verificación | CA-14, RNF-11 |

Tabla G.22

Especificación de CU-22 Emitir documento tributario

| Actor | Administración y OpenFactura |
|---|---|
| Historias | HU-45 a HU-50 |
| Objetivo | Generar un documento desde un pedido |
| Precondición | Entrega o venta registrada; datos tributarios completos |
| Flujo básico | 1. La administración selecciona el pedido. 2. El sistema arma el documento. 3. Lo envía al proveedor con clave única. 4. Guarda folio y estado. |
| Flujo alternativo | Si el proveedor rechaza, muestra el motivo. Si no responde, reintenta sin duplicar. |
| Postcondición | Documento vinculado al pedido y a su estado. |
| Verificación | CA-13 |

Tabla G.23

Especificación de CU-23 Registrar despacho

| Actor | Administración |
|---|---|
| Historias | HU-38 |
| Objetivo | Registrar entregas totales o parciales |
| Precondición | Cantidad terminada disponible |
| Flujo básico | 1. Selecciona pedido y cantidad. 2. Indica medio de entrega y bultos. 3. Registra guía y seguimiento. 4. El sistema actualiza pendiente y estado. |
| Flujo alternativo | Si la cantidad supera lo terminado, se rechaza. Si la entrega falla, se registra el motivo. |
| Postcondición | Entrega registrada. |
| Verificación | CA-16 |

Tabla G.24

Especificación de CU-24 Controlar cobranza

| Actor | Administración |
|---|---|
| Historias | HU-52 |
| Objetivo | Conocer saldos y atrasos |
| Precondición | Existen ventas o abonos |
| Flujo básico | 1. Abre la cartera. 2. El sistema muestra saldos, vencimientos y cupo. 3. Registra pagos. 4. Actualiza la deuda del cliente. |
| Flujo alternativo | Si el cliente supera su cupo, avisa antes de aprobar nuevos pedidos. |
| Postcondición | Saldo actualizado. |
| Verificación | CA-10 |

Tabla G.25

Especificación de CU-25 Exportar información contable

| Actor | Administración y contador |
|---|---|
| Historias | HU-53 |
| Objetivo | Entregar información mensual completa |
| Precondición | Período con ventas o compras |
| Flujo básico | 1. Selecciona período. 2. El sistema valida documentos pendientes. 3. Genera el archivo. 4. La administración lo entrega al contador. |
| Flujo alternativo | Si faltan documentos, los lista antes de generar el archivo. |
| Postcondición | Archivo generado y registrado. |
| Verificación | Prueba funcional del archivo |

Tabla G.26

Especificación de CU-26 Ver indicadores

| Actor | Dueño |
|---|---|
| Historias | HU-56, HU-57 |
| Objetivo | Medir la operación |
| Precondición | Existen datos del período |
| Flujo básico | 1. Selecciona período. 2. El sistema calcula los indicadores. 3. Muestra base, valor actual y meta. 4. El dueño revisa el detalle. |
| Flujo alternativo | Si falta información, marca el indicador como incompleto. |
| Postcondición | Indicadores consultados. |
| Verificación | CA-15 |

Tabla G.27

Especificación de CU-27 Comparar con y sin sistema

| Actor | Dueño |
|---|---|
| Historias | HU-58 |
| Objetivo | Evaluar el efecto de la solución |
| Precondición | Serie anual de pedidos y parámetros cargados |
| Flujo básico | 1. Selecciona la serie. 2. El sistema repite los pedidos con las reglas actuales y con los motores. 3. Calcula indicadores en ambos escenarios. 4. Muestra diferencias. |
| Flujo alternativo | Si cambian los parámetros, permite repetir la comparación y conservar cada resultado. |
| Postcondición | Comparación disponible como evidencia. |
| Verificación | CA-15 |

Tabla G.28

Especificación de CU-28 Administrar usuarios

| Actor | Dueño |
|---|---|
| Historias | HU-54 |
| Objetivo | Controlar el acceso |
| Precondición | Usuario con rol de dueño y segundo factor |
| Flujo básico | 1. Crea o modifica un usuario. 2. Asigna rol. 3. Activa o revoca el acceso. 4. El sistema registra la acción. |
| Flujo alternativo | Si una tablet se pierde, revoca sus sesiones. Si se delega una aprobación, registra plazo y responsable. |
| Postcondición | Permisos actualizados y auditados. |
| Verificación | CA-09 |


# Anexo H. Diccionario de datos

Este anexo describe las entidades del modelo lógico. PK identifica la clave primaria, FK una clave foránea y UK un valor único.


## Ventas

Tabla H.1

Cliente: Empresas y consumidores que compran

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| rut | varchar(12) | UK | Sí | RUT del cliente |
| razon_social | varchar(150) |  | No | Nombre o razón social |
| giro | varchar(150) |  | Sí | Giro tributario |
| direccion | varchar(200) |  | Sí | Dirección de despacho y facturación |
| ciudad | varchar(80) |  | Sí | Ciudad |
| tipo | varchar(20) |  | No | Empresa o consumidor |
| plazo_pago_dias | integer |  | No | Plazo pactado |
| cupo_credito | numeric(12,2) |  | No | Cupo aprobado |
| categoria | char(1) |  | Sí | Categoría comercial A, B o C |

Tabla H.2

Producto: Línea de correas

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| codigo | varchar(10) | UK | No | Código, por ejemplo C4-L |
| nombre | varchar(100) |  | No | Nombre comercial |
| ancho_cm | integer |  | No | Ancho de la correa |
| activo | boolean |  | No | Disponible para venta |

Tabla H.3

Variante: Combinación vendible de producto, color y largo

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| producto_id | bigint | FK | No | Producto |
| color | varchar(20) |  | No | Negro, café o miel |
| largo_cm | integer |  | No | Largo de la correa |
| activa | boolean |  | No | Disponible para pedidos |

Tabla H.4

PrecioCliente: Precio vigente por canal o cliente

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| producto_id | bigint | FK | No | Producto |
| cliente_id | bigint | FK | Sí | Cliente, si el precio es especial |
| canal | varchar(20) |  | No | Empresa o consumidor |
| precio_neto | numeric(12,2) |  | No | Precio sin IVA |
| vigente_desde | date |  | No | Inicio de vigencia |

Tabla H.5

Pedido: Solicitud y compromiso con un cliente

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| numero | bigint | UK | No | Correlativo común |
| cliente_id | bigint | FK | No | Cliente |
| canal | varchar(20) |  | No | Portal, tienda, teléfono, WhatsApp o presencial |
| estado | varchar(20) |  | No | Estado del pedido |
| prioridad | integer |  | No | Prioridad de programación |
| fecha_sugerida | date |  | Sí | Fecha calculada |
| fecha_comprometida | date |  | Sí | Fecha aprobada |
| limitante | varchar(100) |  | Sí | Restricción que define la fecha |
| aprobado_por | bigint | FK | Sí | Usuario que aprobó |
| vence_propuesta | timestamptz |  | Sí | Término de la reserva sin respuesta |

Tabla H.6

LineaPedido: Detalle de cada pedido

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| pedido_id | bigint | FK | No | Pedido |
| variante_id | bigint | FK | No | Variante |
| cantidad | integer |  | No | Correas pedidas |
| precio_neto | numeric(12,2) |  | No | Precio aplicado |
| cantidad_entregada | integer |  | No | Correas entregadas |

Tabla H.7

Pago: Abonos y pagos

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| pedido_id | bigint | FK | No | Pedido |
| medio | varchar(20) |  | No | Webpay, transferencia u otro |
| monto | numeric(12,2) |  | No | Monto pagado |
| token | varchar(120) | UK | Sí | Referencia de Webpay |
| estado | varchar(20) |  | No | Pendiente, autorizado o rechazado |
| pagado_en | timestamptz |  | Sí | Fecha del pago |

Tabla H.8

DocumentoTributario: Facturas, boletas, notas y guías

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| pedido_id | bigint | FK | No | Pedido |
| documento_ref_id | bigint | FK | Sí | Documento referenciado |
| tipo | varchar(20) |  | No | Tipo de documento |
| folio | bigint |  | Sí | Folio asignado |
| clave_operacion | uuid | UK | No | Evita emisión duplicada |
| neto | numeric(12,2) |  | No | Monto neto |
| iva | numeric(12,2) |  | No | IVA |
| total | numeric(12,2) |  | No | Total |
| estado | varchar(20) |  | No | Estado ante el proveedor |

Tabla H.9

Despacho: Salida de productos

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| pedido_id | bigint | FK | No | Pedido |
| fecha | date |  | No | Fecha de despacho |
| medio | varchar(30) |  | No | Courier, ruta propia o retiro |
| seguimiento | varchar(60) |  | Sí | Código de seguimiento |
| estado | varchar(20) |  | No | Estado de la entrega |

Tabla H.10

LineaDespacho: Cantidades de cada despacho

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| despacho_id | bigint | FK | No | Despacho |
| linea_pedido_id | bigint | FK | No | Línea de pedido |
| lote_id | bigint | FK | No | Lote despachado |
| cantidad | integer |  | No | Correas despachadas |

Tabla H.11

Devolucion: Reclamos y devoluciones

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| linea_despacho_id | bigint | FK | No | Línea despachada |
| cantidad | integer |  | No | Correas devueltas |
| motivo | varchar(200) |  | No | Causa |
| resolucion | varchar(100) |  | Sí | Solución |
| fecha | date |  | No | Fecha del reclamo |


## Materiales

Tabla H.12

Material: Cuero, hebillas e insumos

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| codigo | varchar(20) | UK | No | Código interno |
| nombre | varchar(100) |  | No | Nombre |
| tipo | varchar(30) |  | No | Cuero, hebilla, remache, hilo o tinte |
| color | varchar(20) |  | Sí | Color del material |
| unidad | varchar(10) |  | No | Piel, unidad u otra |
| stock_fisico | numeric(12,2) |  | No | Saldo físico |
| stock_reservado | numeric(12,2) |  | No | Saldo comprometido |
| punto_reorden | numeric(12,2) |  | No | Nivel de alerta |
| tope_mensual | numeric(12,2) |  | Sí | Límite del proveedor |

Tabla H.13

ListaMateriales: Receta versionada de una variante

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| variante_id | bigint | FK | No | Variante |
| version | integer |  | No | Versión |
| vigente_desde | date |  | No | Inicio de vigencia |
| activa | boolean |  | No | Versión en uso |

Tabla H.14

LineaLista: Componente de una lista

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| lista_id | bigint | FK | No | Lista de materiales |
| material_id | bigint | FK | No | Material |
| cantidad | numeric(10,4) |  | No | Cantidad por correa |
| holgura_pct | numeric(5,2) |  | No | Holgura aplicada |

Tabla H.15

Reserva: Material comprometido para un pedido

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| pedido_id | bigint | FK | No | Pedido |
| material_id | bigint | FK | No | Material |
| cantidad | numeric(12,2) |  | No | Cantidad reservada |
| estado | varchar(20) |  | No | Vigente, consumida o liberada |
| creada_en | timestamptz |  | No | Fecha de creación |

Tabla H.16

MovimientoInventario: Historial de entradas, consumos y ajustes

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| material_id | bigint | FK | No | Material |
| usuario_id | bigint | FK | No | Responsable |
| tipo | varchar(20) |  | No | Entrada, consumo, ajuste o merma |
| cantidad | numeric(12,2) |  | No | Cantidad con signo |
| referencia | varchar(60) |  | Sí | Documento u operación |
| motivo | varchar(200) |  | Sí | Obligatorio en ajustes |
| clave_operacion | uuid | UK | No | Evita duplicados |

Tabla H.17

Proveedor: Empresas que abastecen

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| rut | varchar(12) | UK | Sí | RUT |
| nombre | varchar(150) |  | No | Nombre |
| condicion_pago | varchar(50) |  | No | Contado o crédito |
| cupo_credito | numeric(12,2) |  | Sí | Cupo otorgado |

Tabla H.18

ProveedorMaterial: Condiciones de compra de un material

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| proveedor_id | bigint | FK | No | Proveedor |
| material_id | bigint | FK | No | Material |
| plazo_dias | integer |  | No | Plazo normal |
| plazo_peak_dias | integer |  | No | Plazo en temporada alta |
| lote_minimo | numeric(12,2) |  | No | Compra mínima |
| precio_neto | numeric(12,2) |  | No | Precio vigente |
| es_respaldo | boolean |  | No | Proveedor alternativo |

Tabla H.19

OrdenCompra: Compra emitida a un proveedor

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| numero | bigint | UK | No | Correlativo |
| proveedor_id | bigint | FK | No | Proveedor |
| aprobado_por | bigint | FK | No | Usuario que aprobó |
| estado | varchar(20) |  | No | Estado |
| fecha_estimada | date |  | Sí | Llegada esperada |

Tabla H.20

LineaCompra: Detalle de una orden de compra

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| orden_compra_id | bigint | FK | No | Orden |
| material_id | bigint | FK | No | Material |
| cantidad | numeric(12,2) |  | No | Cantidad pedida |
| cantidad_recibida | numeric(12,2) |  | No | Cantidad aceptada |
| precio_neto | numeric(12,2) |  | No | Precio |

Tabla H.21

Proyeccion: Demanda calculada por período

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| producto_id | bigint | FK | No | Producto |
| periodo | date |  | No | Mes proyectado |
| demanda | numeric(12,2) |  | No | Cantidad proyectada |
| error_pct | numeric(5,2) |  | Sí | Error observado |

Tabla H.22

Alerta: Aviso de riesgo de abastecimiento

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| material_id | bigint | FK | No | Material |
| tipo | varchar(30) |  | No | Reorden, quiebre o tope |
| fecha_quiebre | date |  | Sí | Fecha estimada |
| estado | varchar(20) |  | No | Abierta o cerrada |


## Producción

Tabla H.23

Estacion: Etapa del proceso productivo

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| nombre | varchar(50) | UK | No | Nombre |
| orden | integer |  | No | Secuencia |
| responsable_id | bigint | FK | Sí | Usuario responsable |
| activa | boolean |  | No | Disponible |

Tabla H.24

TiempoEstandar: Tiempo por estación y producto

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| estacion_id | bigint | FK | No | Estación |
| producto_id | bigint | FK | No | Producto |
| minutos_100u | numeric(8,2) |  | No | Minutos por 100 correas |
| preparacion_min | numeric(8,2) |  | No | Preparación por pedido |
| vigente_desde | date |  | No | Inicio de vigencia |

Tabla H.25

Calendario: Excepciones de disponibilidad

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| estacion_id | bigint | FK | Sí | Estación afectada |
| fecha | date |  | No | Día |
| minutos_disponibles | integer |  | No | Capacidad del día |
| motivo | varchar(100) |  | Sí | Ausencia, feriado o falla |

Tabla H.26

OrdenTrabajo: Instrucción de fabricación de un pedido

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| numero | bigint | UK | No | Correlativo |
| pedido_id | bigint | FK | No | Pedido |
| estado | varchar(20) |  | No | Estado |
| clave_operacion | uuid | UK | No | Evita doble creación |

Tabla H.27

Lote: Unidad física de trabajo

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| orden_id | bigint | FK | No | Orden de trabajo |
| variante_id | bigint | FK | No | Variante |
| codigo_qr | uuid | UK | No | Código opaco del lote |
| cantidad | integer |  | No | Correas del lote |
| estado | varchar(20) |  | No | Estado |

Tabla H.28

RegistroAvance: Inicio o término en una estación

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| lote_id | bigint | FK | No | Lote |
| estacion_id | bigint | FK | No | Estación |
| usuario_id | bigint | FK | No | Operario |
| clave_cliente | uuid | UK | No | Clave generada en la tablet |
| tipo | varchar(10) |  | No | Inicio o término |
| cantidad | integer |  | No | Correas procesadas |
| ocurrido_en | timestamptz |  | No | Hora en la tablet |
| recibido_en | timestamptz |  | No | Hora en el servidor |

Tabla H.29

Defecto: Fallas y mermas

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| lote_id | bigint | FK | No | Lote |
| estacion_id | bigint | FK | No | Estación |
| usuario_id | bigint | FK | No | Responsable del registro |
| clave_cliente | uuid | UK | No | Clave generada en la tablet |
| causa | varchar(50) |  | No | Causa |
| cantidad | integer |  | No | Correas afectadas |
| resolucion | varchar(20) |  | No | Reparar o descartar |

Tabla H.30

PlanCorte: Sugerencia de corte de una orden

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| orden_id | bigint | FK | No | Orden de trabajo |
| pieles_estimadas | numeric(8,2) |  | No | Consumo estimado |
| retazo_pct | numeric(5,2) |  | No | Retazo estimado |

Tabla H.31

ColumnaCorte: Combinación de tiras por columna

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| plan_id | bigint | FK | No | Plan |
| largo_a_cm | integer |  | No | Primer largo |
| largo_b_cm | integer |  | Sí | Segundo largo |
| cantidad | integer |  | No | Columnas de este tipo |


## Seguridad

Tabla H.32

Usuario: Personas con acceso

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| correo | varchar(150) | UK | No | Identificador de ingreso |
| nombre | varchar(120) |  | No | Nombre |
| rol | varchar(20) |  | No | Rol del sistema |
| cliente_id | bigint | FK | Sí | Cliente asociado |
| activo | boolean |  | No | Acceso vigente |

Tabla H.33

Bitacora: Registro de acciones críticas

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| usuario_id | bigint | FK | No | Responsable |
| accion | varchar(50) |  | No | Acción |
| entidad | varchar(50) |  | No | Tabla afectada |
| entidad_id | bigint |  | No | Registro afectado |
| motivo | varchar(200) |  | Sí | Justificación |
| creado_en | timestamptz |  | No | Fecha y hora |

Tabla H.34

Conflicto: Registros rechazados al sincronizar

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| clave_cliente | uuid | UK | No | Clave del registro |
| lote_id | bigint | FK | Sí | Lote |
| detalle | text |  | No | Causa |
| estado | varchar(20) |  | No | Abierto o resuelto |

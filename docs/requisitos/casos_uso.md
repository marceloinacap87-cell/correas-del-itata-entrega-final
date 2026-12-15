# Casos de uso (28)

Fuente: Informe 2, sección 4.2 y Anexo G. Cada caso indica el escenario de aceptación que lo verifica (ver requisitos.md).

| Caso | Nombre | Actor | Historias |
|---|---|---|---|
| CU-01 | Solicitar pedido | Cliente empresa | HU-02, HU-03 |
| CU-02 | Consultar estado | Cliente empresa | HU-04 |
| CU-03 | Registrar pedido | Administración | HU-01, HU-05 |
| CU-04 | Evaluar pedido | Dueño | HU-09, HU-24 |
| CU-05 | Calcular fecha | Sistema, incluido | HU-23 |
| CU-06 | Aprobar fecha | Dueño | HU-25 |
| CU-07 | Reservar materiales | Sistema, incluido | HU-11 |
| CU-08 | Simular pedido urgente | Dueño | HU-26 |
| CU-09 | Cambiar o cancelar pedido | Dueño | HU-27, HU-28 |
| CU-10 | Proyectar demanda | Dueño | HU-19, HU-20 |
| CU-11 | Revisar alertas | Dueño | HU-14, HU-16 |
| CU-12 | Aprobar compra sugerida | Dueño | HU-15 |
| CU-13 | Recibir materiales | Administración | HU-10, HU-17 |
| CU-14 | Generar orden y lotes | Dueño | HU-31 |
| CU-15 | Imprimir QR | Administración | HU-32 |
| CU-16 | Sugerir corte | Dueño | HU-34 |
| CU-17 | Registrar avance | Operario | HU-33 |
| CU-18 | Trabajar sin conexión | Operario, extensión | HU-41, HU-42 |
| CU-19 | Registrar defecto | Operario | HU-36 |
| CU-20 | Comprar en tienda | Consumidor | HU-43 |
| CU-21 | Pagar con Webpay | Consumidor y Webpay | HU-44 |
| CU-22 | Emitir documento tributario | Administración y OpenFactura | HU-45 a HU-50 |
| CU-23 | Registrar despacho | Administración | HU-38 |
| CU-24 | Controlar cobranza | Administración | HU-52 |
| CU-25 | Exportar información contable | Administración y contador | HU-53 |
| CU-26 | Ver indicadores | Dueño | HU-56, HU-57 |
| CU-27 | Comparar con y sin sistema | Dueño | HU-58 |
| CU-28 | Administrar usuarios | Dueño | HU-54 |

## CU-01 Solicitar pedido

- Actor: Cliente empresa
- Objetivo: Enviar una solicitud sin depender de mensajes
- Precondición: Cliente autenticado y con productos disponibles
- Flujo principal: 1. El cliente abre el portal. 2. Selecciona producto, color, largo y cantidad. 3. Revisa el carro y la fecha estimada. 4. Envía la solicitud. 5. El sistema asigna número correlativo y estado pendiente de revisión.
- Alternativas: Si la cantidad es menor que 50 correas, el sistema informa el pedido mínimo. Si se pierde la conexión, la solicitud no se registra y el cliente debe reintentar.
- Postcondición: Solicitud registrada, sin fecha confirmada.
- Verificación: CA-01

## CU-02 Consultar estado

- Actor: Cliente empresa
- Objetivo: Conocer el avance de sus pedidos sin llamar
- Precondición: Cliente autenticado
- Flujo principal: 1. El cliente abre sus pedidos. 2. El sistema muestra solo los pedidos de ese cliente. 3. El cliente selecciona uno. 4. El sistema muestra estado, fecha comprometida y entregas.
- Alternativas: Si intenta abrir un pedido ajeno, el acceso se rechaza y queda registrado.
- Postcondición: El cliente visualiza su información, sin costos ni datos de otros clientes.
- Verificación: CA-09

## CU-03 Registrar pedido

- Actor: Administración
- Objetivo: Registrar pedidos recibidos por teléfono, WhatsApp o presencialmente
- Precondición: Usuario administrativo autenticado
- Flujo principal: 1. Selecciona o crea el cliente. 2. Indica canal, productos y cantidades. 3. Registra abono si corresponde. 4. El sistema asigna número correlativo. 5. El pedido queda pendiente de revisión.
- Alternativas: En encargos de consumidores, el sistema los agrupa en el lote semanal y controla el cupo. Si faltan datos obligatorios, no permite guardar.
- Postcondición: Pedido registrado en la lista común.
- Verificación: CA-01

## CU-04 Evaluar pedido

- Actor: Dueño
- Objetivo: Obtener una recomendación sobre una solicitud
- Precondición: Pedido registrado; productos, tiempos y materiales configurados
- Flujo principal: 1. El dueño abre la solicitud. 2. El sistema calcula materiales y saldo disponible. 3. Programa el pedido en la cola. 4. Verifica topes de proveedor y cupo. 5. Muestra fecha, limitante, margen y alternativas.
- Alternativas: Si falta material, muestra la compra requerida y su efecto en la fecha. Si faltan parámetros, indica cuáles.
- Postcondición: La evaluación queda registrada y no modifica el stock.
- Verificación: CA-02, CA-03, RNF-03

## CU-05 Calcular fecha

- Actor: Sistema, incluido en CU-04 y CU-08
- Objetivo: Determinar una fecha factible
- Precondición: Existen tiempos, calendario y cola de trabajo
- Flujo principal: 1. Obtiene tiempos por estación. 2. Considera preparación y secado. 3. Ubica el pedido en la cola con capacidad finita. 4. Agrega el plazo de reposición si falta material. 5. Entrega fecha y limitante.
- Alternativas: Si un parámetro falta o la capacidad no alcanza en el horizonte definido, informa la causa y no entrega una fecha.
- Postcondición: Fecha calculada sin modificar la programación vigente.
- Verificación: CA-02, CA-03, RNF-03

## CU-06 Aprobar fecha

- Actor: Dueño
- Objetivo: Confirmar la propuesta y reservar lo necesario
- Precondición: Pedido evaluado
- Flujo principal: 1. El dueño revisa la recomendación. 2. Aprueba o ajusta la fecha. 3. El sistema vuelve a comprobar el saldo. 4. Reserva los materiales en una transacción. 5. Deja la propuesta lista para comunicar.
- Alternativas: Si el saldo cambió, rechaza la reserva y solicita una nueva evaluación. Si excede el cupo, exige autorización.
- Postcondición: Stock disponible actualizado y aprobación registrada.
- Verificación: CA-05, CA-10

## CU-07 Reservar materiales

- Actor: Sistema, incluido en CU-06
- Objetivo: Separar el material de un pedido aprobado
- Precondición: Fecha aprobada y saldo disponible suficiente
- Flujo principal: 1. Inicia una transacción. 2. Bloquea los saldos afectados. 3. Comprueba el disponible. 4. Registra la reserva. 5. Confirma la transacción.
- Alternativas: Si otro usuario reservó antes, se revierte la operación y se solicita una nueva evaluación. Si el cliente rechaza o no responde, la reserva se libera.
- Postcondición: Reserva vigente; el stock disponible nunca queda negativo.
- Verificación: CA-05, RNF-06

## CU-08 Simular pedido urgente

- Actor: Dueño
- Objetivo: Conocer el efecto de adelantar un pedido
- Precondición: Existen pedidos programados
- Flujo principal: 1. El dueño indica pedido y prioridad. 2. El sistema recalcula la cola en memoria. 3. Compara fechas nuevas y vigentes. 4. Muestra pedidos afectados y días de atraso.
- Alternativas: Si decide aplicar el cambio, debe registrar el motivo y aprobarlo.
- Postcondición: Sin aplicación, ningún dato cambia.
- Verificación: CA-04

## CU-09 Cambiar o cancelar pedido

- Actor: Dueño
- Objetivo: Modificar un compromiso con historial
- Precondición: Pedido aprobado y no entregado por completo
- Flujo principal: 1. Selecciona el pedido. 2. Indica el cambio y el motivo. 3. El sistema evalúa el efecto. 4. El dueño confirma. 5. Se actualizan fechas y reservas. 6. Se avisa a los afectados.
- Alternativas: Si existe material consumido, solo libera lo no usado. Si ya está terminado, se trata como devolución o ajuste comercial.
- Postcondición: Cambio registrado sin borrar el historial.
- Verificación: CA-08

## CU-10 Proyectar demanda

- Actor: Dueño
- Objetivo: Anticipar la demanda de los próximos meses
- Precondición: Existen al menos 24 meses de historial
- Flujo principal: 1. Selecciona período y productos. 2. El sistema calcula promedio móvil ponderado e índice estacional. 3. Muestra la proyección y su error. 4. Traduce la demanda en materiales y capacidad.
- Alternativas: Si el historial es insuficiente, informa la limitación. El dueño puede crear escenarios con otros valores.
- Postcondición: Proyección disponible para abastecimiento y temporada.
- Verificación: CA-11

## CU-11 Revisar alertas

- Actor: Dueño
- Objetivo: Conocer riesgos de falta de material
- Precondición: Materiales con punto de reorden definido
- Flujo principal: 1. El sistema revisa saldos y proyección. 2. Genera alertas por material. 3. El dueño abre una alerta. 4. Visualiza fecha estimada de quiebre, pedidos afectados y compra sugerida.
- Alternativas: Si una hebilla de fragua supera el tope mensual, la alerta lo indica como restricción del proveedor.
- Postcondición: Alerta revisada o convertida en compra.
- Verificación: CA-02, CA-11

## CU-12 Aprobar compra sugerida

- Actor: Dueño
- Objetivo: Decidir una compra con respaldo
- Precondición: Material bajo el punto de reorden
- Flujo principal: 1. El sistema muestra cantidad, proveedor, costo, plazo y entregas. 2. El dueño revisa y aprueba. 3. La administración recibe la compra para emitir la orden.
- Alternativas: Si no cabe en bodega o supera el crédito, propone dividir entregas. El dueño puede descartar la sugerencia.
- Postcondición: Compra aprobada o descartada con registro.
- Verificación: CA-03, CA-11

## CU-13 Recibir materiales

- Actor: Administración
- Objetivo: Registrar lo que llega y su condición
- Precondición: Orden de compra emitida
- Flujo principal: 1. Selecciona la orden. 2. Registra cantidades recibidas. 3. Marca conformidad. 4. El sistema actualiza stock y deuda con el proveedor.
- Alternativas: Si hay diferencia o falla, registra motivo y cantidad aceptada. Si no existe orden, solicita un ajuste autorizado.
- Postcondición: Stock físico y compra actualizados.
- Verificación: CA-03

## CU-14 Generar orden y lotes

- Actor: Dueño
- Objetivo: Convertir un pedido en trabajo identificable
- Precondición: Pedido aceptado por el cliente
- Flujo principal: 1. El sistema propone lotes. 2. El dueño revisa cantidades y prioridad. 3. Confirma. 4. El sistema crea la orden y sus lotes.
- Alternativas: Si la operación se repite por una falla de red, el sistema no genera una segunda orden.
- Postcondición: Orden vinculada al pedido.
- Verificación: CA-07

## CU-15 Imprimir QR

- Actor: Administración
- Objetivo: Identificar físicamente cada lote
- Precondición: Lote creado
- Flujo principal: 1. Selecciona el lote. 2. El sistema genera una etiqueta con código opaco y datos mínimos. 3. La administración imprime. 4. Registra la impresión.
- Alternativas: Si la etiqueta se daña, puede reimprimir el mismo código sin crear otro lote.
- Postcondición: Lote identificado.
- Verificación: CA-06

## CU-16 Sugerir corte

- Actor: Dueño
- Objetivo: Aprovechar mejor las pieles
- Precondición: Orden con productos, colores y largos definidos
- Flujo principal: 1. El sistema agrupa por color y ancho. 2. Combina largos que cumplen la regla de 250 cm. 3. Estima pieles y retazos. 4. El dueño revisa y publica el plan.
- Alternativas: Si una piel presenta fallas, el operario registra el rendimiento real y el sistema ajusta el consumo.
- Postcondición: Plan de corte disponible para el lote.
- Verificación: CA-12

## CU-17 Registrar avance

- Actor: Operario
- Objetivo: Informar el estado de un lote
- Precondición: Lote con QR y operario autenticado
- Flujo principal: 1. Escanea el QR. 2. Selecciona su estación si es necesario. 3. Registra inicio o término y cantidad. 4. El sistema actualiza el avance y las fechas.
- Alternativas: Si no hay señal, continúa con CU-18. Si la cantidad supera lo disponible, el sistema la rechaza.
- Postcondición: Avance registrado en máximo tres toques.
- Verificación: CA-06, RNF-04

## CU-18 Trabajar sin conexión

- Actor: Operario
- Objetivo: Registrar avance durante un corte de señal
- Precondición: Sesión iniciada y datos del lote disponibles en la tablet
- Flujo principal: 1. El operario escanea el QR. 2. Registra inicio o término. 3. La PWA guarda el registro con clave única. 4. Muestra que está pendiente. 5. Al volver la red, lo envía. 6. El servidor valida y confirma.
- Alternativas: Si la clave ya existe, el servidor no repite la operación. Si el lote cambió, marca un conflicto para revisión.
- Postcondición: Registro aplicado una sola vez.
- Verificación: CA-06, CA-07, RNF-05

## CU-19 Registrar defecto

- Actor: Operario
- Objetivo: Identificar pérdidas y causas
- Precondición: Lote en proceso
- Flujo principal: 1. Escanea el QR. 2. Selecciona causa y cantidad. 3. Indica si se repara o se descarta. 4. El sistema descuenta material y actualiza el lote.
- Alternativas: Sin conexión, el registro entra a la cola local. Si afecta la fecha, se avisa al dueño.
- Postcondición: Defecto vinculado a lote y estación.
- Verificación: CA-17

## CU-20 Comprar en tienda

- Actor: Consumidor
- Objetivo: Hacer un encargo desde la tienda
- Precondición: Producto publicado y cupo semanal disponible
- Flujo principal: 1. Elige variante y cantidad. 2. Revisa plazo y condiciones. 3. Ingresa datos de entrega. 4. Selecciona abono o pago total. 5. Continúa al pago.
- Alternativas: Si el cupo semanal está completo, informa el siguiente plazo. Si cancela el pago, el encargo no se confirma.
- Postcondición: Encargo pendiente de pago.
- Verificación: CA-14

## CU-21 Pagar con Webpay

- Actor: Consumidor y Webpay
- Objetivo: Pagar sin que la empresa reciba datos de tarjeta
- Precondición: Encargo creado
- Flujo principal: 1. El sistema crea la transacción. 2. Redirige a Webpay. 3. El consumidor paga. 4. Webpay devuelve el token. 5. El servidor confirma la transacción. 6. Registra el pago y confirma el encargo.
- Alternativas: Si la respuesta no está autorizada, se anula o se adultera, el encargo no se confirma.
- Postcondición: Pago vinculado al encargo.
- Verificación: CA-14, RNF-11

## CU-22 Emitir documento tributario

- Actor: Administración y OpenFactura
- Objetivo: Generar un documento desde un pedido
- Precondición: Entrega o venta registrada; datos tributarios completos
- Flujo principal: 1. La administración selecciona el pedido. 2. El sistema arma el documento. 3. Lo envía al proveedor con clave única. 4. Guarda folio y estado.
- Alternativas: Si el proveedor rechaza, muestra el motivo. Si no responde, reintenta sin duplicar.
- Postcondición: Documento vinculado al pedido y a su estado.
- Verificación: CA-13

## CU-23 Registrar despacho

- Actor: Administración
- Objetivo: Registrar entregas totales o parciales
- Precondición: Cantidad terminada disponible
- Flujo principal: 1. Selecciona pedido y cantidad. 2. Indica medio de entrega y bultos. 3. Registra guía y seguimiento. 4. El sistema actualiza pendiente y estado.
- Alternativas: Si la cantidad supera lo terminado, se rechaza. Si la entrega falla, se registra el motivo.
- Postcondición: Entrega registrada.
- Verificación: CA-16

## CU-24 Controlar cobranza

- Actor: Administración
- Objetivo: Conocer saldos y atrasos
- Precondición: Existen ventas o abonos
- Flujo principal: 1. Abre la cartera. 2. El sistema muestra saldos, vencimientos y cupo. 3. Registra pagos. 4. Actualiza la deuda del cliente.
- Alternativas: Si el cliente supera su cupo, avisa antes de aprobar nuevos pedidos.
- Postcondición: Saldo actualizado.
- Verificación: CA-10

## CU-25 Exportar información contable

- Actor: Administración y contador
- Objetivo: Entregar información mensual completa
- Precondición: Período con ventas o compras
- Flujo principal: 1. Selecciona período. 2. El sistema valida documentos pendientes. 3. Genera el archivo. 4. La administración lo entrega al contador.
- Alternativas: Si faltan documentos, los lista antes de generar el archivo.
- Postcondición: Archivo generado y registrado.
- Verificación: Prueba funcional del archivo

## CU-26 Ver indicadores

- Actor: Dueño
- Objetivo: Medir la operación
- Precondición: Existen datos del período
- Flujo principal: 1. Selecciona período. 2. El sistema calcula los indicadores. 3. Muestra base, valor actual y meta. 4. El dueño revisa el detalle.
- Alternativas: Si falta información, marca el indicador como incompleto.
- Postcondición: Indicadores consultados.
- Verificación: CA-15

## CU-27 Comparar con y sin sistema

- Actor: Dueño
- Objetivo: Evaluar el efecto de la solución
- Precondición: Serie anual de pedidos y parámetros cargados
- Flujo principal: 1. Selecciona la serie. 2. El sistema repite los pedidos con las reglas actuales y con los motores. 3. Calcula indicadores en ambos escenarios. 4. Muestra diferencias.
- Alternativas: Si cambian los parámetros, permite repetir la comparación y conservar cada resultado.
- Postcondición: Comparación disponible como evidencia.
- Verificación: CA-15

## CU-28 Administrar usuarios

- Actor: Dueño
- Objetivo: Controlar el acceso
- Precondición: Usuario con rol de dueño y segundo factor
- Flujo principal: 1. Crea o modifica un usuario. 2. Asigna rol. 3. Activa o revoca el acceso. 4. El sistema registra la acción.
- Alternativas: Si una tablet se pierde, revoca sus sesiones. Si se delega una aprobación, registra plazo y responsable.
- Postcondición: Permisos actualizados y auditados.
- Verificación: CA-09

## CU-29 Motor predictivo

Actor: dueño activo. Elegir fuente y meses cerrados, horizonte y escenario; POST válido calcula y conserva la ejecución; revisar comparación, predicción, conciliación, capacidad y materiales. Alternativas: datos incompletos, clave usada con parámetros distintos o permisos insuficientes. No aplica decisiones. HU87/RF27.

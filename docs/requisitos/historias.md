# Historias de usuario (backlog)

Fuente: Informe 1, sección 3.3.1, más la ampliación del 10-11-2026 (HU-60 a HU-79, Informe 2 §4.2.4). 86 historias: 79 estimadas por 311 puntos; HU-80 a HU-86 por estimar. HU-81 y HU-82 se incorporan el 12-11-2026, antes del nuevo motor. Prioridad MoSCoW. "Incremento" indica dónde se construye cada historia Must (Informe 1, tabla de incrementos). Las Should/Could se agregan solo si sobra capacidad (ver docs/04_HOJA_DE_RUTA.md).

## Pedidos y clientes

Este módulo reemplaza las agendas y los mensajes dispersos por un registro común. La numeración compartida resuelve la duplicidad entre los canales, y el estado “pendiente de revisión” evita que una solicitud se entienda como compromiso. La agrupación de encargos responde a una restricción productiva: un pedido de dos correas no debe interrumpir un lote de empresa.

| ID | Historia | Criterio de aceptación | Necesidad | RF | Prioridad | Puntos | Incremento |
|---|---|---|---|---|---|---|---|
| HU-01 | Como administradora, quiero registrar un pedido de cualquier canal, para tener un único registro | Número correlativo común para todos los canales | N-01 | RF-01 | Must | 3 | I1 (Base, pedidos y catálogo) |
| HU-02 | Como cliente empresa, quiero solicitar un pedido en el portal, para no depender de WhatsApp | Queda pendiente de revisión, sin fecha confirmada | N-01 | RF-01 | Must | 5 | I1 (Base, pedidos y catálogo) |
| HU-03 | Como cliente empresa, quiero armar un pedido en un carro, para pedir varios productos de una vez | Elige producto, color, largo y cantidad, y ve una fecha estimada | N-01 | RF-01 | Must | 5 | I1 (Base, pedidos y catálogo) |
| HU-04 | Como cliente empresa, quiero ver el estado de mis pedidos, para no tener que llamar | Solo ve sus pedidos, nunca costos ni otros clientes | N-01 | RF-01 | Must | 3 | I1 (Base, pedidos y catálogo) |
| HU-05 | Como administradora, quiero agrupar encargos de consumidores en un lote semanal, para no interrumpir pedidos grandes | Respeta el cupo semanal y registra el abono | N-01 | RF-01 | Must | 3 | I1 (Base, pedidos y catálogo) |
| HU-06 | Como administradora, quiero manejar precios por cliente y canal, para cotizar sin errores | Aplica el precio vigente y conserva el precio del pedido | N-12 | RF-16 | Must | 3 | I1 (Base, pedidos y catálogo) |
| HU-07 | Como administradora, quiero guardar los datos tributarios del cliente, para facturar sin errores | Registra RUT, razón social, giro y dirección | N-12 | RF-16 | Must | 2 | I1 (Base, pedidos y catálogo) |

## Materiales y abastecimiento

El núcleo de este módulo es separar stock físico, reservado y disponible, lo que evita repetir el episodio del cuero miel. Sobre esa base se calculan alertas y compras. La proyección de demanda se clasifica como obligatoria porque sostiene la preparación de septiembre y diciembre, mientras el planificador de temporada convierte esa proyección en escenarios de decisión.

| ID | Historia | Criterio de aceptación | Necesidad | RF | Prioridad | Puntos | Incremento |
|---|---|---|---|---|---|---|---|
| HU-08 | Como dueño, quiero mantener una lista de materiales por producto, para calcular consumos | Incluye cantidades, unidad y versión | N-04 | RF-04 | Must | 3 | I1 (Base, pedidos y catálogo) |
| HU-09 | Como dueño, quiero ver los materiales que exige un pedido, para saber si puedo aceptarlo | Calcula por producto e incluye 5 % de holgura en cuero | N-04 | RF-04 | Must | 3 | I1 (Base, pedidos y catálogo) |
| HU-10 | Como administradora, quiero registrar entradas, consumos y ajustes, para conocer el stock real | Cada ajuste exige motivo y usuario | N-04 | RF-05 | Must | 5 | I2 (Inventario y abastecimiento) |
| HU-11 | Como dueño, quiero reservar materiales al aprobar un pedido, para no prometerlos dos veces | Disponible = físico − reservado; nunca queda negativo | N-04 | RF-05 | Must | 5 | I2 (Inventario y abastecimiento) |
| HU-12 | Como dueño, quiero hacer un conteo físico, para corregir diferencias de inventario | Compara conteo y registro, y exige ajuste autorizado | N-04 | RF-05 | Should | 3 | Posterior |
| HU-13 | Como administradora, quiero cargar datos iniciales e historial, para partir con información real del caso | Valida formatos y muestra errores por fila | N-04 | RF-05 | Must | 5 | I1 (Base, pedidos y catálogo) |
| HU-14 | Como dueño, quiero saber cuándo se acabará cada insumo, para comprar a tiempo | Alerta al cruzar el punto de reorden y muestra fecha de quiebre | N-07 | RF-12 | Must | 5 | I2 (Inventario y abastecimiento) |
| HU-15 | Como dueño, quiero una compra sugerida, para saber cuánto comprar | Indica cantidad, proveedor y costo, respetando lotes mínimos | N-07 | RF-12 | Must | 5 | I2 (Inventario y abastecimiento) |
| HU-16 | Como dueño, quiero controlar el tope de hebillas de fragua, para no prometer lo que el proveedor no entrega | Advierte si el pedido supera las 200 unidades mensuales | N-07 | RF-12 | Must | 2 | I2 (Inventario y abastecimiento) |
| HU-17 | Como administradora, quiero crear órdenes de compra y recibir material, para controlar lo que llega | Actualiza stock y registra diferencias de calidad | N-07 | RF-12 | Must | 5 | I2 (Inventario y abastecimiento) |
| HU-18 | Como administradora, quiero controlar pagos y crédito con proveedores, para no exceder el cupo | Muestra deuda, vencimientos y cupo disponible | N-07 | RF-12 | Should | 3 | Posterior |
| HU-19 | Como dueño, quiero una proyección de demanda, para preparar septiembre y diciembre | Usa promedio móvil ponderado con índice estacional y muestra su error | N-07 | RF-12 | Must | 5 | I2 (Inventario y abastecimiento) |
| HU-20 | Como dueño, quiero planificar una temporada con escenarios, para decidir compras y capacidad | Compara escenarios de demanda, bodega y crédito | N-07 | RF-12 | Should | 8 | Posterior |

## Planificación y promesa de fecha

Aquí se concentra la mayor complejidad algorítmica. La fecha sugerida programa cada pedido con capacidad finita, y el evaluador explica la causa de su resultado, por ejemplo una falta de hebillas. El simulador no guarda cambios, de modo que el dueño pueda ver a quién afecta una urgencia antes de decidir. La aprobación sigue siendo humana, ya que la decisión comercial corresponde al dueño.

| ID | Historia | Criterio de aceptación | Necesidad | RF | Prioridad | Puntos | Incremento |
|---|---|---|---|---|---|---|---|
| HU-21 | Como dueño, quiero configurar estaciones y tiempos estándar, para calcular con datos del negocio | Tiempos editables por estación y producto | N-02 | RF-02 | Must | 3 | I3 (Planificación y simulador) |
| HU-22 | Como dueño, quiero configurar calendario, ausencias y máquinas detenidas, para calcular con la capacidad real | Los días no disponibles cambian las fechas calculadas | N-02 | RF-02 | Must | 3 | I3 (Planificación y simulador) |
| HU-23 | Como dueño, quiero una fecha sugerida, para prometer con respaldo | Considera cola, capacidad, secado, materiales y plazo del proveedor | N-02 | RF-02 | Must | 8 | I3 (Planificación y simulador) |
| HU-24 | Como dueño, quiero evaluar un pedido y conocer la causa de su fecha, para decidir si aceptarlo | Muestra limitante, alternativas, margen y cupo del cliente | N-02 | RF-02 | Must | 8 | I3 (Planificación y simulador) |
| HU-25 | Como dueño, quiero aprobar o cambiar la fecha sugerida, para mantener la decisión comercial | Nada se confirma sin aprobación; registra quién y cuándo | N-05 | RF-09 | Must | 2 | I3 (Planificación y simulador) |
| HU-26 | Como dueño, quiero simular un pedido urgente, para ver a quién afecta antes de aceptarlo | Lista pedidos desplazados y días de atraso, sin guardar cambios | N-03 | RF-11 | Must | 8 | I3 (Planificación y simulador) |
| HU-27 | Como dueño, quiero registrar cambios y cancelaciones, para mantener el historial | Exige motivo, libera reservas no consumidas y recalcula fechas | N-05 | RF-09 | Should | 3 | Posterior |
| HU-28 | Como administradora, quiero avisar atrasos y cambios al cliente, para que no se entere al llamar | Envía aviso y registra fecha y destinatario | N-03 | RF-11 | Should | 5 | Posterior |
| HU-29 | Como dueño, quiero recalibrar los tiempos estándar, para mejorar las fechas futuras | Compara tiempo estándar y registrado, y propone el ajuste | N-02 | RF-02 | Should | 5 | Posterior |
| HU-30 | Como dueño, quiero ver el taller y un Gantt, para detectar pedidos en riesgo | Muestra carga por estación y pedidos atrasados | N-02 | RF-02 | Should | 5 | Posterior |

## Producción y corte

Este módulo reemplaza las instrucciones verbales por órdenes y lotes identificados. El registro por QR responde a una restricción de uso: los operarios tienen las manos ocupadas y manchadas, por lo que la acción debe ser breve. La sugerencia de corte se clasifica como obligatoria porque el rendimiento dimensional del cuero forma parte del objetivo del proyecto.

| ID | Historia | Criterio de aceptación | Necesidad | RF | Prioridad | Puntos | Incremento |
|---|---|---|---|---|---|---|---|
| HU-31 | Como dueño, quiero generar órdenes de trabajo desde un pedido aprobado, para reemplazar las instrucciones de palabra | Permite dividir en lotes y no duplica por reintento | N-09 | RF-03 | Must | 3 | I4 (Producción y sin conexión) |
| HU-32 | Como administradora, quiero imprimir un QR por lote, para identificarlo en el taller | Código único vinculado a orden y pedido | N-09 | RF-03 | Must | 3 | I4 (Producción y sin conexión) |
| HU-33 | Como operario, quiero registrar inicio y término en mi estación con el QR, para informar el avance | Guarda fecha, operario y cantidad en un máximo de tres toques | N-09 | RF-06 | Must | 3 | I4 (Producción y sin conexión) |
| HU-34 | Como dueño, quiero una sugerencia de corte por pedido, para aprovechar mejor cada piel | Combina largos y colores, y estima pieles y retazos | N-08 | RF-13 | Must | 5 | I4 (Producción y sin conexión) |
| HU-35 | Como operario, quiero registrar retazos y subproductos, para conocer su aprovechamiento | Registra cantidad y destino | N-08 | RF-13 | Could | 3 | Posterior |

## Calidad, despacho y postventa

El avance, la calidad y el despacho se especifican como historias independientes, porque cada uno tiene un responsable y una prueba distinta. Esta separación permite estimarlas y verificarlas por separado. La historia del lote cierra la trazabilidad, ya que une el reclamo con el pedido, el cuero y las estaciones.

| ID | Historia | Criterio de aceptación | Necesidad | RF | Prioridad | Puntos | Incremento |
|---|---|---|---|---|---|---|---|
| HU-36 | Como operario, quiero registrar defectos y mermas, para controlar calidad y consumo | Registra motivo, cantidad y estación, y descuenta material | N-11 | RF-15 | Must | 3 | I4 (Producción y sin conexión) |
| HU-37 | Como dueño, quiero ver la historia de un lote, para responder ante reclamos | Muestra pedido, materiales, estaciones y despacho | N-11 | RF-15 | Should | 3 | Posterior |
| HU-38 | Como administradora, quiero registrar despachos y entregas parciales, para cerrar el pedido | No permite entregar más de lo terminado | N-09 | RF-07 | Must | 3 | I4 (Producción y sin conexión) |
| HU-39 | Como administradora, quiero gestionar devoluciones y garantías, para resolver reclamos con respaldo | Vincula el reclamo con lote, entrega y documento | N-11 | RF-15 | Should | 5 | Posterior |
| HU-40 | Como administradora, quiero integrar el courier, para seguir los envíos | Registra número de seguimiento y estado | N-12 | RF-07 | Could | 5 | Posterior |

## Trabajo sin conexión

Estas dos historias tienen alta estimación porque involucran almacenamiento local, reintentos y conflictos, aunque la pantalla sea simple. Son obligatorias debido a los cortes del taller. Su valor no se aprecia en una demostración normal, sino en pruebas donde la conexión se interrumpe en el momento de registrar.

| ID | Historia | Criterio de aceptación | Necesidad | RF | Prioridad | Puntos | Incremento |
|---|---|---|---|---|---|---|---|
| HU-41 | Como operario, quiero seguir registrando avance sin señal, para no detener el trabajo | Guarda localmente y muestra los registros pendientes | N-10 | RF-14 | Must | 8 | I4 (Producción y sin conexión) |
| HU-42 | Como operario, quiero que mis registros se sincronicen al volver la señal, para no perder ni duplicar datos | Cada registro tiene identificador único y el servidor resuelve conflictos | N-10 | RF-14 | Must | 8 | I4 (Producción y sin conexión) |

## Venta, pagos y documentos

Este módulo conecta la operación con la venta y el cumplimiento tributario. Los documentos se emiten mediante un proveedor externo en ambiente de prueba, por lo que el proyecto no desarrolla la certificación ante el SII. La historia de estado del documento es obligatoria porque un rechazo o reintento no debe generar un documento duplicado.

| ID | Historia | Criterio de aceptación | Necesidad | RF | Prioridad | Puntos | Incremento |
|---|---|---|---|---|---|---|---|
| HU-43 | Como consumidor, quiero comprar en la tienda con un carro, para hacer un encargo sin escribir por WhatsApp | Selecciona variantes y ve el plazo estimado | N-12 | RF-16 | Must | 5 | I5 (Venta, documentos y comparación) |
| HU-44 | Como consumidor, quiero pagar el abono o el total con Webpay, para confirmar mi encargo | La confirmación se valida desde el servidor | N-12 | RF-16 | Must | 5 | I5 (Venta, documentos y comparación) |
| HU-45 | Como administradora, quiero ver neto, IVA y total, para vincular el pedido con su documento | Cada entrega queda asociada a su documento | N-12 | RF-16 | Must | 2 | I5 (Venta, documentos y comparación) |
| HU-46 | Como administradora, quiero generar la factura desde un pedido, para no digitarla de nuevo | Usa ambiente de prueba y guarda el folio | N-12 | RF-16 | Must | 5 | I5 (Venta, documentos y comparación) |
| HU-47 | Como administradora, quiero emitir una boleta en la venta a consumidor, para cumplir con el documento | Usa ambiente de prueba y guarda el folio | N-12 | RF-16 | Must | 3 | I5 (Venta, documentos y comparación) |
| HU-48 | Como administradora, quiero emitir notas de crédito y débito, para corregir documentos | Referencia el documento original | N-12 | RF-16 | Must | 3 | I5 (Venta, documentos y comparación) |
| HU-49 | Como administradora, quiero emitir guías de despacho, para respaldar los envíos | Vincula guía, pedido y entrega | N-12 | RF-16 | Should | 3 | Posterior |
| HU-50 | Como administradora, quiero ver el estado de los documentos, para corregir rechazos | Muestra rechazos y reintenta sin duplicar | N-12 | RF-16 | Must | 5 | I5 (Venta, documentos y comparación) |
| HU-51 | Como administradora, quiero recibir facturas de proveedores, para vincularlas a compras | Asocia documento y orden de compra | N-12 | RF-16 | Could | 5 | Posterior |
| HU-52 | Como administradora, quiero controlar abonos, pagos y vencimientos, para saber quién debe | Muestra saldo, días de atraso y bloqueo por cupo | N-12 | RF-16 | Should | 3 | Posterior |
| HU-53 | Como administradora, quiero exportar ventas y compras del mes, para entregárselas al contador | Genera archivo por período, sin datos faltantes | N-12 | RF-16 | Should | 2 | Posterior |

## Gestión y control

La historia más importante de este módulo es la comparación con y sin sistema, porque entrega la evidencia de la mejora esperada. El tablero de indicadores da cobertura al requisito de medición y permite seguir la operación durante el año. La bitácora y los roles protegen la autoridad del dueño y la información sensible.

| ID | Historia | Criterio de aceptación | Necesidad | RF | Prioridad | Puntos | Incremento |
|---|---|---|---|---|---|---|---|
| HU-54 | Como dueño, quiero administrar usuarios y roles, para limitar el acceso | Operarios y clientes no ven costos ni márgenes; dueño y administración confirman un código por correo en local/demo (D-51; CA-54.1 a CA-54.4) | N-06 | RF-08 | Must | 3 | I1 (Base, pedidos y catálogo) |
| HU-55 | Como dueño, quiero una bitácora de acciones críticas, para saber quién cambió qué | Registra usuario, fecha, acción y motivo | N-05 | RF-09 | Should | 2 | Posterior |
| HU-56 | Como dueño, quiero un tablero de indicadores, para medir la operación | Muestra cumplimiento, tiempos, utilización e inventario | N-13 | RF-10 | Should | 5 | Posterior |
| HU-57 | Como dueño, quiero conocer el costo real de cada pedido, para saber cuánto gané | Muestra materiales consumidos y horas registradas | N-13 | RF-10 | Should | 3 | Posterior |
| HU-58 | Como dueño, quiero comparar la operación con y sin sistema, para demostrar la mejora | Repite un año de pedidos y compara indicadores | N-13 | RF-17 | Must | 8 | I5 (Venta, documentos y comparación) |
| HU-59 | Como administradora, quiero atender solicitudes sobre datos personales, para cumplir la normativa | Permite consultar, corregir y registrar la solicitud | N-06 | RF-08 | Should | 3 | Posterior |

## Sitio público, cuentas de clientes y paneles

Este módulo se agregó el 10-11-2026, a pedido del dueño, cuando el sitio se publicó como Talabartería Chillán. La portada y el catálogo pasan a ser públicos y administrables desde el propio sistema. Los clientes tienen un acceso propio, con registro al por menor o mayorista; el mayorista queda pendiente hasta que el dueño lo aprueba, porque una cuenta de empresa da acceso a precios especiales y crédito. Los trabajadores mantienen un acceso separado; el dueño y administración tienen segundo paso de verificación, y cada rol llega a un panel con sus tareas. Solo se venden en línea los productos que el taller puede programar: el resto se cotiza.

| ID | Historia | Criterio de aceptación | Necesidad | RF | Prioridad | Puntos | Incremento |
|---|---|---|---|---|---|---|---|
| HU-60 | Como dueño, quiero configurar los datos de contacto, el horario y los textos del sitio, para mantenerlos sin programar | Edita WhatsApp, teléfono, correo, redes, dirección, horario, portada, presentación y pie; cada cambio queda en la bitácora | N-01 | RF-18 | Must | 3 | I6 (Sitio público, cuentas y paneles) |
| HU-61 | Como dueño, quiero administrar las categorías y los productos del catálogo web, para decidir qué se muestra | Crea, ordena, publica u oculta categorías y productos con descripción y fotos | N-01 | RF-18 | Must | 5 | I6 (Sitio público, cuentas y paneles) |
| HU-62 | Como dueño, quiero definir si un producto se vende en línea o se cotiza, para no prometer lo que el taller no programa | Solo se vende en línea un producto con variantes, precio vigente, lista de materiales y tiempos estándar; los demás muestran un rango o "cotización personalizada" | N-02 | RF-18 | Must | 3 | I6 (Sitio público, cuentas y paneles) |
| HU-63 | Como dueño, quiero subir fotos de productos y el video de portada, para presentar la empresa | Acepta solo imágenes válidas bajo un tamaño máximo, quita los metadatos y genera miniaturas | N-01 | RF-18 | Must | 3 | I6 (Sitio público, cuentas y paneles) |
| HU-64 | Como dueño, quiero mantener los colores de cuero como una lista editable, para ofrecer colores nuevos sin cambiar el sistema | Un color nuevo queda disponible para crear variantes y los existentes no se borran | N-04 | RF-04 | Should | 2 | Posterior |
| HU-65 | Como visitante, quiero ver la presentación de la empresa y el catálogo sin iniciar sesión, para conocer los productos | Portada, catálogo con filtros, presentación y contacto se ven sin cuenta, en computador y en teléfono | N-01 | RF-18 | Must | 5 | I6 (Sitio público, cuentas y paneles) |
| HU-66 | Como visitante, quiero contactar a la empresa por WhatsApp, teléfono o correo desde el sitio, para consultar o cotizar | Los enlaces se generan desde la configuración y abren la aplicación correspondiente | N-01 | RF-18 | Must | 1 | I6 (Sitio público, cuentas y paneles) |
| HU-67 | Como visitante, quiero leer la política de privacidad y los términos de venta, para conocer mis derechos | Páginas públicas editables que incluyen el tratamiento de datos personales y el derecho a retracto | N-06 | RF-18 | Must | 2 | I6 (Sitio público, cuentas y paneles) |
| HU-68 | Como dueño, quiero que el sitio se muestre bien en buscadores y al compartir un enlace, para atraer clientes | Cada página pública tiene título y descripción; existen Open Graph, robots.txt y sitemap.xml | N-01 | RF-18 | Could | 2 | Posterior |
| HU-69 | Como visitante, quiero crear una cuenta de cliente con correo y clave o con Google, para comprar en la tienda | Verifica el correo, o lo toma verificado de Google; el registro nunca otorga un rol interno | N-06 | RF-19 | Must | 5 | I6 (Sitio público, cuentas y paneles) |
| HU-70 | Como empresa, quiero solicitar una cuenta mayorista con los datos de mi empresa, para comprar al por mayor | Valida el RUT y los datos tributarios; la cuenta queda pendiente y no ve precios mayoristas ni puede pedir | N-01 | RF-19 | Must | 5 | I6 (Sitio público, cuentas y paneles) |
| HU-71 | Como dueño, quiero aprobar o rechazar las solicitudes de cuentas mayoristas, para controlar quién compra con precio especial y crédito | Al aprobar asigna categoría, plazo, cupo y precios; al rechazar exige motivo; avisa al solicitante y registra la decisión en la bitácora | N-05 | RF-19 | Must | 3 | I6 (Sitio público, cuentas y paneles) |
| HU-72 | Como cliente, quiero un acceso separado del de los trabajadores, para usar solo lo que me corresponde | Un cliente no entra por el acceso de trabajadores ni un trabajador por el de clientes; ambos rechazos usan el mismo mensaje genérico; segundo paso por correo para dueño y administración en local/demo (D-51; CA-72.1 a CA-72.3) | N-06 | RF-19 | Must | 3 | I6 (Sitio público, cuentas y paneles) |
| HU-73 | Como visitante, quiero armar el carro sin cuenta e iniciar sesión solo al pagar, para no perder lo que elegí | El carro se conserva al ingresar o crear la cuenta; sin sesión no se puede pagar | N-12 | RF-19 | Must | 3 | I6 (Sitio público, cuentas y paneles) |
| HU-74 | Como consumidor, quiero ver mis encargos y guardar mis datos de entrega, para volver a comprar más rápido | Ve solo sus encargos y su estado, y los datos de entrega quedan guardados para la próxima compra | N-01 | RF-19 | Should | 3 | Posterior |
| HU-75 | Como operario, quiero entrar directo a la pantalla del taller, para registrar avances sin buscar menús | Al ingresar ve sus lotes y el lector de QR, sin precios ni clientes | N-09 | RF-20 | Must | 2 | I6 (Sitio público, cuentas y paneles) |
| HU-76 | Como administradora, quiero un panel del día con mis tareas pendientes, para no olvidar despachos, cobros ni documentos | Muestra pedidos por revisar, despachos y documentos del día, cobranza vencida, recepciones esperadas, alertas de material y pagos por conciliar | N-05 | RF-20 | Must | 5 | I6 (Sitio público, cuentas y paneles) |
| HU-77 | Como dueño, quiero un panel con lo que espera mi decisión y los indicadores clave, para decidir a tiempo | Muestra propuestas, cuentas mayoristas, ajustes y compras por aprobar, conflictos del taller, OTIF, carga del taller y ventas del mes | N-13 | RF-20 | Must | 5 | I6 (Sitio público, cuentas y paneles) |
| HU-78 | Como trabajador, quiero un menú agrupado por área, para encontrar las pantallas que uso | Cada rol ve solo las áreas que le corresponden | N-06 | RF-20 | Should | 2 | Posterior |
| HU-79 | Como dueño, quiero cargar un catálogo de prueba, para revisar el sitio antes de publicar los productos reales | Los datos quedan marcados como prueba y se pueden retirar sin afectar los productos reales | N-01 | RF-18 | Should | 1 | Posterior |

## Protección de datos y servicios Google

Ampliación solicitada el 11-11-2026. Estado: **controles técnicos locales implementados; cierre empresarial, jurídico y operativo pendiente**. HU-80 amplía HU-59, HU-67 y HU-69; no las reemplaza ni acredita por sí sola cumplimiento legal. Estimación pendiente, sin alterar los puntos de las historias anteriores. La matriz de implementación y sus límites se encuentra en `docs/PRIVACIDAD_HU80.md`.

| ID | Historia | Criterio de aceptación | Necesidad | RF | Prioridad | Puntos | Incremento |
|---|---|---|---|---|---|---|---|
| HU-80 | Como cliente, quiero conocer y controlar el tratamiento de mis datos, incluidos los obtenidos al ingresar con Google, para ejercer mis derechos y usar el sitio con información clara | Política versionada, evidencia de aceptación, solicitudes de derechos con seguimiento, cierre de cuenta y desvinculación; conservación, proveedores e incidentes documentados y comprobados | N-06 | RF-08, RF-18 y RF-19 (ampliación) | Must | Por estimar | Pendiente de planificación |

### Criterios de aceptación de HU-80

- **CA-80.1 — Información:** la política accesible sin sesión identifica al responsable y su contacto, datos, finalidades y fundamento por tratamiento, destinatarios, transferencias, conservación y canales de derechos. Explica el ingreso Google y el envío por Gmail por separado. Una política aprobada tiene fecha y versión; las anteriores permanecen consultables.
- **CA-80.2 — Evidencia:** el registro conserva usuario, versión aceptada, fecha y método de registro, con integridad y acceso restringido. No se aceptan casillas automáticamente. Las cuentas previas quedan identificadas sin inventar una aceptación histórica. El registro por correo y Google exige una declaración de tener 18 años o más y conserva su fecha; una nueva solicitud mayorista exige igualmente esa declaración, sin recolectar fecha de nacimiento ni documento. Los tratamientos necesarios por contrato o ley se distinguen de los que requieren consentimiento; cualquier consentimiento opcional se solicita por separado y puede retirarse.
- **CA-80.3 — Derechos:** clientes, incluidos los registrados con Google, pueden presentar y consultar sus solicitudes. Se admiten acceso, rectificación, supresión, oposición, bloqueo y portabilidad cuando procedan; se verifica identidad proporcionalmente y se registran recepción, responsable, plazo aplicable, estado, respuesta y fundamento de las excepciones. Existe un canal alternativo para quien ya no puede ingresar.
- **CA-80.4 — Entrega segura:** las respuestas y exportaciones solo contienen datos del titular, se entregan por un medio protegido y tienen acceso temporal. La portabilidad usa un formato estructurado cuando corresponda. Se prueban accesos de otros usuarios y del personal sin permisos.
- **CA-80.5 — Cierre y conservación:** el cierre exige confirmar la identidad, revoca sesiones e impide nuevos ingresos; suprime los datos prescindibles y seudonimiza los identificadores cuando deba conservar evidencia. Se informa qué datos deben conservarse y por qué y se genera una confirmación transaccional por correo con reintento controlado. Se impide el cierre automático cuando existen saldos pendientes, además de pedidos activos. No se destruyen documentos sujetos a obligación legal ni registros relacionados con pedidos pendientes sin resolver esas restricciones.
- **CA-80.6 — Google:** existe un procedimiento de desvinculación que no deja al cliente sin un medio de acceso verificado; se explica también cómo retirar permisos en Google. Se mantienen permisos mínimos, sin guardar tokens de acceso, y se revisan los datos de perfil efectivamente persistidos. La política pública se incorpora a la configuración OAuth antes de abrir el servicio a clientes reales.
- **CA-80.7 — Operación:** existe inventario de tratamientos y proveedores, reglas de conservación para base, archivos, registros y respaldos, revisión de transferencias y contratos, y procedimiento de incidentes con responsables, evaluación y notificaciones según corresponda. La limpieza es controlada, auditable y contempla restauraciones desde respaldos. Antes de reabrir el tráfico se concilian los cierres con un registro externo protegido y firmado, actualizado hasta el último cierre; el procedimiento comienza con una simulación.
- **CA-80.8 — Evidencia y cierre:** las pruebas cubren los criterios anteriores y el informe relaciona obligación, control, ubicación, prueba y evidencia. Se registra la fuente legal y su fecha de consulta; una propuesta legislativa no se presenta como ley vigente. Se distinguen controles construidos, pendientes técnicos, decisiones empresariales y revisión jurídica pendiente. La historia no se cierra únicamente porque pasen las pruebas técnicas.

Plan de ejecución: entrada «HU-80 — Plan de implementación de protección de datos y Google» en `docs/BITACORA_DESARROLLO.md`.

Totales por prioridad: Must 227 pts, Should 69 pts, Could 15 pts (antes de la ampliación: Must 174, Should 61, Could 13)


### Criterios de acceso de HU-54 y HU-72 actualizados por D-51

La actualización del 11-11-2026 modifica las historias existentes; no agrega historias ni puntos al backlog. Aplica a desarrollo local y demostración del servidor. El segundo paso se exige al dueño y a administración, no a todos los trabajadores.

- **CA-54.1:** tras validar la contraseña del dueño o de administración, enviar un código de seis dígitos a las dos bandejas de prueba autorizadas, sin iniciar la sesión completa antes de confirmarlo.
- **CA-54.2:** aceptar el código solo en el ingreso que lo solicitó, durante cinco minutos; tres errores cancelan el intento. Un código no puede reutilizarse para completar otro ingreso.
- **CA-54.3:** mantener los límites de envío y reenvío de allauth; no guardar códigos, contraseñas ni claves SMTP en la bitácora. Conservar el registro de envío e ingreso.
- **CA-54.4:** exigir un nuevo ingreso a las sesiones anteriores que no tengan confirmación por correo. La autorización por rol y por objeto sigue vigente después del ingreso.
- **CA-72.1:** conservar los accesos separados de clientes y trabajadores, el error genérico y los límites de intentos. Google sigue limitado a clientes.
- **CA-72.2:** dueño y administración utilizan contraseña y código por correo en local/demo, sin QR ni aplicación autenticadora; operarios y clientes mantienen el comportamiento existente.
- **CA-72.3:** destinatarios y SMTP son configuración privada; la distribución a dos bandejas es exclusiva de pruebas. La configuración de producción conserva TOTP y no se cambia por esta actualización.

Evidencia: `tests/cuentas/test_codigo_correo_demo.py`; pruebas de accesos separados, seguridad de ingreso y demo aislada. La recepción en ambas bandejas requiere comprobación de sus titulares.

## Centro de notificaciones por perfil

Estado al 12 de noviembre de 2026: HU-81 implementada y verificada en local antes del nuevo motor; sin despliegue remoto. Evidencia técnica y operación en docs/CENTRO_NOTIFICACIONES_HU81.md y docs/BITACORA_DESARROLLO.md. Pendientes: aceptación en tablet física, definición empresarial de umbrales y política de atención, estimación y calendario. El backlog vigente conserva 82 historias: 79 estimadas por 311 puntos; HU-80, HU-81 y HU-82 sin estimación.

| ID | Historia | Criterio de aceptación | Necesidad | RF | Prioridad | Puntos | Incremento |
|---|---|---|---|---|---|---|---|
| HU-81 | Como usuario autenticado, quiero un centro de notificaciones con eventos y alertas según mi perfil y mis permisos, para conocer lo que ocurre y atender a tiempo las acciones que me corresponden. | Campana, bandeja e historial por cuenta; prioridades con texto e icono; lectura independiente de resolución; responsable, agrupación, enlaces autorizados y eventos confirmados sin duplicados (CA-81.1 a CA-81.12). | N-05, N-06, N-09 y N-12 | RF-21; RF-08, RF-09 y RF-20 relacionados | Must | Por estimar | I7 (Centro de notificaciones; implementado en local) |

### Criterios de aceptación de HU-81

- **CA-81.1 — Acceso y aislamiento:** Cada cuenta autenticada consulta solo avisos permitidos por su rol, responsabilidad y vínculo con el objeto. Se comprueban la bandeja, el detalle y el acceso directo; un cliente no ve pedidos ajenos ni eventos internos y un operario no ve costos, márgenes ni datos comerciales. Los permisos se revalidan si cambia el rol o el acceso.
- **CA-81.2 — Bandeja e historial:** La navegación muestra una campana con el número de avisos personales no leídos. El centro permite filtrar por lectura, atención pendiente, área, prioridad y fecha; cada aviso muestra título, descripción, fecha, estado y enlace al recurso autorizado. El dueño puede consultar el historial operativo permitido sin recibir una interrupción por cada movimiento normal.
- **CA-81.3 — Eventos y destinatarios:** La matriz de distribución cubre solicitudes y compras de clientes, pagos validados, compras de materiales, recepciones, avances de producción, mermas, bloqueos, despachos y conflictos de sincronización. Dueño y administración reciben decisiones y riesgos según responsabilidad; operarios, tareas y bloqueos propios; clientes, solo estados comunicables de sus operaciones. No se presenta una solicitud como pago confirmado.
- **CA-81.4 — Prioridad accesible:** Los niveles crítica, advertencia, informativa y confirmación usan rojo, ámbar, azul/neutro y verde, acompañados de texto e icono. La gravedad depende del impacto y del plazo de acción; una merma o pedido nuevo no es crítico automáticamente. Los criterios y umbrales configurables quedan documentados antes de activarse.
- **CA-81.5 — Lectura personal:** Leer o archivar un aviso afecta únicamente al destinatario y no resuelve la alerta compartida. Dos destinatarios conservan estados de lectura independientes; una alerta crítica abierta sigue visible en el bloque de pendientes aunque ya haya sido leída.
- **CA-81.6 — Atención y resolución:** Una alerta permite identificar responsable y estados abierto, en atención y resuelto, con fecha y decisión pertinente. La resolución exige evidencia del cambio operativo o una decisión autorizada. Aprobar una compra no resuelve por sí solo un faltante: debe verificarse la recepción y el saldo o una solución alternativa válida. La reaparición conserva el antecedente y registra reapertura o nuevo episodio.
- **CA-81.7 — Agrupación y deduplicación:** Las actualizaciones del mismo problema se agrupan por objeto y episodio; reintentos del mismo evento no crean avisos duplicados. Un cambio relevante de gravedad o la resolución se incorpora al historial. Los eventos normales se agrupan sin ocultar nuevas situaciones críticas.
- **CA-81.8 — Integridad y recuperación:** Solo generan avisos los cambios de negocio confirmados. Una bandeja transaccional conserva el evento junto con la operación; ante rollback no se publica y ante caída del procesamiento se reintenta sin duplicarlo. Se distingue la fecha del evento de la fecha de generación del aviso y no se garantiza que un usuario ya lo haya visto.
- **CA-81.9 — Acciones seguras:** Los enlaces llevan al servicio de negocio correspondiente, que revalida permisos y estado actual, aplica idempotencia y registra las acciones críticas en la bitácora. Abrir o leer un aviso no aprueba compras, cambia stock ni modifica fechas comprometidas. Una acción sobre un objeto ya actualizado se rechaza o exige reevaluación.
- **CA-81.10 — Interrupciones y conectividad:** Los avisos comunes llegan a la bandeja y los críticos permanecen destacados; un diálogo bloqueante se reserva para una operación inviable y el rechazo existe también en el servidor. La interfaz diferencia problemas urgentes de avisos no leídos. Sin conexión muestra pendientes locales y la última actualización, sin afirmar que posee información reciente del servidor.
- **CA-81.11 — Privacidad y canales:** Se guardan únicamente datos necesarios, sin secretos ni copias indiscriminadas de la bitácora. El contenido respeta el perfil y la cuenta. La primera entrega usa avisos internos; correo, WhatsApp, SMS y push externos quedan fuera de alcance. Conservación, responsables, escalamiento y actualización de la bandeja se documentan como parámetros operativos antes de la puesta en marcha.
- **CA-81.12 — Evidencia y cierre:** Las pruebas verifican cuentas propias/ajenas, cambios de rol, lectura independiente, resolución y reapertura, concurrencia, duplicados, rollback, recuperación y navegación accesible en computador/tablet/móvil. Se documentan eventos y destinatarios de cada prueba. La historia no se cierra por disponer de una campana sin estos controles ni depende de que esté implementado el nuevo motor.

Especificación y matriz por perfil: `docs/requisitos/HU81_CENTRO_NOTIFICACIONES.md`.

## Ampliación de materiales y abastecimiento

HU-82 se incorpora el 12-11-2026 como ampliación Must, RF-22 e I8, antes del nuevo motor. El backlog queda en 82 historias; se conservan 311 puntos en las 79 estimadas. HU-80, HU-81 y HU-82 no tienen puntos asignados. La aceptación empresarial, la prueba en tablet física y la calendarización permanecen pendientes.

| ID | Historia | Criterio de aceptación | Necesidad | RF | Prioridad | Puntos | Incremento |
|---|---|---|---|---|---|---|---|
| HU-82 | Como dueño o administrador, quiero evaluar la disponibilidad de materiales de los pedidos y sus lotes, comparando necesidades, reservas, consumo registrado y compras pendientes, para identificar faltantes y preparar una compra fundamentada que apruebe el dueño. | CA-82.1 a CA-82.12: necesidades congeladas, saldos reales, compras pendientes, propuestas auditables y aprobación vigente sin duplicados. | N-05, N-06 y N-09 | RF-22; RF-08, RF-09 y RF-21 relacionados | Must | Por estimar | I8 (Preparación del nuevo motor) |

Especificación: HU82_DISPONIBILIDAD_ABASTECIMIENTO.md; criterios CA-82.1 a CA-82.12.

## Históricos y análisis visual

La ampliación HU-83/HU-84 del 12-11-2026 incorpora RF-23/RF-24 e I9 antes del nuevo motor. El alcance vigente es de 84 historias: 79 estimadas por 311 puntos y HU-80 a HU-84 sin estimación. La implementación y evidencia locales se registran en la bitácora; aceptación en tablet física, validación empresarial y calendario permanecen pendientes. No se despliega al servidor remoto ni se entrena un modelo.

| ID | Historia | Criterio de aceptación | Necesidad | RF | Prioridad | Puntos | Incremento |
|---|---|---|---|---|---|---|---|
| HU-83 | Como dueño, quiero disponer de históricos consolidados y verificables de ventas, producción, consumos y abastecimiento, para que el nuevo motor use información trazable y distinga registros ausentes, períodos parciales y datos sintéticos. | CA-83.1 a CA-83.8; especificación HU83_HISTORICOS.md. | N-05, N-06, N-09 y N-12 | RF-23 | Must | Por estimar | I9 |
| HU-84 | Como dueño, quiero explorar ventas, materiales, producción y abastecimiento mediante gráficos y filtros, para identificar patrones y problemas, revisar su evidencia y decidir las acciones que corresponden. | CA-84.1 a CA-84.8; especificación HU84_TABLERO_ANALISIS.md. | N-05, N-06, N-09 y N-12 | RF-24 | Must | Por estimar | I9 |

## Unificación visual y armonización cromática

La ampliación HU-85/HU-86 del 12-11-2026 incorpora RF-25/RF-26 e I10 para unificación visual y armonización cromática del sistema antes del nuevo motor. El alcance vigente es de 86 historias: 79 estimadas por 311 puntos y HU-80 a HU-86 sin estimación. La implementación, pruebas y regeneración de las 75 capturas locales se registran en la bitácora; aceptación en tablet física, validación empresarial y calendario permanecen pendientes. No se despliega al servidor remoto ni se altera la lógica de negocio.

| ID | Historia | Criterio de aceptación | Necesidad | RF | Prioridad | Puntos | Incremento |
|---|---|---|---|---|---|---|---|
| HU-85 | Como usuario del sistema, quiero que los formularios, filtros, tablas, tarjetas y acciones principales mantengan una estructura visual y táctil uniforme en los módulos operativos y en el catálogo público, para identificar de inmediato la acción principal y operar sin controles ambiguos en computador, tablet y teléfono. | CA-85.1 a CA-85.8; especificación HU85_UNIFICACION_INTERFAZ_OPERATIVA.md. | N-05, N-06, N-08 y N-12 | RF-25 | Must | Por estimar | I10 |
| HU-86 | Como dueño o usuario operativo, quiero una paleta cálida coherente con la identidad de talabartería y colores de estado reservados para lo que requiere atención, para distinguir sin fatiga visual las alertas reales, los faltantes de material y las series de análisis. | CA-86.1 a CA-86.8; especificación HU86_ARMONIZACION_CROMATICA_ESTADOS.md. | N-05, N-06, N-08 y N-12 | RF-26 | Must | Por estimar | I10 |

## HU-87 Motor predictivo

El 14-11-2026 se incorpora HU-87, RF-27 e I11 por instrucción del usuario. El alcance alcanza 87 historias: las 79 estimadas conservan 311 puntos y HU-80 a HU-87 permanecen sin estimar. Se implementa un primer motor predictivo evaluable con los datos de partida del caso; no se exige información empresarial real como condición de desarrollo. No se espera coincidencia exacta con el futuro. Las pruebas, resultados y limitaciones se registran en la bitácora y en backend/evidencia/hu87/. Esta entrega es local. No se incorporan CP-SAT ni nuevas bibliotecas científicas y no se despliega al servidor.

| ID | Historia | Criterio | Necesidad | RF | Prioridad | Puntos | Incremento |
|---|---|---|---|---|---|---|---|
| HU-87 | Comparar métodos y explorar escenarios de demanda, materiales y capacidad | CA-87.1 a CA-87.12; HU87_MOTOR_PREDICTIVO.md | N-04, N-05, N-07 | RF-27 | Must | Por estimar | I11 |


## HU-88 Acceso desde Intranet

El 14-11-2026 se formaliza la precisión de HU-72/RF-19: login de clientes sin enlace interno en su contenido y acceso de trabajadores desde Intranet en el footer público. Implementación verificada y publicada en la demo HTTPS el 16-11-2026. Backlog vigente: 88 historias, 311 puntos en las 79 estimadas; HU-80 a HU-88 por estimar.

| ID | Historia | Criterios | Necesidad | RF | Prioridad | Puntos | Incremento |
|---|---|---|---|---|---|---|---|
| HU-88 | Separar el ingreso comercial y ubicar el acceso interno en Intranet del pie público | CA-88.1 a CA-88.4; HU88_ACCESO_INTRANET.md | N-06 | RF-19, RF-18 | Must | Por estimar | Ajuste I6 |


## HU-89 a HU-103 Perfiles por sección, facturación por período, sitio comercial y BI

El 20-11-2026 se incorporan HU-89 a HU-103, RF-28 a RF-33 e I12 a I15 por instrucción del usuario, tras contrastar con el código su lista de requerimientos y las observaciones del académico guía (exceso de vistas del dueño; roles de finanzas y jefes de sección para un taller que puede crecer; facturación por período). Backlog vigente: 103 historias; las 94 estimadas suman 397 puntos (311 previos más 86 nuevos) y HU-80 a HU-88 siguen por estimar. Aún no se construyen.

| ID | Historia | Criterios | Necesidad | RF | Prioridad | Puntos | Incremento |
|---|---|---|---|---|---|---|---|
| HU-89 | Como administrador, quiero asignar varios roles a una misma persona y que esta elija su rol activo, para cubrir varias funciones en un taller pequeño sin crear cuentas duplicadas. | CA-89.1 a CA-89.6 | N-06 | RF-28 | Must | 8 | I12 |
| HU-90 | Como dueño, quiero los roles Finanzas, Jefe de producción, Jefe de bodega y Jefe comercial, cada uno con sus permisos y su menú, para delegar la operación por sección. | CA-90.1 a CA-90.6 | N-06, N-12 | RF-28 | Must | 8 | I12 |
| HU-91 | Como dueño, quiero un panel reducido con mis decisiones pendientes y 6 a 8 indicadores clave, para decidir sin recorrer pantallas operativas. | CA-91.1 a CA-91.5 | N-13 | RF-28 | Must | 5 | I12 |
| HU-103 | Como trabajador, quiero que la intranet muestre el color de identidad de mi rol activo, para reconocer en qué perfil estoy trabajando. | CA-103.1 a CA-103.5 | N-06 | RF-28 | Should | 5 | I12 |
| HU-92 | Como persona de finanzas, quiero elegir un mes y un cliente, ver sus despachos entregados sin facturar y marcar cuáles incluir, para emitir una sola factura que referencie sus guías. | CA-92.1 a CA-92.8 | N-12 | RF-29 | Must | 8 | I13 |
| HU-93 | Como persona de finanzas, quiero un resumen mensual de lo facturado, lo pendiente y lo vencido, por cliente, para el cierre con el contador. | CA-93.1 a CA-93.4 | N-12 | RF-29 | Should | 3 | I13 |
| HU-94 | Como visitante, quiero abrir una ficha por producto con fotos, descripción, medidas, colores y precio minorista con IVA, para decidir mi compra. | CA-94.1 a CA-94.5 | N-01 | RF-30 | Must | 5 | I14 |
| HU-95 | Como visitante, quiero un botón «Mayorista» en la ficha que me lleve al ingreso, a la solicitud o a los precios mayoristas según mi situación, para comprar como empresa. | CA-95.1 a CA-95.5 | N-01, N-12 | RF-30 | Must | 3 | I14 |
| HU-96 | Como solicitante mayorista, quiero informar el tipo de negocio y mi sitio web o redes sociales, además del representante y los datos ya pedidos, para presentar una solicitud completa. | CA-96.1 a CA-96.3 | N-01 | RF-31 | Must | 2 | I14 |
| HU-97 | Como dueño, quiero que un filtro automático verifique el RUT, el inicio de actividades, la vigencia tributaria y la pertinencia del giro, y descarte las solicitudes que no cumplan, conservando yo la decisión final. | CA-97.1 a CA-97.7 | N-01, N-12 | RF-31 | Must | 8 | I14 |
| HU-98 | Como visitante, quiero ver el logo de la empresa al entrar, mantenido hasta que el video de la portada esté listo, para no ver una página a medio cargar. | CA-98.1 a CA-98.5 | N-01 | RF-32 | Should | 3 | I14 |
| HU-99 | Como visitante, quiero leer la historia y la trayectoria de la empresa, para conocer quién fabrica los productos. | CA-99.1 a CA-99.3 | N-01 | RF-32 | Should | 2 | I14 |
| HU-100 | Como visitante, quiero escribir mi consulta en un chatbot y recibir la respuesta frecuente más parecida, o el acceso a WhatsApp si no la hay, para resolver dudas sin esperar. | CA-100.1 a CA-100.6 | N-01 | RF-32 | Should | 5 | I14 |
| HU-101 | Como dueño, quiero una capa BI que consolide los hechos de ventas, clientes, producción, inventario, compras y finanzas en un modelo común y actualizado, para analizar la empresa con datos coherentes. | CA-101.1 a CA-101.7 | N-13 | RF-33 | Must | 13 | I15 |
| HU-102 | Como dueño, quiero un solo panel BI con filtros de período, cliente, producto y área que reemplace las pantallas de análisis separadas, para apoyar mis decisiones. | CA-102.1 a CA-102.6 | N-13 | RF-33 | Must | 8 | I15 |

Especificación: HU89_103_PERFILES_FACTURACION_SITIO_BI.md; diseño en docs/especificaciones/I12_I15/.

## HU-104 a HU-111 Flujo integrado entre áreas

El 20-11-2026 se incorporan HU-104 a HU-111, RF-34 e I16 por instrucción del usuario, tras la observación del académico guía: las áreas deben trabajar conectadas, con traspasos validados (Finanzas factura solo lo que Bodega confirmó) y el flujo completo a la vista. Complementan I12, en desarrollo. Backlog vigente: 111 historias; las 102 estimadas suman 434 puntos (397 previos más 37 nuevos) y HU-80 a HU-88 siguen por estimar. Aún no se construyen.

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

Especificación: HU104_111_FLUJO_INTEGRADO.md.

## HU-112 a HU-114 Trabajos, documentos operativos y facturación agrupada (I17)

El 21-11-2026 se incorporan HU-112 a HU-114 e I17 en estado planificado. Backlog vigente: 114 historias; las 102 estimadas conservan 434 puntos y HU-80 a HU-88 más HU-112 a HU-114 permanecen sin estimación.

| ID | Historia | Criterios | Necesidad | RF | Prioridad | Puntos | Incremento |
|---|---|---|---|---|---|---|---|
| HU-112 | Como integrante del equipo, quiero abrir la misma ficha desde las vistas de mi área, consultar en qué etapa está el trabajo y ejecutar las acciones habilitadas para mi rol, para colaborar sin perder el historial. | CA-112.1 a CA-112.4 | N-06, N-09 | RF-34, RF-09 | Must | Por estimar | I17 |
| HU-113 | Como integrante autorizado del equipo, quiero previsualizar, imprimir y descargar los documentos operativos de un trabajo, para preparar la producción, acreditar la entrega y coordinar el envío. | CA-113.1 a CA-113.4 | N-09, N-11 | RF-34, RF-07 | Must | Por estimar | I17 |
| HU-114 | Como integrante de Finanzas, quiero buscar entregas por cliente y rango de fechas, seleccionar entregas de uno o varios pedidos y revisar el neto, IVA y total antes de emitir una sola factura, para consolidar trabajos y conservar el vínculo con cada pedido. | CA-114.1 a CA-114.5 | N-12 | RF-29, RF-34 | Must | Por estimar | I17 |

Especificación, plan técnico y tareas en [especificación I17](../especificaciones/I17/spec.md), [plan I17](../especificaciones/I17/plan.md) y [tareas I17](../especificaciones/I17/task.md). Decisiones de diseño en D-68.

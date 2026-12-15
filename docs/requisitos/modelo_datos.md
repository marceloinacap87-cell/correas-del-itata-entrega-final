# Modelo de datos lógico (34 entidades)

Fuente: Informe 2, sección 4.3 y Anexo H. Tipos expresados en PostgreSQL. PK clave primaria, FK foránea, UK única. Es el modelo lógico: al implementarlo en Django se respetan nombres de campos y restricciones; se permiten campos técnicos extra (creado, actualizado) y tablas de soporte de librerías.

## Dominio Ventas

### Cliente

Empresas y consumidores que compran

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

### Producto

Línea de correas

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| codigo | varchar(10) | UK | No | Código, por ejemplo C4-L |
| nombre | varchar(100) |  | No | Nombre comercial |
| ancho_cm | integer |  | No | Ancho de la correa |
| activo | boolean |  | No | Disponible para venta |

### Variante

Combinación vendible de producto, color y largo

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| producto_id | bigint | FK | No | Producto |
| color | varchar(20) |  | No | Negro, café o miel |
| largo_cm | integer |  | No | Largo de la correa |
| activa | boolean |  | No | Disponible para pedidos |

### PrecioCliente

Precio vigente por canal o cliente

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| producto_id | bigint | FK | No | Producto |
| cliente_id | bigint | FK | Sí | Cliente, si el precio es especial |
| canal | varchar(20) |  | No | Empresa o consumidor |
| precio_neto | numeric(12,2) |  | No | Precio sin IVA |
| vigente_desde | date |  | No | Inicio de vigencia |

### Pedido

Solicitud y compromiso con un cliente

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

### LineaPedido

Detalle de cada pedido

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| pedido_id | bigint | FK | No | Pedido |
| variante_id | bigint | FK | No | Variante |
| cantidad | integer |  | No | Correas pedidas |
| precio_neto | numeric(12,2) |  | No | Precio aplicado |
| cantidad_entregada | integer |  | No | Correas entregadas |

### Pago

Abonos y pagos

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| pedido_id | bigint | FK | No | Pedido |
| medio | varchar(20) |  | No | Webpay, transferencia u otro |
| monto | numeric(12,2) |  | No | Monto pagado |
| token | varchar(120) | UK | Sí | Referencia de Webpay |
| estado | varchar(20) |  | No | Pendiente, autorizado o rechazado |
| pagado_en | timestamptz |  | Sí | Fecha del pago |

### DocumentoTributario

Facturas, boletas, notas y guías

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

### Despacho

Salida de productos

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| pedido_id | bigint | FK | No | Pedido |
| fecha | date |  | No | Fecha de despacho |
| medio | varchar(30) |  | No | Courier, ruta propia o retiro |
| seguimiento | varchar(60) |  | Sí | Código de seguimiento |
| estado | varchar(20) |  | No | Estado de la entrega |

### LineaDespacho

Cantidades de cada despacho

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| despacho_id | bigint | FK | No | Despacho |
| linea_pedido_id | bigint | FK | No | Línea de pedido |
| lote_id | bigint | FK | No | Lote despachado |
| cantidad | integer |  | No | Correas despachadas |

### Devolucion

Reclamos y devoluciones

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| linea_despacho_id | bigint | FK | No | Línea despachada |
| cantidad | integer |  | No | Correas devueltas |
| motivo | varchar(200) |  | No | Causa |
| resolucion | varchar(100) |  | Sí | Solución |
| fecha | date |  | No | Fecha del reclamo |

## Dominio Materiales

### Material

Cuero, hebillas e insumos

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

### ListaMateriales

Receta versionada de una variante

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| variante_id | bigint | FK | No | Variante |
| version | integer |  | No | Versión |
| vigente_desde | date |  | No | Inicio de vigencia |
| activa | boolean |  | No | Versión en uso |

### LineaLista

Componente de una lista

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| lista_id | bigint | FK | No | Lista de materiales |
| material_id | bigint | FK | No | Material |
| cantidad | numeric(10,4) |  | No | Cantidad por correa |
| holgura_pct | numeric(5,2) |  | No | Holgura aplicada |

### Reserva

Material comprometido para un pedido

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| pedido_id | bigint | FK | No | Pedido |
| material_id | bigint | FK | No | Material |
| cantidad | numeric(12,2) |  | No | Cantidad reservada |
| estado | varchar(20) |  | No | Vigente, consumida o liberada |
| creada_en | timestamptz |  | No | Fecha de creación |

### MovimientoInventario

Historial de entradas, consumos y ajustes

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

### Proveedor

Empresas que abastecen

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| rut | varchar(12) | UK | Sí | RUT |
| nombre | varchar(150) |  | No | Nombre |
| condicion_pago | varchar(50) |  | No | Contado o crédito |
| cupo_credito | numeric(12,2) |  | Sí | Cupo otorgado |

### ProveedorMaterial

Condiciones de compra de un material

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

### OrdenCompra

Compra emitida a un proveedor

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| numero | bigint | UK | No | Correlativo |
| proveedor_id | bigint | FK | No | Proveedor |
| aprobado_por | bigint | FK | No | Usuario que aprobó |
| estado | varchar(20) |  | No | Estado |
| fecha_estimada | date |  | Sí | Llegada esperada |

### LineaCompra

Detalle de una orden de compra

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| orden_compra_id | bigint | FK | No | Orden |
| material_id | bigint | FK | No | Material |
| cantidad | numeric(12,2) |  | No | Cantidad pedida |
| cantidad_recibida | numeric(12,2) |  | No | Cantidad aceptada |
| precio_neto | numeric(12,2) |  | No | Precio |

### Proyeccion

Demanda calculada por período

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| producto_id | bigint | FK | No | Producto |
| periodo | date |  | No | Mes proyectado |
| demanda | numeric(12,2) |  | No | Cantidad proyectada |
| error_pct | numeric(5,2) |  | Sí | Error observado |

### Alerta

Aviso de riesgo de abastecimiento

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| material_id | bigint | FK | No | Material |
| tipo | varchar(30) |  | No | Reorden, quiebre o tope |
| fecha_quiebre | date |  | Sí | Fecha estimada |
| estado | varchar(20) |  | No | Abierta o cerrada |

## Dominio Producción

### Estacion

Etapa del proceso productivo

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| nombre | varchar(50) | UK | No | Nombre |
| orden | integer |  | No | Secuencia |
| responsable_id | bigint | FK | Sí | Usuario responsable |
| activa | boolean |  | No | Disponible |

### TiempoEstandar

Tiempo por estación y producto

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| estacion_id | bigint | FK | No | Estación |
| producto_id | bigint | FK | No | Producto |
| minutos_100u | numeric(8,2) |  | No | Minutos por 100 correas |
| preparacion_min | numeric(8,2) |  | No | Preparación por pedido |
| vigente_desde | date |  | No | Inicio de vigencia |

### Calendario

Excepciones de disponibilidad

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| estacion_id | bigint | FK | Sí | Estación afectada |
| fecha | date |  | No | Día |
| minutos_disponibles | integer |  | No | Capacidad del día |
| motivo | varchar(100) |  | Sí | Ausencia, feriado o falla |

### OrdenTrabajo

Instrucción de fabricación de un pedido

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| numero | bigint | UK | No | Correlativo |
| pedido_id | bigint | FK | No | Pedido |
| estado | varchar(20) |  | No | Estado |
| clave_operacion | uuid | UK | No | Evita doble creación |

### Lote

Unidad física de trabajo

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| orden_id | bigint | FK | No | Orden de trabajo |
| variante_id | bigint | FK | No | Variante |
| codigo_qr | uuid | UK | No | Código opaco del lote |
| cantidad | integer |  | No | Correas del lote |
| estado | varchar(20) |  | No | Estado |

### RegistroAvance

Inicio o término en una estación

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

### Defecto

Fallas y mermas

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

### PlanCorte

Sugerencia de corte de una orden

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| orden_id | bigint | FK | No | Orden de trabajo |
| pieles_estimadas | numeric(8,2) |  | No | Consumo estimado |
| retazo_pct | numeric(5,2) |  | No | Retazo estimado |

### ColumnaCorte

Combinación de tiras por columna

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| plan_id | bigint | FK | No | Plan |
| largo_a_cm | integer |  | No | Primer largo |
| largo_b_cm | integer |  | Sí | Segundo largo |
| cantidad | integer |  | No | Columnas de este tipo |

## Dominio Seguridad

### Usuario

Personas con acceso

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| correo | varchar(150) | UK | No | Identificador de ingreso |
| nombre | varchar(120) |  | No | Nombre |
| rol | varchar(20) |  | No | Rol del sistema |
| cliente_id | bigint | FK | Sí | Cliente asociado |
| activo | boolean |  | No | Acceso vigente |

### Bitacora

Registro de acciones críticas

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| usuario_id | bigint | FK | No | Responsable |
| accion | varchar(50) |  | No | Acción |
| entidad | varchar(50) |  | No | Tabla afectada |
| entidad_id | bigint |  | No | Registro afectado |
| motivo | varchar(200) |  | Sí | Justificación |
| creado_en | timestamptz |  | No | Fecha y hora |

### Conflicto

Registros rechazados al sincronizar

| Campo | Tipo | Clave | Nulo | Descripción |
|---|---|---|---|---|
| id | bigint | PK | No | Identificador interno |
| clave_cliente | uuid | UK | No | Clave del registro |
| lote_id | bigint | FK | Sí | Lote |
| detalle | text |  | No | Causa |
| estado | varchar(20) |  | No | Abierto o resuelto |

## Entidades técnicas HU-82

EvaluacionAbastecimiento: clave UUID única, usuario, fecha, huella SHA-256 y datos JSON de la fotografía. AplicacionAbastecimiento: evaluación, material, oferta, orden de compra única, usuario, motivo y fecha; única por evaluación/material. Relaciones protegidas; se conservan evaluaciones históricas. No se modifica el saldo ni se duplica el modelo de reservas.

## Entidades técnicas HU-83

RevisionHistorico: período primer día, área, estado completo/parcial declarado, fuente, motivo, disponibilidad revisada, huella, clave UUID única, autor y fecha. VentanaSinStock: material, inicio/fin, fuente/motivo, UUID único, autor y fecha; fechas ordenadas, relaciones protegidas. Ambas se agregan como evidencia sin modificar las entidades operativas existentes.

## Entidad técnica HU-87

EjecucionPredictiva: UUID único, usuario protegido, creada_en, parámetros, entrada, resultado, huella SHA256 y versión del algoritmo. El servicio conserva las ejecuciones sin edición; recalcular crea otra. No se inscribe en admin editable.

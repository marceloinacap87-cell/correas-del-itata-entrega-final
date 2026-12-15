# HU-89 a HU-103 — Perfiles por sección, facturación por período, sitio comercial y BI integrado

Registro: 20-11-2026, por instrucción del usuario. Origen: lista de 8 requerimientos del usuario, más dos observaciones del académico guía:

1. el dueño tiene demasiadas vistas, lo que le impide decidir mejor;
2. el taller es pequeño, pero puede crecer, y necesita roles de finanzas y jefes de sección.

Se suma la facturación por mes, cliente o pedidos elegidos, y un color de identidad por rol.

Antes de redactar estas historias se contrastó el código vigente al 20-11-2026:

| Requerimiento | Estado al 20-11-2026 |
|---|---|
| Chatbot de preguntas frecuentes | Parcial: acordeón fijo de 6 preguntas (`sitio/parciales/_preguntas_frecuentes.html`) |
| Pantalla inicial con logo | No existe |
| Historia de la empresa | Parcial: `/nosotros/` sin contenido de historia |
| Ficha pública de producto y botón «Mayorista» | No existe: la tarjeta lleva a la tienda o a cotizar |
| Acceso mayorista con aprobación del dueño | Existe (HU-70 y HU-71) |
| Validación comercial | Parcial: RUT con dígito verificador, razón social, giro, dirección y contacto. Faltan el tipo de negocio, la web o redes, la verificación tributaria y el filtro |
| Perfiles | Parcial: 5 roles y un solo rol por usuario. No hay finanzas ni jefes de sección |
| BI | Parcial: 5 pantallas separadas de análisis |
| Vistas del dueño | 22 enlaces de menú en 5 grupos |
| Facturación por período | No existe: un documento por despacho entregado |

## Requisitos funcionales nuevos

| RF | Descripción | Prioridad | Historias |
|---|---|---|---|
| RF-28 | Asignar varios roles por persona con un rol activo, incorporar los roles de finanzas, jefe de producción, jefe de bodega y jefe comercial, reducir el panel del dueño y distinguir cada rol con un color de identidad | Must | HU-89, HU-90, HU-91, HU-103 |
| RF-29 | Facturar por período, eligiendo el mes, el cliente y los despachos que se facturan, y resumir la facturación y la cobranza | Must | HU-92, HU-93 |
| RF-30 | Publicar la ficha de cada producto con el precio minorista y el acceso al canal mayorista | Must | HU-94, HU-95 |
| RF-31 | Validar automáticamente la formalidad comercial de las solicitudes mayoristas antes de que decida el dueño | Must | HU-96, HU-97 |
| RF-32 | Mostrar la pantalla inicial con el logo, la historia de la empresa y un chatbot de preguntas frecuentes administrable | Should | HU-98, HU-99, HU-100 |
| RF-33 | Integrar los datos de clientes, pedidos, inventario, producción, administración y finanzas en un modelo analítico único, con un panel BI filtrable | Must | HU-101, HU-102 |

## Historias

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

Total: 15 historias y 86 puntos (68 Must y 18 Should). A 1,7 h por punto equivalen a unas 146 h.

## Criterios de aceptación

### HU-89 Roles múltiples
- CA-89.1: una persona puede tener uno o más roles asignados. La asignación y su retiro quedan en la bitácora con el actor y el motivo.
- CA-89.2: la persona trabaja con un solo rol activo a la vez. Los permisos, el menú y el panel corresponden solo a ese rol, sin sumar los de los demás roles.
- CA-89.3: si tiene más de un rol, elige el rol activo al ingresar y lo puede cambiar desde el encabezado. Cada cambio queda en la bitácora.
- CA-89.4: un rol de cliente no se combina con roles internos.
- CA-89.5: las cuentas existentes se migran con su rol actual como único rol asignado y activo, sin perder permisos.
- CA-89.6: la exigencia de segundo factor se aplica si algún rol asignado la requiere.

### HU-90 Roles por sección
- CA-90.1: existen los roles Finanzas, Jefe de producción, Jefe de bodega y Jefe comercial.
- CA-90.2: la matriz de permisos documentada en `01_DISENO.md` §2 define qué ve y qué hace cada rol, y una prueba parametrizada la verifica.
- CA-90.3: Finanzas accede a documentos, cobranza, pagos, costos y exportaciones; no accede a usuarios ni a la configuración del sitio.
- CA-90.4: Jefe de producción accede a la planificación, el simulador, el Gantt y el taller. Jefe de bodega accede al inventario, las recepciones, los materiales, las compras y los proveedores. Jefe comercial accede a pedidos, precios, catálogo web y a la revisión previa de solicitudes mayoristas.
- CA-90.5: el administrador conserva los usuarios, los roles, el sitio, la privacidad y la carga de datos, y deja de ver la operación.
- CA-90.6: cada rol muestra solo su menú. Ningún enlace visible responde 403 al rol que lo ve.

### HU-91 Panel del dueño
- CA-91.1: el menú del dueño tiene como máximo 6 entradas: Panel, Decisiones, BI, Bitácora, Gráficos y Usuarios (Gráficos agregado el 27-11-2026, D-73). Las pantallas operativas siguen disponibles bajo el rol de sección que le corresponda.
- CA-91.2: el panel muestra las decisiones pendientes: solicitudes mayoristas, urgentes que superan el cupo, compras por aprobar, ajustes y conflictos.
- CA-91.3: el panel muestra entre 6 y 8 indicadores clave, con su tendencia mensual y un enlace al BI.
- CA-91.4: cada decisión se resuelve desde el panel o con un solo clic hacia su detalle.
- CA-91.5: el panel carga en menos de 1 s (p95) con los datos de demostración.

### HU-103 Color de identidad por rol
- CA-103.1: el color se aplica a la franja del encabezado, la insignia del rol, el enlace activo del menú y el título del panel. Los botones, los estados y las alertas conservan la paleta de HU-86.
- CA-103.2: al cambiar el rol activo cambian juntos el color y el menú.
- CA-103.3: cada color cumple el contraste WCAG AA (4,5:1) con su texto.
- CA-103.4: los colores se definen como tokens `--rol-*` en `frontend/src/comun/tokens.css`, sin valores fijos en las plantillas.
- CA-103.5: el sitio público y las cuentas de clientes conservan el tema de marca.

Paleta: dueño dorado (oro viejo), finanzas verde botella (distinto del verde de estado `--ok`), administrador gris pizarra, jefe de producción terracota, jefe de bodega azul acero, jefe comercial burdeo y operario café vaqueta.

### HU-92 Facturación por período
- CA-92.1: Finanzas elige el año, el mes y el cliente, y ve los despachos entregados en ese mes que aún no tienen factura ni boleta. Solo aparecen los facturables según la regla de HU-107: recibidos por Bodega y con la entrega confirmada.
- CA-92.2: la persona marca los despachos que incluye. Se puede elegir todos o solo algunos.
- CA-92.3: el sistema calcula el neto, el IVA y el total con los mismos montos que el documento por despacho (`montos_entrega`), y muestra una vista previa.
- CA-92.4: la factura se emite a través del adaptador DTE vigente (OpenFactura en ambiente de prueba) y referencia cada guía de despacho incluida.
- CA-92.5: ningún despacho queda en dos facturas. La restricción se cumple en la base de datos y también ante dos solicitudes simultáneas.
- CA-92.6: la solicitud es idempotente por clave; un reintento no duplica la factura.
- CA-92.7: se advierte cuando un despacho del período está fuera del plazo legal de emisión (hasta el día 10 del mes siguiente).
- CA-92.8: la emisión queda en la bitácora y notifica a Finanzas.

### HU-93 Resumen de facturación
- CA-93.1: el resumen muestra, por cliente y por mes, lo facturado, lo pendiente de facturar, lo cobrado y lo vencido.
- CA-93.2: los totales cuadran con los documentos y los pagos registrados.
- CA-93.3: se exporta a CSV para el contador, con la exportación existente.
- CA-93.4: solo lo ven Finanzas y el dueño.

### HU-94 Ficha pública de producto
- CA-94.1: cada tarjeta del catálogo abre `/catalogo/<slug>/`.
- CA-94.2: la ficha muestra las fotos con texto alternativo, la descripción, las medidas, los colores, las variantes y el precio minorista con IVA o «A cotizar».
- CA-94.3: un producto oculto o inexistente responde 404.
- CA-94.4: la ficha nunca muestra precios mayoristas ni datos internos como costos, materiales o stock.
- CA-94.5: la ficha aparece en el sitemap y tiene metadatos de título y descripción.

### HU-95 Botón «Mayorista»
- CA-95.1: sin sesión, el botón lleva al ingreso de clientes y luego vuelve a la ficha.
- CA-95.2: si el consumidor no tiene una solicitud, el botón lleva al formulario de solicitud mayorista.
- CA-95.3: si tiene una solicitud pendiente o rechazada, muestra su estado y el motivo del rechazo.
- CA-95.4: si es cliente mayorista aprobado, el botón lleva a la sección de precios mayoristas del producto en el portal.
- CA-95.5: solo los clientes empresa aprobados ven los precios mayoristas, y una prueba lo verifica por rol.

### HU-96 Datos adicionales de la solicitud
- CA-96.1: el formulario agrega el tipo de negocio (tienda física, comercio electrónico, distribuidor u otro, con detalle) y el sitio web o las redes sociales, este último opcional.
- CA-96.2: el nombre del representante o propietario es obligatorio; se reutiliza el campo de contacto.
- CA-96.3: el detalle de la solicitud muestra los campos nuevos al dueño.

### HU-97 Filtro automático
- CA-97.1: se valida el formato y el dígito verificador del RUT antes de consultar.
- CA-97.2: un adaptador de verificación tributaria informa el inicio de actividades, la vigencia y las actividades económicas. En la demo usa datos simulados declarados como tales.
- CA-97.3: el giro o la actividad se compara con una lista de actividades pertinentes que el dueño puede editar.
- CA-97.4: si no cumple, la solicitud queda «No admitida», con el motivo visible para el solicitante, y no llega al dueño.
- CA-97.5: si cumple, pasa a «Pendiente del dueño» con el resultado de cada verificación adjunto.
- CA-97.6: si el servicio no responde, la solicitud queda «Verificación pendiente» y se reintenta; no se rechaza por esa falla.
- CA-97.7: el dueño conserva la decisión final y puede aprobar o rechazar con motivo. Todo queda en la bitácora.

### HU-98 Pantalla inicial
- CA-98.1: en la portada se muestra el logo hasta que el video emite `canplay`, con un mínimo de 1 s y un máximo de 4 s.
- CA-98.2: se muestra una vez por sesión del navegador.
- CA-98.3: con `prefers-reduced-motion: reduce` el logo aparece sin animación.
- CA-98.4: sin JavaScript, la portada se ve normal y el logo no bloquea el contenido.
- CA-98.5: el logo se anuncia de forma accesible y no captura el foco.

### HU-99 Historia de la empresa
- CA-99.1: «Nosotros» muestra la historia y una línea de tiempo con los hitos.
- CA-99.2: el administrador la edita desde la configuración del sitio y el cambio queda en el historial.
- CA-99.3: el texto se sanea igual que el contenido actual de «Nosotros».

### HU-100 Chatbot de preguntas frecuentes
- CA-100.1: el botón de preguntas frecuentes abre un panel con un campo para escribir la consulta.
- CA-100.2: la consulta se compara por palabras clave y sinónimos, sin tildes ni mayúsculas, con las preguntas registradas, y se devuelven hasta 3 respuestas ordenadas.
- CA-100.3: si no hay coincidencia suficiente, se ofrece WhatsApp o Contacto.
- CA-100.4: el administrador crea, edita, ordena y desactiva preguntas, respuestas y palabras clave.
- CA-100.5: las respuestas no fijan precios ni plazos y remiten a la tienda, el catálogo o el portal.
- CA-100.6: no se envían datos a servicios externos y no se guardan las consultas con datos personales. Solo se cuentan las consultas sin respuesta.

### HU-101 Capa BI
- CA-101.1: existe un modelo analítico con dimensiones de fecha, cliente, producto, material, estación y área, y hechos de pedidos, ventas, despachos, documentos, pagos, inventario, consumo, compras y avance de producción.
- CA-101.2: una tarea programada actualiza los hechos cada noche y también bajo demanda, de forma idempotente.
- CA-101.3: los totales del modelo cuadran con las fuentes; la prueba de conciliación tolera una diferencia de $0 en montos y 0 unidades.
- CA-101.4: cada carga registra su versión, la fecha y las filas procesadas.
- CA-101.5: los datos sintéticos e históricos conservan su marca de origen (HU-83).
- CA-101.6: los indicadores existentes (tablero, análisis, comparación y motor) leen del modelo y no duplican sus cálculos.
- CA-101.7: no se agrega una herramienta BI externa; se usan PostgreSQL y Chart.js.

### HU-102 Panel BI
- CA-102.1: una sola pantalla `/bi/` tiene pestañas por área: Comercial, Producción, Bodega, Finanzas y General.
- CA-102.2: los filtros de período, cliente, producto y área se aplican a todos los gráficos y se conservan en la URL.
- CA-102.3: cada gráfico tiene una tabla equivalente accesible y su exportación a CSV.
- CA-102.4: el dueño ve todas las áreas y cada jefe de sección ve solo la suya.
- CA-102.5: las pantallas de análisis anteriores redirigen a la pestaña equivalente.
- CA-102.6: el panel responde en menos de 1,5 s (p95) con 24 meses de datos de demostración.

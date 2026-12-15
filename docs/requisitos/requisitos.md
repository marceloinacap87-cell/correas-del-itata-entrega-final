# Requisitos, reglas y escenarios de aceptación

Extractos literales de los informes. Si hay contradicción, manda el texto de los informes en docs/fuentes y se registra en docs/06_DECISIONES.md.

## Requisitos funcionales

| ID | Requisito funcional | Prioridad | Necesidad |
|---|---|---|---|
| RF-01 | Registrar solicitudes y pedidos de todos los canales con número correlativo, origen y estado | Must | N-01 |
| RF-02 | Evaluar pedidos y calcular fechas según capacidad finita, tiempos y materiales | Must | N-02 |
| RF-03 | Crear órdenes de trabajo y lotes identificados con QR desde pedidos aprobados | Must | N-09 |
| RF-04 | Mantener productos, variantes y listas de materiales versionadas | Must | N-04 |
| RF-05 | Registrar movimientos, reservas y saldos físico y disponible | Must | N-04 |
| RF-06 | Registrar avance por estación y cantidades producidas | Must | N-09 |
| RF-07 | Registrar despachos, entregas parciales y fechas de entrega | Must | N-09, N-12 |
| RF-08 | Administrar usuarios, roles y acceso a datos personales | Must | N-06 |
| RF-09 | Registrar aprobaciones, excepciones, cambios y cancelaciones con motivo | Must | N-05 |
| RF-10 | Mostrar indicadores de pedidos, inventario, producción y costos | Should | N-13 |
| RF-11 | Simular pedidos urgentes e informar a los clientes afectados | Must | N-03 |
| RF-12 | Proyectar demanda, generar alertas y sugerir compras | Must | N-07 |
| RF-13 | Sugerir el corte de pieles y registrar retazos | Must | N-08 |
| RF-14 | Registrar avances sin conexión y sincronizarlos sin pérdida ni duplicación | Must | N-10 |
| RF-15 | Registrar defectos, devoluciones y trazabilidad por lote | Must | N-11 |
| RF-16 | Gestionar precios, tienda, pagos, cobranza y documentos tributarios | Must | N-12 |
| RF-17 | Comparar la operación con y sin sistema sobre una misma serie de pedidos | Must | N-13 |
| RF-18 | Publicar el sitio de la empresa con un catálogo y datos de contacto administrables | Must | N-01 |
| RF-19 | Gestionar cuentas de clientes: registro al por menor y mayorista con aprobación, ingreso con Google y acceso separado del de los trabajadores | Must | N-06 |
| RF-20 | Mostrar a cada rol un panel con sus tareas y decisiones pendientes | Must | N-05 |
| RF-21 | Centralizar notificaciones y alertas por cuenta, rol y permiso sobre el objeto, con prioridades, historial y seguimiento de atención. | Must | N-05, N-06, N-09 y N-12 |

Nota. Elaboración propia a partir de las necesidades de la sección 3.2.

## Requisitos no funcionales

| ID | Atributo | Requisito y meta | Verificación planificada |
|---|---|---|---|
| RNF-01 | Compatibilidad | Funcionar en navegador de notebook, tablet y teléfono, sin instalar una aplicación nativa | Prueba en tres tamaños de pantalla |
| RNF-02 | Rendimiento | 95 % de las operaciones comunes en 2 segundos o menos, con 20 usuarios simultáneos | Prueba de carga |
| RNF-03 | Rendimiento | Evaluar un pedido en 3 segundos o menos y simular una urgencia en 5 segundos o menos, con 30 órdenes activas | Prueba con datos del caso |
| RNF-04 | Usabilidad | Registrar un avance en máximo tres toques y 10 segundos; SUS de al menos 70 puntos | Prueba con usuarios y cuestionario SUS |
| RNF-05 | Fiabilidad | 50 ciclos de corte de red sin registros perdidos ni duplicados | Prueba de desconexión y reintento |
| RNF-06 | Fiabilidad | 20 reservas simultáneas sin stock negativo | Prueba de concurrencia |
| RNF-07 | Fiabilidad | Disponibilidad mensual de 99 % del servidor | Monitoreo durante las pruebas |
| RNF-08 | Fiabilidad | Pérdida máxima de datos (RPO) de 1 hora y recuperación (RTO) en 4 horas | Simulacro cronometrado de restauración |
| RNF-09 | Seguridad | Roles, permisos por objeto, HTTPS y segundo factor para dueño y administración | Casos de acceso permitido y denegado |
| RNF-10 | Seguridad | Registrar acciones críticas con usuario, fecha, motivo y referencia | Revisión de bitácora |
| RNF-11 | Seguridad | No almacenar datos de tarjetas y confirmar los pagos desde el servidor | Simulación de respuesta adulterada |
| RNF-12 | Seguridad | Tratar solo los datos personales necesarios y limitar su acceso | Revisión de campos y permisos |
| RNF-13 | Mantenibilidad | Cobertura de pruebas de 80 % general y 90 % en reglas críticas | Informe automático de cobertura |

Nota. Elaboración propia. Las metas son propuestas de formulación, no resultados de prueba.

## Reglas de negocio

| ID | Regla | Origen |
|---|---|---|
| RN-01 | Todo pedido tiene un número correlativo único, cualquiera sea su canal | E2 |
| RN-02 | Stock disponible = stock físico − reservas vigentes | E1, PRO |
| RN-03 | Ninguna fecha se confirma al cliente sin aprobación del dueño o de un delegado autorizado | E4 |
| RN-04 | El consumo de cuero incluye 5 % de holgura por fallas de la piel | E1, DOC |
| RN-05 | Los cambios y cancelaciones conservan el historial y liberan solo las reservas no consumidas | PRO |
| RN-06 | Un reintento no genera dos órdenes, reservas, documentos ni avances | PRO |
| RN-07 | La prioridad se ordena por fecha comprometida y luego por categoría del cliente; solo el dueño puede cambiarla | E1, E4 |
| RN-08 | El pedido mínimo de empresas es de 50 correas | E1 |
| RN-09 | Se reservan 46 correas semanales para consumidores y 70 en septiembre y diciembre; su plazo es de 7 días desde el abono de 50 % | E2 |
| RN-10 | Las hebillas de fragua no pueden superar 200 unidades mensuales | E1 |
| RN-11 | Tras el teñido se esperan 4 horas; si termina después de las 14:00, el lote continúa al día siguiente | E1 |
| RN-12 | Dos tiras comparten columna solo si sus largos, con 12 cm adicionales cada una, suman hasta 250 cm | E1 |
| RN-13 | Un pedido que supera el cupo del cliente requiere autorización del dueño | E2, PRO |
| RN-14 | No se puede entregar más de lo terminado | PRO |
| RN-15 | Una compra sugerida no puede exceder la capacidad de bodega de 60 pieles | E1 |

Nota. Elaboración propia. Los códigos de origen corresponden a la tabla de instrumentos.

## Escenarios de verificación funcional

| Caso | Operación de prueba | Resultado esperado |
|---|---|---|
| CA-01 | Registrar un pedido presencial y otro desde el portal | Reciben números distintos y aparecen en una lista común |
| CA-02 | Evaluar un pedido C4-F que supera el tope mensual de fragua | Indica la hebilla como limitante y propone alternativas |
| CA-03 | Evaluar un pedido de cuero café con el stock de la Tabla B.12 | Detecta el faltante y sugiere comprar respetando el lote mínimo |
| CA-04 | Simular un pedido urgente de CL-02 | Muestra los pedidos desplazados, como CL-04, sin guardar cambios |
| CA-05 | Realizar 20 reservas simultáneas sobre el mismo material | El stock disponible nunca queda negativo |
| CA-06 | Registrar avances con la red cortada y restaurarla | Los registros se sincronizan sin pérdidas |
| CA-07 | Repetir una operación tras una interrupción | No se duplican órdenes, reservas ni avances |
| CA-08 | Cancelar un pedido parcialmente fabricado | Libera lo no consumido y conserva el historial |
| CA-09 | Un cliente intenta abrir el pedido de otro cliente | El acceso se rechaza y no se muestran costos |
| CA-10 | Aprobar un pedido de CL-05, que supera su cupo | Exige autorización del dueño |
| CA-11 | Ejecutar la proyección antes de septiembre | Alerta la falta de capacidad y materiales con anticipación |
| CA-12 | Generar el plan de corte de un pedido con varios largos | Respeta la regla de 250 cm y estima las pieles requeridas |
| CA-13 | Simular el rechazo y reintento de una factura | Muestra el estado y no duplica el documento |
| CA-14 | Recibir una confirmación de pago adulterada | El encargo no se confirma |
| CA-15 | Repetir un año de pedidos con y sin sistema | Calcula los indicadores de ambos escenarios |
| CA-16 | Registrar una entrega parcial | Distingue cantidades terminadas, entregadas y pendientes |
| CA-17 | Consultar un lote devuelto | Muestra pedido, cuero, estaciones, defectos y despacho |

Nota. Elaboración propia. Son casos definidos para etapas posteriores y no han sido ejecutados.

## Escenarios de aceptación agregados

| Código | Escenario | Resultado esperado |
|---|---|---|
| CA-18 | Exportar la información contable de un mes | El archivo incluye ventas y compras del período, y sus totales coinciden con el sistema |
| CA-19 | Recibir un lote de cuero con una cantidad menor a la comprada | Aumenta el stock recibido y mantiene la diferencia pendiente |
| CA-20 | Generar una orden e imprimir el QR de un lote | La tablet lee la etiqueta y abre el lote correcto |
| CA-21 | Registrar un pago parcial de una factura vencida | Actualiza el saldo y mantiene el documento en cobranza |
| CA-22 | Desactivar un usuario con una sesión abierta | El usuario pierde el acceso y la acción queda en la bitácora |
| CA-23 | Comprar en la tienda con tarjetas de prueba aprobada y rechazada | Solo el pago aprobado confirma el encargo |

Nota. Elaboración propia.

## Implementación de los indicadores de negocio

| Indicador | Datos de origen | Cálculo | Frecuencia | Responsable |
|---|---|---|---|---|
| OTIF | Pedido, LineaPedido y Despacho | Pedidos completos en fecha / pedidos entregados | Mensual | Dueño |
| Primera respuesta | Pedido y Bitacora | Promedio entre solicitud y primer cambio de estado | Mensual | Administración |
| Confirmación con fecha | Pedido | Promedio entre solicitud y aprobación | Mensual | Administración |
| Error de fecha | Pedido y Despacho | Promedio de diferencia absoluta entre fecha real y prometida | Mensual | Dueño |
| Fechas acertadas | Pedido y Despacho | Entregas con diferencia máxima de un día / entregas | Mensual | Dueño |
| Exactitud de inventario | Material y MovimientoInventario | Conteos coincidentes / conteos | Mensual | Administración |
| Faltas de material | Alerta y Pedido | Eventos que detienen o atrasan un pedido | Mensual | Dueño |
| Rendimiento de cuero | PlanCorte, Lote y MovimientoInventario | Correas obtenidas / pieles consumidas | Por lote | Dueño |
| Error de proyección | Proyeccion y LineaPedido | Error porcentual absoluto medio | Mensual | Dueño |
| Devoluciones | Devolucion y LineaDespacho | Correas devueltas / correas entregadas | Mensual | Administración |
| Trazabilidad integral | Lote, RegistroAvance y LineaDespacho | Lotes con pedido, avance y despacho / lotes | Mensual | Dueño |

Nota. Elaboración propia a partir del modelo de datos.

## Umbrales de seguimiento

| Indicador | Base | Meta | En alerta | Crítico |
|---|---|---|---|---|
| OTIF | 65 % | 90 % | Menos de 90 % | Menos de 75 % |
| Confirmación con fecha | 32 h | 3,3 h | Más de 3,3 h | Más de 8 h |
| Error de fecha | 6,5 días | 2 días | Más de 2 días | Más de 4 días |
| Exactitud de inventario | 70 % | 95 % | Menos de 95 % | Menos de 85 % |
| Faltas de material | 3 al mes | 1 al mes | Más de 1 | Más de 2 |
| Correas de 4 cm por piel | 27,2 | 28,6 | Menos de 28,6 | Menos de 27,5 |

Nota. Elaboración propia. Los umbrales son propuestas y deberán ajustarse con datos de operación.

## Reglas de integridad del modelo

| Regla | Implementación | Riesgo que evita |
|---|---|---|
| El saldo no puede ser negativo | Restricción CHECK y bloqueo de fila en Material | Prometer material inexistente |
| Número de pedido único | Índice único en Pedido.numero | Pedidos duplicados |
| Una operación se aplica una vez | Índices únicos en clave_operacion y clave_cliente | Doble avance, orden o documento |
| Una variante es única | Índice único por producto, color y largo | Productos repetidos |
| El historial no se borra | Estados y anulaciones en vez de eliminación física | Pérdida de trazabilidad |
| No se entrega más de lo terminado | Validación transaccional en servidor | Despachos inconsistentes |
| Todo ajuste tiene motivo | Validación y registro en bitácora | Cambios sin responsable |

Nota. Elaboración propia a partir de las reglas RN-01 a RN-15.

## Almacenamiento local en IndexedDB

| Colección | Contenido | Vigencia | Restricción |
|---|---|---|---|
| Lotes asignados | Código, producto, cantidad y estación | Mientras el lote esté activo | Sin precios, costos ni clientes |
| Cola de registros | Avances y defectos pendientes | Hasta confirmación del servidor | Clave única por registro |
| Sesión de trabajo | Usuario y estación actual | Según expiración de sesión | Se elimina al revocar el acceso |

Nota. Elaboración propia.

## Reglas verificadas mediante pruebas de propiedades

| Módulo | Regla que siempre debe cumplirse | Datos generados |
|---|---|---|
| Inventario | El stock disponible nunca es negativo, y físico = disponible + reservado | Secuencias de reservas, consumos, recepciones y liberaciones |
| Promesa de fecha | Ninguna jornada supera su capacidad y la fecha respeta la llegada de materiales | Colas de pedidos, cantidades y calendarios |
| Simulador | Una simulación no modifica pedidos, reservas ni fechas | Pedidos urgentes sobre colas distintas |
| Abastecimiento | La compra sugerida respeta el lote mínimo y el tope de fragua | Demandas, stocks y plazos |
| Corte | Las franjas no superan el largo disponible y la suma corresponde al pedido | Combinaciones de anchos y largos |
| Sincronización | Repetir un envío con la misma clave crea un solo registro | Envíos repetidos, desordenados e interrumpidos |
| Estados | Un pedido solo avanza mediante transiciones permitidas | Secuencias aleatorias de acciones |

Nota. Elaboración propia.

## Perfiles de carga y estrés

| Perfil | Condición | Duración | Resultado esperado |
|---|---|---|---|
| Carga nominal | 20 usuarios simultáneos en operaciones comunes | 15 minutos | 95 % de respuestas en 2 s o menos |
| Motores | 30 órdenes activas, con evaluaciones y simulaciones | 15 minutos | Evaluación en 3 s y simulación en 5 s o menos |
| Estrés | Aumentos de 20 a 80 usuarios, en escalones de 20 | 5 minutos por escalón | Identificar el límite y recuperar sin intervención |
| Sincronización | Dos tablets envían 200 registros pendientes cada una | Hasta terminar | Sin pérdidas ni duplicados |
| Resistencia | 10 usuarios con actividad continua | 2 horas | Sin aumento sostenido de memoria ni errores |

Nota. Elaboración propia. Los escalones y volúmenes son criterios de diseño de la prueba.

## Trazabilidad entre casos de uso y escenarios

| Caso de uso | Nombre | Escenarios | Alcance |
|---|---|---|---|
| CU-01 | Solicitar pedido | CA-01 | Base |
| CU-02 | Consultar estado | CA-09 | Base |
| CU-03 | Registrar pedido | CA-01 | Base |
| CU-04 | Evaluar pedido | CA-02, CA-03 | Base |
| CU-05 | Calcular fecha | CA-02 | Base |
| CU-06 | Aprobar fecha | CA-10 | Base |
| CU-07 | Reservar materiales | CA-05 | Base |
| CU-08 | Simular pedido urgente | CA-04 | Base |
| CU-09 | Cambiar o cancelar pedido | CA-08 | Condicional |
| CU-10 | Proyectar demanda | CA-11 | Base |
| CU-11 | Revisar alertas | CA-11 | Base |
| CU-12 | Aprobar compra sugerida | CA-03 | Base |
| CU-13 | Recibir materiales | CA-19 | Base |
| CU-14 | Generar orden y lotes | CA-20 | Base |
| CU-15 | Imprimir QR | CA-20 | Base |
| CU-16 | Sugerir corte | CA-12 | Base |
| CU-17 | Registrar avance | CA-06 | Base |
| CU-18 | Trabajar sin conexión | CA-06, CA-07 | Base |
| CU-19 | Registrar defecto | CA-17 | Base |
| CU-20 | Comprar en tienda | CA-14, CA-23 | Base |
| CU-21 | Pagar con Webpay | CA-14, CA-23 | Base |
| CU-22 | Emitir documento tributario | CA-13 | Base |
| CU-23 | Registrar despacho | CA-16 | Base |
| CU-24 | Controlar cobranza | CA-21 | Condicional |
| CU-25 | Exportar información contable | CA-18 | Condicional |
| CU-26 | Ver indicadores | CA-15 | Condicional |
| CU-27 | Comparar con y sin sistema | CA-15 | Base |
| CU-28 | Administrar usuarios | CA-22 | Base |

Nota. Elaboración propia. Condicional indica que el caso depende de historias Should o Could.

## Clasificación de defectos

| Severidad | Definición | Ejemplo | Condición para aprobar |
|---|---|---|---|
| Crítica | Pérdida de datos, riesgo de seguridad o flujo principal detenido | Stock negativo | Ninguno abierto |
| Alta | Función principal incorrecta, sin alternativa razonable | Fecha mal calculada | Ninguno abierto |
| Media | Falla con alternativa disponible | Filtro de un listado | Hasta cinco, con alternativa documentada |
| Baja | Problema visual o de redacción | Texto cortado | Registrados para una mantención |

Nota. Elaboración propia.

### Aclaración de RF-08 y RNF-09 por D-51

En desarrollo local y demos, dueño y administración confirman un código por correo después de la contraseña: seis dígitos, cinco minutos y tres errores. El mismo código se envía a las dos bandejas de prueba autorizadas. No hay sesión completa sin confirmación. Se mantienen permisos por objeto, separación de accesos y HTTPS en servidor. Producción conserva TOTP; el envío compartido no se presenta como diseño productivo. Ver CA-54.1 a CA-54.4 y CA-72.1 a CA-72.3.


## Ampliación RF-21 y HU-81 (12-11-2026)

Estado al 12 de noviembre de 2026: HU-81 implementada y verificada en local antes del nuevo motor; sin despliegue remoto. Evidencia técnica y operación en docs/CENTRO_NOTIFICACIONES_HU81.md y docs/BITACORA_DESARROLLO.md. Pendientes: aceptación en tablet física, definición empresarial de umbrales y política de atención, estimación y calendario. El backlog vigente conserva 82 historias: 79 estimadas por 311 puntos; HU-80, HU-81 y HU-82 sin estimación.

Criterios: CA-81.1 a CA-81.12, detallados en `historias.md` y `HU81_CENTRO_NOTIFICACIONES.md`. RF-21 se relaciona con permisos (RF-08), auditoría (RF-09) y paneles (RF-20); no sustituye la bitácora ni los controles de inventario.

## RF-22 Evaluación de materiales y abastecimiento

Evaluar materiales por pedido y lote y consolidar propuestas de abastecimiento explicables, con revisión de vigencia y aprobación del dueño.

HU-82 se incorpora el 12-11-2026 como ampliación Must, RF-22 e I8, antes del nuevo motor. El backlog queda en 82 historias; se conservan 311 puntos en las 79 estimadas. HU-80, HU-81 y HU-82 no tienen puntos asignados. La aceptación empresarial, la prueba en tablet física y la calendarización permanecen pendientes.

Necesidades N-05, N-06 y N-09; criterios CA-82.1 a CA-82.12. Complementa RF-08, RF-09 y RF-21; reutiliza el inventario y las compras existentes.

## RF-23 y RF-24 Históricos y tablero visual

La ampliación HU-83/HU-84 del 12-11-2026 incorpora RF-23/RF-24 e I9 antes del nuevo motor. El alcance vigente es de 84 historias: 79 estimadas por 311 puntos y HU-80 a HU-84 sin estimación. La implementación y evidencia locales se registran en la bitácora; aceptación en tablet física, validación empresarial y calendario permanecen pendientes. No se despliega al servidor remoto ni se entrena un modelo.

- RF-23 (Must): Consolidar históricos con fuentes, revisión por período, disponibilidad declarada y separación de datos sintéticos y ausentes.
- RF-24 (Must): Visualizar ventas, estacionalidad, inventario, producción, consumo y proveedores mediante gráficos filtrables y evidencia accesible.

CA-83.1 a CA-83.8 y CA-84.1 a CA-84.8; relacionados permisos, auditoría y paneles. No incorpora el motor avanzado.

## RF-25 y RF-26 Unificación visual y armonización cromática

La ampliación HU-85/HU-86 del 12-11-2026 incorpora RF-25/RF-26 e I10 para unificación visual y armonización cromática del sistema antes del nuevo motor. El alcance vigente es de 86 historias: 79 estimadas por 311 puntos y HU-80 a HU-86 sin estimación. La implementación, pruebas y regeneración de las 75 capturas locales se registran en la bitácora; aceptación en tablet física, validación empresarial y calendario permanecen pendientes. No se despliega al servidor remoto ni se altera la lógica de negocio.

- RF-25 (Must): Homologar controles, formularios, barras de filtro, paneles y jerarquía de acciones operativas y públicas con zona táctil mínima de 44 px y sin avisos duplicados.
- RF-26 (Must): Armonizar la paleta cálida de talabartería con contraste WCAG AA y reservar los colores semánticos para alertas, faltantes e indicadores que requieren atención.

CA-85.1 a CA-85.8 y CA-86.1 a CA-86.8; relacionados interfaz operativa, paneles, catálogo público y tablero de análisis.

## RF-27 Motor predictivo

El 14-11-2026 se incorpora HU-87, RF-27 e I11 por instrucción del usuario. El alcance alcanza 87 historias: las 79 estimadas conservan 311 puntos y HU-80 a HU-87 permanecen sin estimar. Se implementa un primer motor predictivo evaluable con los datos de partida del caso; no se exige información empresarial real como condición de desarrollo. No se espera coincidencia exacta con el futuro. Las pruebas, resultados y limitaciones se registran en la bitácora y en backend/evidencia/hu87/. Esta entrega es local. No se incorporan CP-SAT ni nuevas bibliotecas científicas y no se despliega al servidor.

RF-27 (Must): comparar, conservar y explicar pronósticos y escenarios del caso con pedidos, materiales y capacidad. CA-87.1 a CA-87.12.

## RF-28 a RF-33 Perfiles, facturación por período, sitio comercial y BI

El 20-11-2026 se incorporan HU-89 a HU-103, RF-28 a RF-33 e I12 a I15 por instrucción del usuario, tras contrastar con el código su lista de requerimientos y las observaciones del académico guía (exceso de vistas del dueño; roles de finanzas y jefes de sección para un taller que puede crecer; facturación por período). Backlog vigente: 103 historias; las 94 estimadas suman 397 puntos (311 previos más 86 nuevos) y HU-80 a HU-88 siguen por estimar. Aún no se construyen.

| RF | Descripción | Prioridad | Historias |
|---|---|---|---|
| RF-28 | Asignar varios roles por persona con un rol activo, incorporar los roles de finanzas, jefe de producción, jefe de bodega y jefe comercial, reducir el panel del dueño y distinguir cada rol con un color de identidad | Must | HU-89, HU-90, HU-91, HU-103 |
| RF-29 | Facturar por período, eligiendo el mes, el cliente y los despachos que se facturan, y resumir la facturación y la cobranza | Must | HU-92, HU-93 |
| RF-30 | Publicar la ficha de cada producto con el precio minorista y el acceso al canal mayorista | Must | HU-94, HU-95 |
| RF-31 | Validar automáticamente la formalidad comercial de las solicitudes mayoristas antes de que decida el dueño | Must | HU-96, HU-97 |
| RF-32 | Mostrar la pantalla inicial con el logo, la historia de la empresa y un chatbot de preguntas frecuentes administrable | Should | HU-98, HU-99, HU-100 |
| RF-33 | Integrar los datos de clientes, pedidos, inventario, producción, administración y finanzas en un modelo analítico único, con un panel BI filtrable | Must | HU-101, HU-102 |

Criterios CA-89.1 a CA-103.5 en HU89_103_PERFILES_FACTURACION_SITIO_BI.md.

## RF-34 Flujo integrado entre áreas

El 20-11-2026 se incorporan HU-104 a HU-111, RF-34 e I16 por instrucción del usuario, tras la observación del académico guía: las áreas deben trabajar conectadas, con traspasos validados (Finanzas factura solo lo que Bodega confirmó) y el flujo completo a la vista. Complementan I12, en desarrollo. Backlog vigente: 111 historias; las 102 estimadas suman 434 puntos (397 previos más 37 nuevos) y HU-80 a HU-88 siguen por estimar. Aún no se construyen.

| RF | Descripción | Prioridad | Historias |
|---|---|---|---|
| RF-34 | Conectar Ventas, Bodega, Producción, Despacho y Finanzas en un flujo con traspasos validados por cada sección, avisos a la sección siguiente y trazabilidad completa de cada pedido | Must | HU-104 a HU-111 |

Criterios CA-104.1 a CA-111.5 en HU104_111_FLUJO_INTEGRADO.md.

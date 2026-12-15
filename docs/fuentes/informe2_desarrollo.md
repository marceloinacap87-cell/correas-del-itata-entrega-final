INFORMÁTICA Y TELECOMUNICACIONES

DESARROLLO E IMPLEMENTACIÓN DEL PROYECTO DE TÍTULO

Del taller a la fábrica

Sistema web progresivo de planificación de materiales, programación de capacidad y trazabilidad productiva por lote para Correas del Itata SpA

Asignatura: Proyecto de Título – TIHI84

Carrera: Ingeniería en Informática

Sección: 2026/P TIHI84/V-IEI-N8-P1-C1/V Chillán IEI

Académico guía: Christopher Alexander Muñoz Parra

Integrantes: Marcelo Moyano – José Ravanal

Organización: Correas del Itata SpA · Chillán, Región de Ñuble

Noviembre de 2026

CONTENIDO

Índice de contenidos

I. INTRODUCCIÓN	5

II. DETALLE DE LAS TECNOLOGÍAS A IMPLEMENTAR	6

2.1 Plataformas y lenguajes de programación	6

2.2 Base de datos	7

2.3 Frameworks y librerías	7

2.4 Herramientas de desarrollo y entornos	8

2.5 Infraestructura y servicios en la nube	8

2.6 Seguridad de la información	9

2.7 Detalle de hardware y componentes	9

III. ANÁLISIS DE FACTIBILIDADES	10

3.1 Factibilidad técnica	10

3.2 Factibilidad económica	10

3.3 Factibilidad implementativa	12

3.4 Factibilidad legal	12

3.5 Factibilidad ambiental	13

3.6 Síntesis de factibilidades	13

IV. DETALLE DE LA ARQUITECTURA A IMPLEMENTAR	14

4.1 Procesos de negocio	14

4.1.1 Proceso de gestión de pedidos	15

4.1.2 Proceso de abastecimiento	17

4.1.3 Proceso de producción y trazabilidad	19

4.2 Casos de uso y componentes	21

4.2.1 Diagramas de casos de uso	21

4.2.2 Descripción de casos de uso principales	23

4.2.3 Diagrama de componentes	25
4.2.4 Ampliación del alcance: sitio público, cuentas de clientes y paneles	26

4.3 Modelo de datos	28

4.3.1 Diagramas del modelo lógico	29

4.3.2 Reglas de integridad	32

4.3.3 Datos locales en la tablet	32

4.4 Topología de comunicaciones	32

4.5 Infraestructura	34

4.6 Arquitectura de la solución	35

4.7 Síntesis de la arquitectura	36

V. IMPLEMENTACIÓN DE LOS KPI Y SLA	37

5.1 Indicadores clave de desempeño	37

5.2 Acuerdo de nivel de servicio	38

5.3 Monitoreo, reporte y mejora continua	39

VI. PLAN DE PRUEBAS Y NORMAS	40

6.1 Enfoque y alcance	40

6.2 Ambientes y datos de prueba	40

6.3 Tipos de prueba	41

6.4 Pruebas de las reglas críticas	41

6.5 Pruebas de carga y estrés	42

6.6 Pruebas alfa, beta y de aceptación	42

6.7 Trazabilidad de las pruebas	43

6.8 Gestión de defectos y calendario	44

6.9 Normas y estándares	45

6.10 Síntesis del plan	46

VII. PLAN DE IMPLEMENTACIÓN	47

7.1 Puesta en marcha	47

7.2 Gestión de disponibilidad	48

7.3 Gestión de continuidad	49

7.4 Plan de mantención	50

7.4.1 Gestión de configuración	50

7.4.2 Gestión de cambios	50

7.4.3 Gestión de incidentes	51

7.5 Gobierno de TI y prácticas de servicio	52

7.6 Síntesis del plan	52

VIII. CONCLUSIONES	53

8.1 Tecnologías y factibilidades	53

8.2 Arquitectura	53

8.3 Calidad y servicio	53

8.4 Implementación y operación	53

8.5 Condiciones pendientes	53

8.6 Conclusión general	54

IX. REFERENCIAS BIBLIOGRÁFICAS	55

X. ANEXOS	59


# I. INTRODUCCIÓN

El presente informe desarrolla la etapa de diseño e implementación del sistema formulado para Correas del Itata SpA. El informe de formulación identificó que la empresa compromete pedidos sin relacionar capacidad, materiales, proveedores y avance real, y definió un sistema web progresivo de apoyo a esas decisiones. Este documento transforma esa propuesta en especificaciones técnicas para construir, probar y poner en operación la solución.

El contenido comprende el detalle de las tecnologías, las factibilidades, la arquitectura, los indicadores y niveles de servicio, el plan de pruebas y el plan de implementación. Las decisiones mantienen la trazabilidad con las necesidades N-01 a N-13, los requisitos RF-01 a RF-17 y los escenarios CA-01 a CA-17 del informe de formulación, que el plan de pruebas amplía hasta CA-23. Los valores del caso siguen siendo parámetros adaptados, de acuerdo con el Anexo D de ese informe.


# II. DETALLE DE LAS TECNOLOGÍAS A IMPLEMENTAR

Este capítulo define las tecnologías específicas de la solución. El informe de formulación comparó alternativas generales; aquí se precisan versiones, componentes y condiciones de uso. Las versiones corresponden a las publicadas en noviembre de 2026 y se fijarán al iniciar la construcción, para que el entorno sea reproducible.


## 2.1 Plataformas y lenguajes de programación

La selección se evaluó con una matriz ponderada, que asigna un peso a cada criterio según su importancia para el caso. La adecuación al negocio tiene el mayor peso porque el sistema debe resolver transacciones, permisos y cálculos. El rendimiento tiene menor peso debido a que el volumen esperado es moderado.

Tabla 1

Matriz de decisión de plataforma de servidor

| Criterio | Peso (%) | Python y Django | TypeScript y NestJS | Java y Spring Boot | PHP y Laravel |
|---|---|---|---|---|---|
| Adecuación al negocio | 30 | 5 | 3 | 4 | 4 |
| Compatibilidad e integración | 20 | 5 | 4 | 4 | 4 |
| Curva de aprendizaje | 15 | 4 | 3 | 2 | 4 |
| Comunidad y soporte | 15 | 5 | 5 | 5 | 4 |
| Rendimiento | 10 | 3 | 4 | 5 | 3 |
| Costo | 10 | 5 | 5 | 4 | 5 |
| Puntaje ponderado | 100 | 4,65 | 3,80 | 3,95 | 4,00 |

Nota. Elaboración propia. Escala de 1 a 5, donde 5 es el mejor resultado. Los puntajes son una valoración del equipo.

La Tabla 1 entrega a Python y Django el mayor puntaje, con 4,65. Su ventaja se explica por la integración de usuarios, permisos, administración, datos y API, y por la facilidad para expresar los cálculos de planificación. Java obtiene el mayor puntaje en rendimiento, pero ese criterio no es limitante para unos 153 pedidos mensuales. La matriz no demuestra una superioridad general de Python: ordena una decisión según las condiciones de esta empresa. La curva de aprendizaje debe confirmarse con la experiencia real del equipo en la factibilidad técnica.

Tabla 2

Plataformas y lenguajes seleccionados

| Capa | Tecnología | Versión prevista | Licencia | Función |
|---|---|---|---|---|
| Servidor | Python | 3.12 o superior | PSF | Reglas de negocio, cálculos y tareas |
| Servidor | Django | 5.2 LTS | BSD-3-Clause | Plataforma web, datos, usuarios y plantillas |
| API | Django REST Framework | 3.18 | BSD-3-Clause | Servicios para React y la PWA |
| Interfaz | TypeScript | 6.0 | Apache-2.0 | Lenguaje de las pantallas interactivas |
| Interfaz | React | 19 | MIT | Evaluador, simulador, Gantt y taller |
| Construcción | Vite | 8 | MIT | Compilación de archivos estáticos |

Nota. Elaboración propia a partir de los registros PyPI y npm, consultados en noviembre de 2026.

La Tabla 2 fija la pila principal. Se mantiene Django 5.2 aunque existe una versión más reciente, porque 5.2 es una versión de soporte extendido y recibe correcciones de seguridad hasta abril de 2028. Para un sistema que debe mantenerse con pocos cambios, la estabilidad tiene más valor que disponer de funciones recientes. TypeScript se prefiere a JavaScript porque agrega verificación de tipos a los datos que llegan desde la API, lo que reduce errores en las pantallas de mayor complejidad. TypeScript se fija en la versión 6.0 y no en la 7.0, la más reciente, porque typescript-eslint, la herramienta que revisa el código, solo admite versiones anteriores a la 6.1; se actualizará cuando sea compatible.


## 2.2 Base de datos

Tabla 3

Estimación anual de volumen de datos

| Tipo de registro | Cálculo | Registros al año |
|---|---|---|
| Pedidos | 162 de empresas y 1.680 de consumidores | 1.842 |
| Líneas de pedido | Promedio estimado de 2 por pedido | 3.684 |
| Lotes | 3 por pedido de empresa y 52 semanales | 538 |
| Avances de producción | Inicio y término en 8 estaciones por lote | 8.608 |
| Movimientos de inventario | Estimación por pedidos, compras y ajustes | 10.000 |
| Documentos y pagos | Un documento por pedido, más ajustes | 4.000 |
| Bitácora de auditoría | Estimación de acciones críticas | 20.000 |
| Total |  | 48.672 |

Nota. Elaboración propia a partir del Anexo B del informe de formulación. Los promedios son supuestos de dimensionamiento.

La Tabla 3 muestra que el sistema generaría cerca de 49.000 registros al año, una cantidad baja para una base relacional. Por lo tanto, el volumen no condiciona la elección. El factor decisivo es la estructura: pedidos, materiales, reservas y lotes están fuertemente relacionados y deben mantenerse consistentes. Se selecciona PostgreSQL 17 gestionado, ya que ofrece transacciones, restricciones, control de concurrencia y cifrado en tránsito y en reposo. IndexedDB se usa en la tablet solo como almacenamiento temporal. Redis se utiliza como intermediario de tareas y no guarda información oficial.


## 2.3 Frameworks y librerías

Tabla 4

Librerías de la solución

| Librería | Versión | Licencia | Uso | Requisitos |
|---|---|---|---|---|
| django-allauth | 65 | MIT | Inicio de sesión, segundo factor y límites de intentos | RF-08, RNF-09 |
| Celery | 5.7 | BSD-3-Clause | Reintentos, avisos y tareas programadas | RF-11, RF-16 |
| psycopg | 3.3 | LGPL-3.0 | Conexión con PostgreSQL | RF-05 |
| segno | 1.6 | BSD-3-Clause | Generación de códigos QR | RF-03 |
| WeasyPrint | 70 | BSD-3-Clause | Etiquetas y documentos PDF | RF-03, RF-16 |
| transbank-sdk | 6.1 | BSD-3-Clause | Integración con Webpay Plus | RF-16 |
| vite-plugin-pwa y Workbox | 2.0 y 7.4 | MIT | Service Worker y funcionamiento sin conexión | RF-14 |
| Dexie | 4.4 | Apache-2.0 | Cola local sobre IndexedDB | RF-14 |
| barcode-detector | 3.2 | MIT | Lectura de QR con la cámara | RF-06 |
| TanStack Query | 5 | MIT | Consulta y actualización de datos en React | RF-02, RF-11 |
| frappe-gantt | 1.2 | MIT | Visualización de la programación | RF-02 |

Nota. Elaboración propia a partir de PyPI y npm, consultados en noviembre de 2026. Las licencias de segno y WeasyPrint deben confirmarse al instalar.

La Tabla 4 aplica un criterio simple: se reutilizan librerías para problemas que ya están resueltos, y se reserva el desarrollo propio para los motores de fecha, abastecimiento, corte y sincronización. Todas las opciones listadas son de código abierto, de modo que no generan pago de licencias. Sin embargo, cada dependencia es también un riesgo de mantención, por lo que se revisarán sus vulnerabilidades mediante pip-audit y las alertas del repositorio. Si una librería secundaria causa problemas, como el visor de Gantt, podrá reemplazarse sin afectar las reglas del servidor. Por la misma razón, la lectura de QR usa barcode-detector, que implementa la interfaz estándar de detección de códigos del navegador; se descartó html5-qrcode porque no publica nuevas versiones desde abril de 2023.


## 2.4 Herramientas de desarrollo y entornos

Tabla 5

Herramientas de desarrollo

| Necesidad | Herramienta | Motivo |
|---|---|---|
| Edición de código | Visual Studio Code | Soporta Python y TypeScript en un mismo entorno |
| Control de versiones | Git y GitHub | Historial, revisión y trabajo en paralelo |
| Tablero Kanban | GitHub Projects | Vincula historias, cambios y evidencia |
| Entorno reproducible | Docker y Docker Compose | Mismo ambiente en ambos computadores y en el servidor |
| Calidad de código | Ruff y ESLint | Revisión automática de estilo y errores |
| Integración continua | GitHub Actions | Ejecuta pruebas y controles ante cada cambio |
| Diagramas | Bizagi o draw.io | Modelos BPMN y UML |
| Pruebas de API | Pruebas automatizadas y Postman | Verificación de servicios |

Nota. Elaboración propia.

La Tabla 5 prioriza que el trabajo pueda repetirse en otro equipo. Docker evita diferencias entre computadores, y el archivo de dependencias fija las versiones usadas. El proyecto usará tres ambientes: desarrollo, en cada computador; pruebas, con datos del caso y servicios externos en modo de prueba; y producción, para la versión desplegada. Separarlos impide que una prueba afecte los datos de operación.


## 2.5 Infraestructura y servicios en la nube

Tabla 6

Comparación de proveedores de nube

| Proveedor | Ventaja | Limitación para el caso | Evaluación |
|---|---|---|---|
| DigitalOcean | Precios simples, base gestionada y baja complejidad | Sin región en Chile | Seleccionado |
| Google Cloud | Región en Santiago y amplia oferta | Mayor configuración y facturación por muchos servicios | Alternativa principal |
| AWS | Oferta muy amplia y región anunciada en Chile | Mayor complejidad para un sistema pequeño | Descartado |
| Microsoft Azure | Integración empresarial y región anunciada | No aporta una ventaja concreta al caso | Descartado |

Nota. Elaboración propia. El estado de las regiones debe revisarse en los sitios de cada proveedor antes de contratar.

La Tabla 6 reconoce una desventaja de la opción elegida: el servidor quedará fuera de Chile. Se acepta porque la operación del taller tolera desconexiones, los usuarios son pocos y la meta de 2 segundos no depende de una latencia mínima, aunque deberá comprobarse en las pruebas. También deberá revisarse su efecto en la transferencia internacional de datos personales. El dimensionamiento inicial considera un servidor de 4 GB y una base de datos de 2 GB, por unos USD 59 mensuales, con posibilidad de crecer sin cambiar la arquitectura. La base gestionada incluye recuperación a un punto dentro de los siete días anteriores, lo que apoya el objetivo de pérdida máxima de una hora.


## 2.6 Seguridad de la información

Tabla 7

Tecnologías y medidas de seguridad

| Control | Tecnología o medida | Riesgo que reduce |
|---|---|---|
| Cifrado en tránsito | HTTPS con TLS en todas las conexiones | Captura de datos |
| Cifrado en reposo | Base de datos gestionada cifrada | Exposición de respaldos o discos |
| Contraseñas | Hash con Argon2 | Robo de credenciales |
| Segundo factor | Código por correo en local/demo; TOTP en producción (D-51) | Robo de cuentas críticas |
| Límite de intentos | Reglas de inicio de sesión y del servidor web | Ataques por fuerza bruta |
| Políticas de acceso | Roles y permisos por objeto en Django y API | Acceso indebido |
| Protección web | CSRF, política CSP y encabezados seguros | Ataques web comunes |
| Secretos | Variables protegidas fuera del repositorio | Filtración de claves |
| Dependencias | pip-audit, npm audit y Bandit | Vulnerabilidades conocidas |
| Datos personales | Minimización, permisos y atención de solicitudes | Incumplimiento legal |

Nota. Elaboración propia. El diseño considera OWASP e ISO/IEC 27001:2022 como referencias.

La Tabla 7 convierte los riesgos del informe de formulación en controles concretos. El segundo factor se aplicará al dueño y a la administración, que pueden modificar decisiones críticas o ver información sensible. Las tarjetas no pasan por el sistema, ya que el pago se realiza en Webpay. El tratamiento de datos debe considerar la Ley 19.628 y la Ley 21.719, además de revisar la vigencia de esta última antes de la entrega final.

[DECISIÓN DE DISEÑO D-51, 11-11-2026] En desarrollo local y en la demostración del servidor, el dueño y la administración ingresan con contraseña y un código de seis dígitos enviado por correo. El código vence en cinco minutos; tres intentos incorrectos cancelan el ingreso pendiente y no se permite acceder al panel antes de validarlo. Se reemplaza la aplicación autenticadora en estos entornos. Los operarios y clientes conservan su acceso habitual. Las dos bandejas de prueba autorizadas reciben el mismo código; los destinatarios y las credenciales SMTP se configuran fuera del repositorio. Esta distribución compartida se limita a pruebas. La configuración de producción conserva TOTP hasta una decisión y validación específicas. El envío aceptado por SMTP y las pruebas automatizadas no acreditan por sí solos la recepción en ambas bandejas ni una validación productiva.


## 2.7 Detalle de hardware y componentes

Tabla 8

Hardware requerido para la operación

| Equipo | Cantidad | Referencia | Precio con IVA | Uso |
|---|---|---|---|---|
| Tablet Android | 2 | Samsung Galaxy Tab A9 | $455.980 | Registro de avance y QR |
| Impresora térmica | 1 | Xprinter 420B | $85.000 | Etiquetas de lote |
| Sistema Wi-Fi | 1 | TP-Link Deco M4, 2 unidades | $93.990 | Cobertura hacia el taller |
| UPS | 1 | 600 VA | $34.990 | Respaldo de la red |
| Notebook | 1 | Equipo existente | $0 | Administración |
| Total |  |  | $669.960 |  |

Nota. Elaboración propia. Precios públicos consultados en noviembre de 2026. No constituyen cotizaciones formales.

La Tabla 8 resume el hardware que requiere la empresa. Las tablets usan su cámara para leer códigos, por lo que no se necesitan lectores físicos. La red mejora la cobertura, pero no elimina los cortes del proveedor de internet. Debe comprobarse que la impresora imprima códigos QR legibles con la resolución y el tamaño de etiqueta definidos. Con estos elementos, el capítulo define la base tecnológica sobre la cual se evalúan las factibilidades.


# III. ANÁLISIS DE FACTIBILIDADES

Este capítulo evalúa si la solución puede construirse, financiarse, operar en la empresa y cumplir sus condiciones legales y ambientales. Las factibilidades se analizan en conjunto, porque una decisión en una de ellas afecta a las demás: por ejemplo, el costo limita la infraestructura, y las horas disponibles limitan el alcance.


## 3.1 Factibilidad técnica

Tabla 9

Capacidad técnica del equipo y riesgos

| Área | Situación del equipo | Riesgo técnico | Acción |
|---|---|---|---|
| Django y Django REST Framework | Dominio declarado | Bajo | Usar patrones ya conocidos |
| React | Dominio declarado | Bajo | Limitarlo a pantallas interactivas |
| PostgreSQL y concurrencia | Por confirmar | Medio | Pruebas tempranas de reservas |
| PWA y sincronización | Por confirmar | Alto | Prototipo en el incremento I4 |
| Algoritmos de planificación | Desarrollo propio | Alto | Casos pequeños antes de integrar |
| OpenFactura y Webpay | Por confirmar | Medio | Adaptadores y ambientes de prueba |
| Docker y despliegue | Por confirmar | Medio | Automatizar desde el primer incremento |

Nota. Elaboración propia. El dominio de Django y React fue informado por el equipo.

La Tabla 9 muestra que el riesgo no se concentra en las herramientas principales, porque el equipo domina Django y React. Los mayores desafíos son específicos del problema: sincronizar sin perder ni duplicar registros, y programar pedidos con varias restricciones. Por ello se prueban temprano, antes de que otras funciones dependan de ellos.

La infraestructura también es suficiente. El volumen estimado es de unos 49.000 registros al año y el número de usuarios simultáneos es bajo, por lo que un servidor pequeño cubre la demanda inicial. Las tecnologías son maduras, cuentan con documentación oficial y no requieren integrarse con sistemas previos, salvo los servicios de documentos y pagos. El principal requisito físico es mejorar la cobertura Wi-Fi hacia el taller, aunque el diseño tolera sus cortes. Se concluye que el proyecto es técnicamente factible, con riesgos identificados en sincronización y algoritmos.


## 3.2 Factibilidad económica

La evaluación compara los costos del sistema con los beneficios esperados por la empresa en un horizonte de cinco años. Usa una tasa de descuento de 12 %, impuesto de 20 % y una adopción de 60 %, 85 % y 100 % desde el tercer año. El detalle y las fórmulas se encuentran en la planilla del Anexo E.

Tabla 10

Inversión inicial

| Ítem | Cálculo | Monto |
|---|---|---|
| Desarrollo | 540 horas a $8.000 | $4.320.000 |
| Equipos netos de IVA | Tablets, impresora, Wi-Fi y UPS | $562.992 |
| Implementación | 60 horas a $8.000 | $480.000 |
| Contingencia | 10 % | $536.299 |
| Inversión total |  | $5.899.291 |

Nota. Elaboración propia a partir del Anexo E.

La Tabla 10 valoriza el trabajo de desarrollo para medir el costo real de la solución. Si la empresa no paga ese trabajo, su desembolso inicial baja a unos $1,15 millones.

Tabla 11

Costos y beneficios anuales

| Concepto | Detalle | Monto anual |
|---|---|---|
| Costo | Soporte | $1.440.000 |
| Costo | Hosting y base de datos | $658.440 |
| Costo | Comisión de Webpay | $458.250 |
| Costo | OpenFactura y firma electrónica | $371.790 |
| Costo | Notificaciones, etiquetas y dominio | $170.000 |
| Total de costos |  | $3.098.480 |
| Beneficio | Menos cuero comprado | $3.500.000 |
| Beneficio | Tiempo de gestión | $2.640.000 |
| Beneficio | Ventas recuperadas | $1.898.295 |
| Beneficio | Menos descuentos por atraso | $751.800 |
| Beneficio | Cobranza, devoluciones e inventario | $678.522 |
| Total de beneficios | Con adopción completa | $9.468.617 |

Nota. Elaboración propia a partir del Anexo E. Los beneficios son supuestos del caso, no resultados medidos.

La Tabla 11 muestra que el mayor beneficio proviene del cuero, porque se traduce directamente en menos compras. El tiempo de gestión requiere mayor cautela: no representa dinero disponible, salvo que ese tiempo se use en tareas productivas. Por esta razón se evalúa también un escenario que lo excluye.

Tabla 12

Resultados por escenario

| Escenario | Inversión | VAN | TIR | Recuperación | ROI a 5 años |
|---|---|---|---|---|---|
| Base | $5,90 M | $9,63 M | 59,5 % | 1,7 años | 276,1 % |
| Desarrollo sin cobro | $1,15 M | $13,60 M | 247,6 % | 0,5 años | 1.751,1 % |
| Sin valorar el tiempo | $5,90 M | $2,96 M | 28,0 % | 2,7 años | 116,8 % |
| 60 % del beneficio | $5,90 M | $0,02 M | 12,1 % | 3,7 años | 47,5 % |
| 540 horas a $20.000 | $13,03 M | $3,55 M | 21,5 % | 2,9 años | 81,3 % |
| 1.044 horas a $20.000 | $24,12 M | −$6,18 M | 2,1 % | 4,7 años | 7,1 % |

Nota. Elaboración propia a partir del Anexo E, calculado en Excel.

La Tabla 12 indica que el caso base es rentable, con un VAN de $9,63 millones y recuperación en 1,7 años. Sin embargo, el resultado es sensible. Si se logra solo el 60 % de los beneficios, el VAN queda prácticamente en cero. Además, si el desarrollo completo se contratara a valor de mercado con 1.044 horas, el proyecto no se justificaría para una sola empresa. Por lo tanto, la factibilidad depende de mantener un costo de desarrollo acotado y de alcanzar la mejora en el cuero y en las entregas.

En cuanto al financiamiento, la empresa puede cubrir el desembolso inicial con fondos propios, ya que su resultado después de impuesto se estima en $25,7 millones al año. Los fondos públicos son una opción complementaria: Sercotec ha mantenido líneas como Kit Digital y Crece, aunque sus condiciones y plazos varían por región y convocatoria. Se concluye que el proyecto es económicamente factible para la empresa en el escenario base, con la condición de medir sus beneficios.


## 3.3 Factibilidad implementativa

Tabla 13

Condiciones para implementar la solución

| Factor | Situación | Evaluación | Respuesta |
|---|---|---|---|
| Personal interno | Cuatro usuarios, sin personal de TI | Suficiente para operar | Interfaz simple y roles claros |
| Soporte técnico | La empresa no puede mantener el sistema sola | Requiere apoyo externo | Contrato de 10 horas mensuales |
| Capacitación | Usuarios con baja experiencia en sistemas | Necesaria | 20 horas de capacitación, organizadas por rol |
| Datos iniciales | Información en agendas | Requiere preparación | Carga inicial y conteo físico |
| Tiempo de desarrollo | 300 horas para 174 puntos Must | Exigente | Cinco incrementos y prioridad al flujo central |
| Puesta en marcha | Operación continua, con peaks | Evitar septiembre y diciembre | Implantación gradual en meses de menor carga |

Nota. Elaboración propia.

La Tabla 13 muestra que la implementación es viable, pero depende de dos condiciones. La primera es contar con soporte después de la entrega, porque la empresa no tiene personal técnico. La segunda es elegir un momento adecuado: iniciar durante un peak aumentaría el riesgo de abandono. En la demanda del caso, los meses con menor carga son febrero, junio y julio. El dominio de Django y React reduce el riesgo del plazo, aunque 1,7 horas por punto sigue siendo una condición exigente. Se concluye que la solución es factible si se respeta la priorización definida.


## 3.4 Factibilidad legal

Tabla 14

Normativa aplicable

| Materia | Exigencia | Respuesta de la solución | Pendiente |
|---|---|---|---|
| Datos personales | Ley 19.628 y Ley 21.719 | Minimización, permisos, bitácora y atención de solicitudes | Confirmar fecha de vigencia y transferencia internacional |
| Documentos tributarios | Emisión electrónica y conservación por seis años | Proveedor autorizado y almacenamiento de documentos | Confirmar con contador y SII |
| Venta a consumidores | Ley 19.496: información y retracto | Tienda informa condiciones y confirma la compra | Revisar exclusiones para productos por encargo |
| Pagos | Protección de datos de tarjeta | El pago ocurre en Webpay | Contrato con Transbank |
| Licencias de software | Cumplir licencias de código abierto | Registro de dependencias y licencias | Confirmar segno y WeasyPrint |
| Propiedad del software | Definir titularidad del desarrollo | Acuerdo entre equipo y empresa | Redactar acuerdo |
| Trabajadores | Informar el uso de registros de avance | Registro por lote, no vigilancia personal | Comunicar antes de usar |

Nota. Elaboración propia. Este análisis no reemplaza una revisión de un abogado o contador.

La Tabla 14 indica que no existen impedimentos legales para el proyecto, pero sí condiciones por cerrar. La principal es la protección de datos: la Ley 21.719 tiene vigencia prevista para el 1 de diciembre de 2026, aunque el Senado aprobó postergarla al 15 de octubre de 2027 y el proyecto seguía en trámite en la Cámara a inicios de noviembre de 2026. El diseño adopta sus principios sin esperar esa definición. En la tienda, la Ley 19.496 contempla el retracto en compras a distancia, con exclusiones reglamentarias; debe confirmarse si las correas fabricadas a medida quedan excluidas. En materia tributaria, los documentos electrónicos deben conservarse durante seis años. Se concluye que el proyecto es legalmente factible, sujeto a estas confirmaciones.


## 3.5 Factibilidad ambiental

Tabla 15

Aspectos ambientales

| Aspecto | Situación | Efecto de la solución | Medida |
|---|---|---|---|
| Cuero | Pérdida de rendimiento y retazos | Reduce unas 28 pieles compradas al año | Plan de corte y registro de retazos |
| Residuos de cuero | Unos 175 kg desechados al año | Permite medir y reutilizar | Destinar retazos a subproductos |
| Papel | Agendas, órdenes y documentos | Disminuye su uso | Registros y documentos electrónicos |
| Tintes y solventes | Generan envases y residuos | No cambia directamente | Registrar y gestionar su retiro autorizado |
| Equipos electrónicos | Se agregan tablets, red y UPS | Generan residuos al final de su vida útil | Reposición planificada y gestión según Ley 20.920 |
| Energía | Servidor en la nube y equipos | Consumo bajo | Servidor dimensionado a la demanda |

Nota. Elaboración propia a partir del Anexo A y del Anexo B del informe de formulación.

La Tabla 15 muestra un efecto ambiental favorable, aunque acotado. El principal aporte es usar menos cuero para producir lo mismo. El sistema agrega equipos electrónicos, cuya gestión al término de su vida útil se relaciona con la Ley 20.920 y sus decretos. El manejo de tintes y solventes es una obligación de la empresa que el software no reemplaza, y sus exigencias específicas deben verificarse. Se concluye que el proyecto es ambientalmente factible.


## 3.6 Síntesis de factibilidades

Tabla 16

Resultado de las factibilidades

| Factibilidad | Resultado | Condición principal |
|---|---|---|
| Técnica | Factible | Resolver temprano sincronización y algoritmos |
| Económica | Factible | Costo de desarrollo acotado y beneficios mínimos de 60 % |
| Implementativa | Factible con condiciones | Soporte externo, capacitación y prioridad del alcance |
| Legal | Factible con condiciones | Confirmar datos personales, retracto y tributación |
| Ambiental | Factible | Gestionar residuos que el sistema no reemplaza |

Nota. Elaboración propia.

La Tabla 16 muestra que no se identificaron impedimentos para continuar. Las condiciones se relacionan entre sí: reducir el alcance protege el plazo, y un alcance menor también limita los beneficios. Por ello, la construcción debe priorizar las funciones que producen los mayores efectos económicos y operativos: promesa de fecha, abastecimiento, corte y registro en el taller.


# IV. DETALLE DE LA ARQUITECTURA A IMPLEMENTAR

Este capítulo describe cómo se organiza la solución, desde sus procesos de negocio hasta sus componentes técnicos. Los modelos se presentan del nivel más cercano al negocio al más cercano a la infraestructura, de modo que cada decisión técnica pueda relacionarse con una actividad de la empresa.


## 4.1 Procesos de negocio

Los procesos se modelan con BPMN 2.0.2, que permite representar participantes, actividades, decisiones y mensajes con una notación estándar. Se seleccionaron los tres procesos con mayor efecto sobre el problema. En los diagramas, las actividades rojas corresponden al sistema, el signo más identifica un subproceso y las líneas punteadas son mensajes entre participantes.

Tabla 17

Procesos de negocio modelados

| Proceso | Objetivo | Inicio | Subproceso | Requisitos |
|---|---|---|---|---|
| Gestión de pedidos | Responder con una fecha respaldada | Solicitud del cliente | Evaluar pedido | RF-01, RF-02, RF-05, RF-09, RF-11 |
| Abastecimiento | Evitar faltas y compras excesivas | Revisión diaria | Calcular compra sugerida | RF-05, RF-12 |
| Producción y trazabilidad | Fabricar y seguir cada lote | Orden aprobada | Registrar avance y sincronizar | RF-03, RF-06, RF-07, RF-13, RF-14, RF-15 |

Nota. Elaboración propia a partir de los requisitos del informe de formulación.

La Tabla 17 muestra que los procesos cubren las decisiones centrales de la empresa: qué prometer, qué comprar y cómo fabricar. Cada uno incluye un subproceso donde se concentra la lógica de ingeniería, lo que permite mantener legible el proceso principal y detallar por separado las reglas.

Para facilitar su lectura, los diagramas se presentan en páginas horizontales. Además, todos se entregan en alta calidad y en formatos PNG, PDF y SVG en la carpeta Anexo_Diagramas, que corresponde al Anexo F.


### 4.1.1 Proceso de gestión de pedidos

Figura 1

Proceso de gestión de pedidos

Nota. Elaboración propia con notación BPMN 2.0.2.

La Figura 1 comienza cuando un cliente envía una solicitud. La administración la registra y el sistema evalúa si es posible cumplirla. El dueño revisa la fecha, la causa de la limitante y el efecto sobre otros pedidos. Si aprueba, el sistema reserva los materiales antes de comunicar la propuesta, de modo que la fecha informada al cliente quede respaldada y ese material no se prometa a otro pedido. Si el cliente acepta, se crea la orden de trabajo. Si rechaza o no responde dentro del plazo definido, la reserva se libera. El cliente se modela como un participante separado porque actúa fuera de la empresa.

Figura 2

Subproceso Evaluar pedido

Nota. Elaboración propia con notación BPMN 2.0.2.

La Figura 2 detalla el principal cálculo del sistema. Tras obtener los materiales y el saldo disponible, se ejecutan tres verificaciones en paralelo: capacidad, topes de proveedor y cupo del cliente. Las compuertas paralelas indican que deben completarse las tres antes de continuar. Luego se identifica la limitante, es decir, la restricción que determina la fecha, y se calculan el margen y las alternativas. Este subproceso responde a los escenarios CA-02 y CA-03, en que el sistema debe explicar una falta de hebillas o de cuero.


### 4.1.2 Proceso de abastecimiento

Figura 3

Proceso de abastecimiento

Nota. Elaboración propia con notación BPMN 2.0.2.

La Figura 3 se inicia con una revisión diaria, representada por un evento de tiempo. Si un material queda bajo su punto de reorden, el sistema calcula una compra y el dueño decide si la aprueba. La administración emite la orden y el proveedor responde como participante externo. Al recibir los materiales se controla su conformidad; incluso si hay diferencias, estas se registran antes de actualizar el stock. De esta forma, la compra deja de depender de la observación de la bodega, sin eliminar la decisión del dueño.

Figura 4

Subproceso Calcular compra sugerida

Nota. Elaboración propia con notación BPMN 2.0.2.

La Figura 4 muestra que una compra no se obtiene solo restando stock. La cantidad se ajusta a lotes mínimos y luego se verifica contra la bodega de 60 pieles y el crédito disponible. Si no cabe, se divide en entregas, como ocurre en septiembre, cuando el consumo se acerca a 75 pieles. Finalmente, se elige el proveedor según el plazo requerido, lo que permite comparar la curtiembre con el distribuidor de respaldo cuando existe urgencia.


### 4.1.3 Proceso de producción y trazabilidad

Figura 5

Proceso de producción y trazabilidad

Nota. Elaboración propia con notación BPMN 2.0.2.

La Figura 5 parte de una orden aprobada. El sistema genera el plan de corte y la administración imprime el QR del lote. Los operarios fabrican y registran el avance en cada estación, por lo que esta actividad se repite hasta terminar el recorrido. Cada registro actualiza fechas y avisos. Después, el dueño controla la calidad: si el lote no se aprueba, se registra el defecto y se vuelve a fabricar la parte necesaria. Si se aprueba, la administración despacha y emite el documento, y el sistema cierra la trazabilidad.

Figura 6

Subproceso Registrar avance y sincronizar

Nota. Elaboración propia con notación BPMN 2.0.2.

La Figura 6 representa la tolerancia a desconexiones. El registro se guarda primero en la tablet, por lo que no depende de la señal. Si no hay conexión, el proceso espera y envía el dato al volver la red. El servidor valida al usuario, el permiso y el estado del lote, y comprueba la clave única. Si la clave ya existe, no repite la operación y solo confirma la recepción. Este diseño responde directamente a los requisitos RNF-05 y RF-14, y será evaluado en los escenarios CA-06 y CA-07.


## 4.2 Casos de uso y componentes


### 4.2.1 Diagramas de casos de uso

Los casos de uso muestran qué puede hacer cada actor con el sistema, sin describir su funcionamiento interno. Se usa la notación UML, en la que «include» indica un comportamiento obligatorio y «extend» uno que ocurre solo bajo cierta condición. Los casos en rojo concentran la lógica de decisión. Se presentan tres diagramas para mantener su lectura.

Figura 7

Casos de uso de pedidos y planificación

Nota. Elaboración propia con notación UML.

La Figura 7 muestra que evaluar y simular dependen del cálculo de fecha, y que aprobar incluye reservar materiales. Esto refleja la decisión de reservar al momento de la aprobación del dueño.

Figura 8

Casos de uso de abastecimiento y producción

Nota. Elaboración propia con notación UML.

La Figura 8 separa las decisiones del dueño, las tareas administrativas y el trabajo de los operarios. Trabajar sin conexión extiende el registro de avance, porque solo ocurre cuando falla la señal.

Figura 9

Casos de uso de venta y control

Nota. Elaboración propia con notación UML.

La Figura 9 incluye a Webpay y OpenFactura como actores externos, ya que son sistemas con los que la solución interactúa. Comparar con y sin sistema entrega la evidencia para evaluar la línea base.

Tabla 18

Catálogo de casos de uso

| ID | Caso de uso | Actor | Historias |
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

Nota. Elaboración propia. Las historias de configuración y parámetros son funciones de apoyo de estos casos.

La Tabla 18 relaciona los 28 casos de uso con el backlog. Los casos agrupan historias que forman una misma interacción, por lo que su número es menor que el de historias. Esto permite mantener la trazabilidad sin repetir cada función de configuración en los diagramas.


### 4.2.2 Descripción de casos de uso principales

A continuación se describen los seis casos con mayor complejidad o riesgo. La especificación completa de los 28 casos de uso se encuentra en el Anexo G. Cada descripción incluye su flujo básico, alternativas y pruebas asociadas.

Tabla 19

Especificación de CU-04 Evaluar pedido

| Elemento | Descripción |
|---|---|
| Actor | Dueño |
| Objetivo | Obtener una recomendación sobre una solicitud |
| Precondición | Pedido registrado; productos, tiempos y materiales configurados |
| Flujo básico | 1. El dueño abre la solicitud. 2. El sistema calcula materiales y saldo disponible. 3. Programa el pedido en la cola. 4. Verifica topes de proveedor y cupo. 5. Muestra fecha, limitante, margen y alternativas. |
| Flujo alternativo | Si falta material, muestra la compra requerida y su efecto en la fecha. Si faltan parámetros, indica cuáles. |
| Postcondición | La evaluación queda registrada y no modifica el stock. |
| Verificación | CA-02, CA-03, RNF-03 |

Nota. Elaboración propia.

La Tabla 19 define el comportamiento esperado de CU-04 y sus excepciones.

Tabla 20

Especificación de CU-06 Aprobar fecha

| Elemento | Descripción |
|---|---|
| Actor | Dueño |
| Objetivo | Confirmar la propuesta y reservar lo necesario |
| Precondición | Pedido evaluado |
| Flujo básico | 1. El dueño revisa la recomendación. 2. Aprueba o ajusta la fecha. 3. El sistema vuelve a comprobar el saldo. 4. Reserva los materiales en una transacción. 5. Deja la propuesta lista para comunicar. |
| Flujo alternativo | Si el saldo cambió, rechaza la reserva y solicita una nueva evaluación. Si excede el cupo, exige autorización. |
| Postcondición | Stock disponible actualizado y aprobación registrada. |
| Verificación | CA-05, CA-10 |

Nota. Elaboración propia.

La Tabla 20 define el comportamiento esperado de CU-06 y sus excepciones.

Tabla 21

Especificación de CU-08 Simular pedido urgente

| Elemento | Descripción |
|---|---|
| Actor | Dueño |
| Objetivo | Conocer el efecto de adelantar un pedido |
| Precondición | Existen pedidos programados |
| Flujo básico | 1. El dueño indica pedido y prioridad. 2. El sistema recalcula la cola en memoria. 3. Compara fechas nuevas y vigentes. 4. Muestra pedidos afectados y días de atraso. |
| Flujo alternativo | Si decide aplicar el cambio, debe registrar el motivo y aprobarlo. |
| Postcondición | Sin aplicación, ningún dato cambia. |
| Verificación | CA-04 |

Nota. Elaboración propia.

La Tabla 21 define el comportamiento esperado de CU-08 y sus excepciones.

Tabla 22

Especificación de CU-12 Aprobar compra sugerida

| Elemento | Descripción |
|---|---|
| Actor | Dueño |
| Objetivo | Decidir una compra con respaldo |
| Precondición | Material bajo el punto de reorden |
| Flujo básico | 1. El sistema muestra cantidad, proveedor, costo, plazo y entregas. 2. El dueño revisa y aprueba. 3. La administración recibe la compra para emitir la orden. |
| Flujo alternativo | Si no cabe en bodega o supera el crédito, propone dividir entregas. El dueño puede descartar la sugerencia. |
| Postcondición | Compra aprobada o descartada con registro. |
| Verificación | CA-03, CA-11 |

Nota. Elaboración propia.

La Tabla 22 define el comportamiento esperado de CU-12 y sus excepciones.

Tabla 23

Especificación de CU-18 Trabajar sin conexión

| Elemento | Descripción |
|---|---|
| Actor | Operario |
| Objetivo | Registrar avance durante un corte de señal |
| Precondición | Sesión iniciada y datos del lote disponibles en la tablet |
| Flujo básico | 1. El operario escanea el QR. 2. Registra inicio o término. 3. La PWA guarda el registro con clave única. 4. Muestra que está pendiente. 5. Al volver la red, lo envía. 6. El servidor valida y confirma. |
| Flujo alternativo | Si la clave ya existe, el servidor no repite la operación. Si el lote cambió, marca un conflicto para revisión. |
| Postcondición | Registro aplicado una sola vez. |
| Verificación | CA-06, CA-07, RNF-05 |

Nota. Elaboración propia.

La Tabla 23 define el comportamiento esperado de CU-18 y sus excepciones.

Tabla 24

Especificación de CU-22 Emitir documento tributario

| Elemento | Descripción |
|---|---|
| Actor | Administración y OpenFactura |
| Objetivo | Generar un documento desde un pedido |
| Precondición | Entrega o venta registrada; datos tributarios completos |
| Flujo básico | 1. La administración selecciona el pedido. 2. El sistema arma el documento. 3. Lo envía al proveedor con clave única. 4. Guarda folio y estado. |
| Flujo alternativo | Si el proveedor rechaza, muestra el motivo. Si no responde, reintenta sin duplicar. |
| Postcondición | Documento vinculado al pedido y a su estado. |
| Verificación | CA-13 |

Nota. Elaboración propia.

La Tabla 24 define el comportamiento esperado de CU-22 y sus excepciones.


### 4.2.3 Diagrama de componentes

El diagrama de componentes presenta las partes lógicas y físicas de la solución, junto con sus dependencias.

Figura 10

Diagrama de componentes

Nota. Elaboración propia con notación UML. Las flechas punteadas representan dependencias.

Tabla 25

Responsabilidad de los componentes

| Componente | Tipo | Responsabilidad | Depende de |
|---|---|---|---|
| Plantillas Django | Lógico | Formularios, administración, portal y tienda | Vistas Django |
| Aplicación React | Lógico | Evaluador, simulador y Gantt | API REST |
| PWA del taller | Lógico | Registro por QR y cola local | API REST e IndexedDB |
| API y vistas | Lógico | Autenticación, permisos y validación | Módulos de negocio |
| Módulos de negocio | Lógico | Reglas de pedidos, materiales, producción, calidad y ventas | Motores y datos |
| Motores de decisión | Lógico | Fecha, simulación, reorden, proyección y corte | PostgreSQL |
| Sincronización | Lógico | Claves únicas, reintentos y conflictos | PostgreSQL y Redis |
| Adaptadores | Lógico | Aislar proveedores externos | Celery y servicios externos |
| PostgreSQL | Físico | Almacenar datos oficiales | Servicio gestionado |
| Redis y Celery | Físico | Ejecutar tareas en segundo plano | Servidor de aplicación |

Nota. Elaboración propia.

La Figura 10 y la Tabla 25 muestran una separación por responsabilidades. Las interfaces no contienen reglas de negocio; solo consumen resultados del servidor. Los motores de decisión están aislados de las pantallas, lo que permite probarlos sin interfaz y reemplazarlos si la empresa crece. Los adaptadores evitan que un cambio de proveedor afecte a los módulos principales: por ejemplo, reemplazar OpenFactura solo requeriría cambiar su adaptador.


### 4.2.4 Ampliación del alcance: sitio público, cuentas de clientes y paneles

Durante la construcción, el sistema se publicó en el dominio talabarteriachillan.cl con el nombre comercial Talabartería Chillán. El dueño pidió tres cambios: que la página de inicio presente la empresa y su catálogo sin exigir una cuenta, que los clientes puedan registrarse por su cuenta, al por menor o como mayoristas, y que cada trabajador llegue directamente a la pantalla de su trabajo. Estas necesidades amplían el alcance con tres requisitos funcionales: RF-18, publicar el sitio con un catálogo y datos de contacto administrables; RF-19, gestionar cuentas de clientes con aprobación de los mayoristas, ingreso con Google y un acceso separado del de los trabajadores; y RF-20, mostrar a cada rol un panel con sus tareas pendientes. La Tabla 26 detalla las veinte historias que se agregan al backlog.

Tabla 26

Historias de la ampliación del alcance

| ID | Historia | Criterio de aceptación | Prioridad | Puntos |
|---|---|---|---|---|
| HU-60 | Como dueño, quiero configurar los datos de contacto, el horario y los textos del sitio, para mantenerlos sin programar | Edita WhatsApp, teléfono, correo, redes, dirección, horario, portada, presentación y pie; cada cambio queda en la bitácora | Must | 3 |
| HU-61 | Como dueño, quiero administrar las categorías y los productos del catálogo web, para decidir qué se muestra | Crea, ordena, publica u oculta categorías y productos con descripción y fotos | Must | 5 |
| HU-62 | Como dueño, quiero definir si un producto se vende en línea o se cotiza, para no prometer lo que el taller no programa | Solo se vende en línea un producto con variantes, precio vigente, lista de materiales y tiempos estándar; los demás muestran un rango o "cotización personalizada" | Must | 3 |
| HU-63 | Como dueño, quiero subir fotos de productos y el video de portada, para presentar la empresa | Acepta solo imágenes válidas bajo un tamaño máximo, quita los metadatos y genera miniaturas | Must | 3 |
| HU-64 | Como dueño, quiero mantener los colores de cuero como una lista editable, para ofrecer colores nuevos sin cambiar el sistema | Un color nuevo queda disponible para crear variantes y los existentes no se borran | Should | 2 |
| HU-65 | Como visitante, quiero ver la presentación de la empresa y el catálogo sin iniciar sesión, para conocer los productos | Portada, catálogo con filtros, presentación y contacto se ven sin cuenta, en computador y en teléfono | Must | 5 |
| HU-66 | Como visitante, quiero contactar a la empresa por WhatsApp, teléfono o correo desde el sitio, para consultar o cotizar | Los enlaces se generan desde la configuración y abren la aplicación correspondiente | Must | 1 |
| HU-67 | Como visitante, quiero leer la política de privacidad y los términos de venta, para conocer mis derechos | Páginas públicas editables que incluyen el tratamiento de datos personales y el derecho a retracto | Must | 2 |
| HU-68 | Como dueño, quiero que el sitio se muestre bien en buscadores y al compartir un enlace, para atraer clientes | Cada página pública tiene título y descripción; existen Open Graph, robots.txt y sitemap.xml | Could | 2 |
| HU-69 | Como visitante, quiero crear una cuenta de cliente con correo y clave o con Google, para comprar en la tienda | Verifica el correo, o lo toma verificado de Google; el registro nunca otorga un rol interno | Must | 5 |
| HU-70 | Como empresa, quiero solicitar una cuenta mayorista con los datos de mi empresa, para comprar al por mayor | Valida el RUT y los datos tributarios; la cuenta queda pendiente y no ve precios mayoristas ni puede pedir | Must | 5 |
| HU-71 | Como dueño, quiero aprobar o rechazar las solicitudes de cuentas mayoristas, para controlar quién compra con precio especial y crédito | Al aprobar asigna categoría, plazo, cupo y precios; al rechazar exige motivo; avisa al solicitante y registra la decisión en la bitácora | Must | 3 |
| HU-72 | Como cliente, quiero un acceso separado del de los trabajadores, para usar solo lo que me corresponde | Un cliente no entra por el acceso de trabajadores ni un trabajador por el de clientes; ambos rechazos usan el mismo mensaje genérico | Must | 3 |
| HU-73 | Como visitante, quiero armar el carro sin cuenta e iniciar sesión solo al pagar, para no perder lo que elegí | El carro se conserva al ingresar o crear la cuenta; sin sesión no se puede pagar | Must | 3 |
| HU-74 | Como consumidor, quiero ver mis encargos y guardar mis datos de entrega, para volver a comprar más rápido | Ve solo sus encargos y su estado, y los datos de entrega quedan guardados para la próxima compra | Should | 3 |
| HU-75 | Como operario, quiero entrar directo a la pantalla del taller, para registrar avances sin buscar menús | Al ingresar ve sus lotes y el lector de QR, sin precios ni clientes | Must | 2 |
| HU-76 | Como administradora, quiero un panel del día con mis tareas pendientes, para no olvidar despachos, cobros ni documentos | Muestra pedidos por revisar, despachos y documentos del día, cobranza vencida, recepciones esperadas, alertas de material y pagos por conciliar | Must | 5 |
| HU-77 | Como dueño, quiero un panel con lo que espera mi decisión y los indicadores clave, para decidir a tiempo | Muestra propuestas, cuentas mayoristas, ajustes y compras por aprobar, conflictos del taller, OTIF, carga del taller y ventas del mes | Must | 5 |
| HU-78 | Como trabajador, quiero un menú agrupado por área, para encontrar las pantallas que uso | Cada rol ve solo las áreas que le corresponden | Should | 2 |
| HU-79 | Como dueño, quiero cargar un catálogo de prueba, para revisar el sitio antes de publicar los productos reales | Los datos quedan marcados como prueba y se pueden retirar sin afectar los productos reales | Should | 1 |
| HU-80 | Protección de datos y servicios Google | Política, evidencia, derechos, cierre y operación; CA-80.1 a CA-80.8 | Must | Por estimar |

Nota. Elaboración propia. Las historias Must forman el incremento I6; las Should y la Could se construyen si hay holgura. Puntos de la ampliación: Must 53, Should 8 y Could 2.

La Tabla 26 mantiene las reglas del diseño aprobado. Solo se vende en línea un producto que el taller puede programar, es decir, que tiene variantes, precio vigente, lista de materiales y tiempos estándar; el resto se publica para cotizar, de modo que el sitio no promete fechas que el motor no puede calcular. Las cuentas mayoristas quedan pendientes hasta que el dueño las aprueba, porque dan acceso a precios especiales y a crédito, y cada decisión queda en la bitácora. El ingreso con Google se limita a los clientes: los trabajadores conservan un acceso propio y el dueño y administración completan el segundo paso de verificación, y ninguno de los dos accesos admite a usuarios del otro, lo que impide que una cuenta personal comprometida llegue a costos o pagos. Para comprar se exige una cuenta, pero el carro se conserva al iniciar sesión. Con las veinte historias de I6, el backlog estimado suma 79 historias y 311 puntos (Must 227, Should 69 y Could 15). Con la razón de 1,7 horas por punto usada en la planificación, los 53 puntos Must del incremento I6 equivalen a unas 90 horas, que se agregan al plan de construcción. Las dependencias externas iniciales fueron las credenciales OAuth y el correo. Al 11 de noviembre de 2026, OAuth está configurado en modo de prueba y Gmail aceptó la autenticación SMTP; no se acreditó la entrega de mensajes mediante esa comprobación. La sección 4.2.5 incorpora la historia adicional HU-80 y el estado actualizado de sus controles.


### 4.2.5 Protección de datos y servicios Google

El 11 de noviembre de 2026 se incorporó HU-80, solicitada por el dueño después de revisar las brechas del ingreso con Google y el tratamiento de datos personales. Esta historia amplía HU-59, HU-67 y HU-69 y se relaciona con N-06 y RF-08, RF-18 y RF-19. Su prioridad es Must, con estimación e incremento pendientes de planificación. El backlog pasa a 80 historias; los 311 puntos anteriores corresponden a las 79 historias estimadas y no incluyen HU-80. Su incorporación no modifica todavía el presupuesto ni acredita que los controles pendientes estén implementados.

**HU-80.** Como cliente, quiero conocer y controlar el tratamiento de mis datos, incluidos los obtenidos al ingresar con Google, para ejercer mis derechos y usar el sitio con información clara.

La aceptación de esta historia exige: (CA-80.1) política pública versionada con responsable, datos, finalidades, fundamentos, destinatarios, transferencias, conservación y derechos; (CA-80.2) evidencia de la versión aceptada, fecha y método, sin atribuir aceptaciones históricas inexistentes y separando los consentimientos opcionales; (CA-80.3) recepción, verificación de identidad, seguimiento y respuesta de solicitudes de derechos según corresponda; (CA-80.4) entrega y exportación protegidas, sin datos de terceros; (CA-80.5) cierre de cuenta, revocación de sesiones y eliminación o anonimización con excepciones legales justificadas; (CA-80.6) desvinculación de Google sin perder un acceso verificado, permisos mínimos y política incorporada a OAuth antes de su apertura pública; (CA-80.7) inventario de proveedores, conservación, respaldos, transferencias e incidentes; y (CA-80.8) pruebas y matriz de trazabilidad entre obligación, control, implementación y evidencia. El detalle verificable se conserva en `docs/requisitos/historias.md`.

La revisión inicial del código identificó una base parcial: aceptación de privacidad con fecha, página legal editable, permisos de identidad de Google, configuración que impide guardar tokens y controles separados de roles. Sin embargo, el texto inicial de privacidad continuaba como borrador y las solicitudes de datos de ventas cubrían solamente acceso y rectificación. En ese momento quedaban pendientes la evidencia de versión aceptada, la cobertura completa de solicitudes, el cierre, la desvinculación y los procedimientos operativos. Por ello, estos hallazgos no permiten declarar cumplimiento integral de la Ley 19.628, del régimen previsto por la Ley 21.719 ni de las políticas de Google.

La implementación se organizará en diez pasos: inventario y revisión normativa; política versionada; evidencia de aceptación; gestión de derechos; cierre y desvinculación; conservación y limpieza; revisión de Google y proveedores; incidentes y seguridad operativa; pruebas y actualización documental; y revisión empresarial y jurídica antes de publicar. El plan, sus entregables y las decisiones pendientes constan en la entrada «HU-80 — Plan de implementación de protección de datos y Google» de `docs/BITACORA_DESARROLLO.md`. Se comprobará la vigencia normativa en fuentes oficiales antes de la puesta en marcha, sin tratar propuestas de postergación como leyes publicadas. La revisión de Google tomará como referencia su política de datos de APIs y sus políticas OAuth (Google, s. f.).

La entrega técnica local puede avanzar con datos sintéticos y correo simulado. El dueño deberá confirmar los datos del responsable, encargados de atención, finalidades, conservación y proveedores, y aprobar el texto y los procedimientos con revisión jurídica. La publicación requiere resolver esos pendientes y comprobar la configuración externa. La historia permanece pendiente: las pruebas técnicas no sustituyen esas decisiones ni constituyen certificación legal.

En la construcción local posterior se incorporó la aplicación `apps.privacidad`: políticas publicadas inmutables, aceptación vinculada a una versión, centro de derechos, solicitudes externas registradas por el dueño, atención con verificación y vencimiento, exportación de cuenta temporal y de un uso, cierre y desvinculación de Google con autenticación reciente. Se agregaron registros operativos de proveedores, tratamientos e incidentes, minimización del perfil Google y limpieza simulable de enlaces vencidos. La matriz de criterios, pruebas, operación y límites se mantiene en `docs/PRIVACIDAD_HU80.md`. La política incluida en la base demo es un ejemplo identificado; no se publica como texto legal definitivo. La conservación general, los contratos, transferencias y la validación jurídica siguen pendientes de decisiones y evidencia de la empresa. Este avance técnico no cierra por sí solo HU-80.

### 4.2.6 Centro de notificaciones por perfil

El 12 de noviembre de 2026 se incorpora HU-81 como ampliación funcional solicitada por el usuario. El centro centralizará eventos del sistema según cuenta, rol, responsabilidad y permiso sobre el objeto. RF-21 establece: Centralizar notificaciones y alertas por cuenta, rol y permiso sobre el objeto, con prioridades, historial y seguimiento de atención.

HU-81. Como usuario autenticado, quiero un centro de notificaciones con eventos y alertas según mi perfil y mis permisos, para conocer lo que ocurre y atender a tiempo las acciones que me corresponden.

Necesidades: N-05, N-06, N-09 y N-12. Requisito principal: RF-21; relacionados: RF-08, RF-09 y RF-20. Prioridad: Must. Incremento: I7, antes del nuevo motor. Puntos y calendario: pendientes de estimación. Actualización al 12 de noviembre de 2026: HU-81 tiene implementación y verificación local, registradas en la bitácora y en docs/CENTRO_NOTIFICACIONES_HU81.md; no se desplegó al servidor remoto. La aceptación en tablet física, los parámetros de atención y la calendarización permanecen pendientes. La ampliación HU-82 del apartado siguiente eleva el alcance a 82 historias; se conservan 311 puntos en las 79 estimadas, con HU-80/HU-81/HU-82 sin estimación.

Alcance: campana, bandeja personal, historial, filtros, prioridades y seguimiento de alertas. Los eventos incluyen solicitudes/compras de clientes, pagos, compras y recepción de materiales, producción, mermas, bloqueos, despachos y conflictos. El dueño y administración reciben decisiones/riesgos pertinentes; los operarios, eventos de sus tareas; los clientes, solo cambios comunicables de sus operaciones. El historial operativo del dueño no implica interrumpirlo por cada movimiento.

Diseño previsto: eventos de dominio y bandeja transaccional, distribución idempotente, alerta agrupada por problema y recepción individual por usuario. Se conservan por separado el hecho, el estado de atención y la lectura personal. La búsqueda de notificaciones vuelve a comprobar permisos; no se duplica sin filtro el contenido de la bitácora.

Los siguientes criterios son requisitos por implementar y verificar; no se presentan como pruebas aprobadas:

CA-81.1 — Acceso y aislamiento. Cada cuenta autenticada consulta solo avisos permitidos por su rol, responsabilidad y vínculo con el objeto. Se comprueban la bandeja, el detalle y el acceso directo; un cliente no ve pedidos ajenos ni eventos internos y un operario no ve costos, márgenes ni datos comerciales. Los permisos se revalidan si cambia el rol o el acceso.

CA-81.2 — Bandeja e historial. La navegación muestra una campana con el número de avisos personales no leídos. El centro permite filtrar por lectura, atención pendiente, área, prioridad y fecha; cada aviso muestra título, descripción, fecha, estado y enlace al recurso autorizado. El dueño puede consultar el historial operativo permitido sin recibir una interrupción por cada movimiento normal.

CA-81.3 — Eventos y destinatarios. La matriz de distribución cubre solicitudes y compras de clientes, pagos validados, compras de materiales, recepciones, avances de producción, mermas, bloqueos, despachos y conflictos de sincronización. Dueño y administración reciben decisiones y riesgos según responsabilidad; operarios, tareas y bloqueos propios; clientes, solo estados comunicables de sus operaciones. No se presenta una solicitud como pago confirmado.

CA-81.4 — Prioridad accesible. Los niveles crítica, advertencia, informativa y confirmación usan rojo, ámbar, azul/neutro y verde, acompañados de texto e icono. La gravedad depende del impacto y del plazo de acción; una merma o pedido nuevo no es crítico automáticamente. Los criterios y umbrales configurables quedan documentados antes de activarse.

CA-81.5 — Lectura personal. Leer o archivar un aviso afecta únicamente al destinatario y no resuelve la alerta compartida. Dos destinatarios conservan estados de lectura independientes; una alerta crítica abierta sigue visible en el bloque de pendientes aunque ya haya sido leída.

CA-81.6 — Atención y resolución. Una alerta permite identificar responsable y estados abierto, en atención y resuelto, con fecha y decisión pertinente. La resolución exige evidencia del cambio operativo o una decisión autorizada. Aprobar una compra no resuelve por sí solo un faltante: debe verificarse la recepción y el saldo o una solución alternativa válida. La reaparición conserva el antecedente y registra reapertura o nuevo episodio.

CA-81.7 — Agrupación y deduplicación. Las actualizaciones del mismo problema se agrupan por objeto y episodio; reintentos del mismo evento no crean avisos duplicados. Un cambio relevante de gravedad o la resolución se incorpora al historial. Los eventos normales se agrupan sin ocultar nuevas situaciones críticas.

CA-81.8 — Integridad y recuperación. Solo generan avisos los cambios de negocio confirmados. Una bandeja transaccional conserva el evento junto con la operación; ante rollback no se publica y ante caída del procesamiento se reintenta sin duplicarlo. Se distingue la fecha del evento de la fecha de generación del aviso y no se garantiza que un usuario ya lo haya visto.

CA-81.9 — Acciones seguras. Los enlaces llevan al servicio de negocio correspondiente, que revalida permisos y estado actual, aplica idempotencia y registra las acciones críticas en la bitácora. Abrir o leer un aviso no aprueba compras, cambia stock ni modifica fechas comprometidas. Una acción sobre un objeto ya actualizado se rechaza o exige reevaluación.

CA-81.10 — Interrupciones y conectividad. Los avisos comunes llegan a la bandeja y los críticos permanecen destacados; un diálogo bloqueante se reserva para una operación inviable y el rechazo existe también en el servidor. La interfaz diferencia problemas urgentes de avisos no leídos. Sin conexión muestra pendientes locales y la última actualización, sin afirmar que posee información reciente del servidor.

CA-81.11 — Privacidad y canales. Se guardan únicamente datos necesarios, sin secretos ni copias indiscriminadas de la bitácora. El contenido respeta el perfil y la cuenta. La primera entrega usa avisos internos; correo, WhatsApp, SMS y push externos quedan fuera de alcance. Conservación, responsables, escalamiento y actualización de la bandeja se documentan como parámetros operativos antes de la puesta en marcha.

CA-81.12 — Evidencia y cierre. Las pruebas verifican cuentas propias/ajenas, cambios de rol, lectura independiente, resolución y reapertura, concurrencia, duplicados, rollback, recuperación y navegación accesible en computador/tablet/móvil. Se documentan eventos y destinatarios de cada prueba. La historia no se cierra por disponer de una campana sin estos controles ni depende de que esté implementado el nuevo motor.

Secuencia de construcción: contratos de eventos y permisos; bandeja transaccional y distribución; campana/centro e historial; integración de eventos existentes; pruebas de aislamiento, concurrencia y recuperación; revisión visual y validación por rol. El motor nuevo podrá generar eventos adicionales posteriormente, sin ser dependencia para cerrar esta historia.

Dependencias y límites: confirmar umbrales, responsables, retención y política de escalamiento; estimar el esfuerzo y ajustar la carta Gantt antes de comprometer fechas. Se mantiene el correo como canal separado de autenticación. No se modifican políticas jurídicas, contratos ni configuración externa por registrar HU-81.

### 4.2.7 Evaluación de materiales y propuesta de abastecimiento

El 12 de noviembre de 2026 se incorpora HU-82 por solicitud del usuario. La ampliación prepara datos y decisiones de abastecimiento antes del nuevo motor predictivo, reutilizando listas versionadas, reservas, consumos, conciliación y órdenes de compra existentes. RF-22 establece: Evaluar materiales por pedido y lote y consolidar propuestas de abastecimiento explicables, con revisión de vigencia y aprobación del dueño.

HU-82. Como dueño o administrador, quiero evaluar la disponibilidad de materiales de los pedidos y sus lotes, comparando necesidades, reservas, consumo registrado y compras pendientes, para identificar faltantes y preparar una compra fundamentada que apruebe el dueño.

HU-82 se incorpora el 12-11-2026 como ampliación Must, RF-22 e I8, antes del nuevo motor. Cuenta con implementación local verificada; la evidencia y sus límites se registran en la bitácora. El backlog queda en 82 historias; se conservan 311 puntos en las 79 estimadas. HU-80, HU-81 y HU-82 no tienen puntos asignados. La aceptación empresarial, la prueba en tablet física y la calendarización permanecen pendientes.

El cálculo distingue stock físico, reservado y cortado sin existencia pendiente de conciliación. Conserva los requisitos congelados de pedidos reservados; para solicitudes sin reserva utiliza listas activas y holgura. Consolida la necesidad y descuenta compras pendientes sin presentarlas como material recibido. El detalle por lote es teórico y la reserva continúa siendo compartida por pedido.

Ejemplo ilustrativo, no dato medido de la empresa: diez correas requieren cuatro unidades de material; con tres físicas y dos reservadas queda una libre y faltan tres. Si existe una compra pendiente por dos unidades, el neto por comprar es una, sujeto al múltiplo del proveedor. La compra pendiente no habilita producción inmediata.

Las propuestas se conservan como fotografías con fecha, autor y huella. El dueño elige una alternativa e indica un motivo; antes de aprobar se recalcula la información y se aplican los controles existentes de cupo, deuda, tope y capacidad. Un cambio exige nueva evaluación. La aprobación no emite ni recibe automáticamente la compra y no modifica el stock.

Diseño técnico: cálculo determinista con Decimal en motores/disponibilidad.py, servicio de compras, EvaluacionAbastecimiento y AplicacionAbastecimiento. Vistas privadas con POST/CSRF, idempotencia, bloqueo y bitácora. La aprobación reutiliza aprobar_orden y su evento de HU-81; no se crea otro libro de inventario ni se incorporan dependencias.

CA-82.1 Acceso. dueño y administración consultan y guardan evaluaciones; solo dueño convierte una alternativa en orden aprobada. Clientes y operarios no acceden a existencias globales, proveedores ni costos. Permisos comprobados en vistas y servicios.

CA-82.2 Demanda. se consolidan pedidos pendientes de revisión, evaluados, aprobados, confirmados, en producción y parcialmente despachados. Pagos pendientes, cancelados, rechazados y terminados no generan nueva demanda. Las solicitudes aún no aprobadas se identifican como tales. La demanda comprometida se atiende antes que las solicitudes; dentro de cada grupo se usa número de pedido. Es una asignación orientativa, no una reserva ni una prioridad de fabricación nueva.

CA-82.3 Recetas. pedidos sin reservas usan listas activas, holgura y redondeo de reservas existentes. Los que ya tienen reservas utilizan sus cantidades congeladas y consumo, sin recalcular por cambios de receta. Una lista faltante se muestra y bloquea convertir la evaluación incompleta en compra.

CA-82.4 Saldos. se presentan físico, reservado, cortado sin existencia pendiente de conciliación, disponible real y necesidad sin reserva. Nunca se vuelve a ofrecer stock reservado a otro pedido. El hueco físico se resta una sola vez; se conserva aunque el pedido original haya terminado.

CA-82.5 Cobertura. cada pedido muestra reserva pendiente, necesidad adicional, cobertura orientativa y faltante actual por material. Los lotes enlazan a su trazabilidad; su consumo teórico se prorratea desde la distribución congelada por línea cuando existe. La reserva es compartida por pedido: no se afirma una asignación física exclusiva por lote.

CA-82.6 Ejecución. se distinguen consumo liquidado de reserva, merma que descontó la reserva y material cortado sin cubrir. No se presenta holgura planificada como merma real ni el consumo de reserva como todo el consumo real. Se enlazan avances y defectos del lote para el detalle operativo.

CA-82.7 Compras. se descuentan del saldo por comprar las cantidades pendientes de órdenes aprobadas, emitidas y parciales. Se separan aprobadas sin emitir de las emitidas/parciales; se muestran fecha y atraso. Ninguna compra pendiente cuenta como existencia disponible hoy. Una orden atrasada se mantiene como compromiso y exige revisión antes de comprar de nuevo.

CA-82.8 Alternativas. faltante neto = máximo entre cero y necesidad sin reserva menos disponible real menos compras pendientes. La cantidad propuesta se redondea al múltiplo de lote mínimo del proveedor existente. Se muestran oferta, costo neto estimado, plazo normal/peak y llegada orientativa. Sin proveedor no se inventa una oferta. La llegada no promete fecha de fabricación ni sustituye al evaluador de capacidad.

CA-82.9 Revisión. evaluación y alternativas se guardan como fotografía con fecha, autor y huella; no cambian stock ni crean compras al consultar. Guardar exige POST/CSRF y clave idempotente. El historial es interno y no permite editar la fotografía.

CA-82.10 Aprobación. el dueño elige una alternativa guardada e indica motivo. El servidor vuelve a calcular bajo bloqueo y rechaza cambios de saldos, recetas, pedidos, compras, ofertas o parámetros. Reutiliza aprobar_orden: cupo, deuda confirmada, capacidad, tope y múltiplos. La compra queda aprobada, sin emitirse ni recibirse automáticamente.

CA-82.11 Integridad. claves idempotentes, transacción atómica, unicidad evaluación/material y bloqueo por proveedor/material evitan duplicar compras por reintento o evaluaciones concurrentes. La bitácora relaciona evaluación, autor, motivo y orden; HU-81 notifica la aprobación existente sin duplicar eventos.

CA-82.12 Verificación. pruebas de referencia y propiedades de cálculo, permisos negativos, recetas ausentes/cambiadas, reservas consumidas, faltantes y conciliación, pedidos excluidos, recepción parcial, compras atrasadas, propuestas desactualizadas, rollback, idempotencia y concurrencia PostgreSQL; navegador a 390/800/1280 px. Se registra lo ejecutado y se deja pendiente la aceptación en tablet física.

La evidencia local se registra en backend/evidencia/hu82/resumen.json y en la bitácora. La ejecución de pruebas y sus límites no equivalen a un ahorro medido, aceptación docente o validación del taller. Se excluyen aprendizaje automático, estacionalidad, compras automáticas, nuevos canales externos y despliegue remoto.

### 4.2.8 Calidad y consolidación de históricos

HU-83. Como dueño, quiero disponer de históricos consolidados y verificables de ventas, producción, consumos y abastecimiento, para que el nuevo motor use información trazable y distinga registros ausentes, períodos parciales y datos sintéticos.

RF-23: Consolidar históricos con fuentes, revisión por período, disponibilidad declarada y separación de datos sintéticos y ausentes. Prioridad Must; incremento I9. Necesidades N-05, N-06, N-09 y N-12; relacionados RF-08/RF-09/RF-20 y HU-82. La ampliación HU-83/HU-84 del 12-11-2026 incorpora RF-23/RF-24 e I9 antes del nuevo motor. El alcance vigente es de 84 historias: 79 estimadas por 311 puntos y HU-80 a HU-84 sin estimación. La implementación y evidencia locales se registran en la bitácora; aceptación en tablet física, validación empresarial y calendario permanecen pendientes. No se despliega al servidor remoto ni se entrena un modelo.

Se distingue venta entregada, solicitud y estado actual de pedido. Las entregas se agrupan por resolución efectiva del despacho; las devoluciones aceptadas se separan por resolución. La falta de datos no se convierte en cero y el mes en curso es parcial. DemandaHistorica conserva su función como referencia del caso y no se suma a las transacciones.

El dueño registra revisiones mensuales por área con fuente, motivo, fecha, autor, clave y huella de contenido. Un cambio posterior vuelve desactualizada la revisión. Los intervalos declarados de falta de materiales no modifican stock; su ausencia no demuestra disponibilidad continua. La preparación exige revisión vigente de cuatro áreas, disponibilidad revisada y ausencia de bloqueos, sin acreditar automáticamente la aptitud de un modelo.

El histórico de presentación conserva su carácter sintético. En demo se identifica toda la visualización como demostración y se bloquea la exportación para entrenamiento real. Fuera de demo se identifican y excluyen pedidos marcados como históricos sintéticos. La exportación mensual conserva calidad, corte, filtros y unidades, sin datos personales de clientes ni secretos.

Diseño técnico: servicios de indicadores, RevisionHistorico y VentanaSinStock, vistas privadas con CSRF/POST para registros, revisiones idempotentes e historial auditado. La interfaz usa plantillas Django y una entrada Vite con Chart.js; los datos privados no se guardan en la PWA. El CSV de entrenamiento exige meses reales preparados. No se incorporan dependencias nuevas.

CA-83.1 Fuentes. ventas entregadas se obtienen de líneas de despachos entregados con fecha efectiva; devoluciones aceptadas se separan por fecha de resolución. Los estados actuales de solicitudes se presentan como cohortes por registro, sin inventar fechas históricas de confirmación o cancelación. DemandaHistorica es una referencia mensual separada y no se suma a las transacciones.

CA-83.2 Ausencias. un mes sin hechos es desconocido hasta revisión explícita; un período cerrado revisado completo puede tener cero. El mes actual es parcial. No se infiere disponibilidad histórica por stock actual ni demanda baja por ventas bajas.

CA-83.3 Revisión. el dueño registra área, período, fuente/evidencia, motivo, estado completo/parcial, clave idempotente y huella del contenido. Las revisiones son inmutables y auditadas. Cambios posteriores invalidan la vigencia. No se revisan meses futuros ni se cierra el actual como completo.

CA-83.4 Disponibilidad. el dueño puede registrar intervalos históricos de falta de material con evidencia; no alteran inventario. Ausencia de intervalos no demuestra disponibilidad continua. La revisión de ventas registra si se comprobó esta condición; su estado viaja en el conjunto de datos.

CA-83.5 Preparación. se muestra estado por mes/área y problemas concretos: fechas efectivas ausentes, faltantes sin conciliar, falta de trazabilidad de consumo y revisiones desactualizadas. Un mes se considera preparado solo con las cuatro áreas completas/vigentes, disponibilidad revisada y sin bloqueos; esto no valida automáticamente un modelo.

CA-83.6 Demostración. el entorno demo se identifica como sintético y nunca se exporta como entrenamiento real. Los pedidos marcados importar_historico_demo fuera de ese entorno también se excluyen. Las series del caso no se convierten en ventas reales ni se completan con ceros inferidos.

CA-83.7 Acceso y salida. solo dueño accede a revisiones y exportación; sesión, CSRF, POST y permisos se verifican en servidor. CSV refleja filtros, origen, unidades, período y calidad, sin clientes, secretos ni datos de pago. No hay escrituras en GET ni cacheo de datos privados en la PWA.

CA-83.8 Evidencia. pruebas de meses ausentes/cero/parcial, devoluciones, entregas parciales, filtros, fechas, datos sintéticos, revisión vigente/desactualizada, rollback, claves repetidas, permisos, consultas acotadas y concurrencia PostgreSQL. No se afirma aceptación en tablet física ni entrenamiento realizado.

Especificación y aceptación: docs/requisitos/HU83_HISTORICOS.md, CA-83.1 a CA-83.8. Resultados y límites en docs/BITACORA_DESARROLLO.md y backend/evidencia/hu84/. La verificación técnica local no equivale a aceptación empresarial, impacto medido o aprobación docente.

### 4.2.9 Tablero visual de análisis y planificación

HU-84. Como dueño, quiero explorar ventas, materiales, producción y abastecimiento mediante gráficos y filtros, para identificar patrones y problemas, revisar su evidencia y decidir las acciones que corresponden.

RF-24: Visualizar ventas, estacionalidad, inventario, producción, consumo y proveedores mediante gráficos filtrables y evidencia accesible. Prioridad Must; incremento I9. Necesidades N-05, N-06, N-09 y N-12; relacionados RF-08/RF-09/RF-20 y HU-82. La ampliación HU-83/HU-84 del 12-11-2026 incorpora RF-23/RF-24 e I9 antes del nuevo motor. El alcance vigente es de 84 historias: 79 estimadas por 311 puntos y HU-80 a HU-84 sin estimación. La implementación y evidencia locales se registran en la bitácora; aceptación en tablet física, validación empresarial y calendario permanecen pendientes. No se despliega al servidor remoto ni se entrena un modelo.

El tablero del dueño reúne tarjetas de ventas del período y estado operativo actual, serie mensual, comparación de meses entre años y mapa de intensidad. Incluye saldos de materiales por unidad, producción por cohorte de creación, consumo/merma por material y plazo esperado/real por proveedor y material. Las tablas accesibles permiten inspeccionar los valores exactos sin depender de JavaScript.

Los filtros de mes, producto y color afectan ventas y producción. Inventario actual, consumo por cohorte y proveedores declaran sus alcances globales cuando no existe una atribución por variante fiable. Unidades incompatibles se separan; los plazos se ponderan dentro del mismo proveedor/material. Un lote terminado al corte no demuestra una fecha histórica de término. La holgura planificada no se informa como merma real.

Los gráficos utilizan Chart.js ya presente en el proyecto, con datos calculados en el servidor. El tablero enlaza a HU-82, recepción, producción y calidad de históricos. El nuevo motor todavía no proporciona pronóstico ni intervalos de incertidumbre; estos no se inventan y se conserva la proyección existente como herramienta separada. La estacionalidad observada no acredita efectos causales de campañas.

Diseño técnico: servicios de indicadores, RevisionHistorico y VentanaSinStock, vistas privadas con CSRF/POST para registros, revisiones idempotentes e historial auditado. La interfaz usa plantillas Django y una entrada Vite con Chart.js; los datos privados no se guardan en la PWA. El CSV de entrenamiento exige meses reales preparados. No se incorporan dependencias nuevas.

CA-84.1 Inicio. tablero privado del dueño con ventas entregadas del período, pedidos activos, materiales con faltante y compras pendientes al corte actual. Cada tarjeta declara si responde al período o al estado actual.

CA-84.2 Ventas. gráfico mensual de unidades entregadas y devueltas, comparación entre años por mes y mapa de intensidad año/mes. Mostrar observado, sin datos, parcial y revisado; no unir meses ausentes. Valor neto entregado y devoluciones se calculan sin IVA, a precios de las líneas, sin confundirlos con cobros o facturación.

CA-84.3 Filtros. selección de meses, producto y color para ventas y producción, con máximo 36 meses y sin futuro. Inventario actual, consumo por pedido y proveedores indican su alcance global cuando no existe atribución fiable por variante; no se aplican falsos filtros. Referencia DemandaHistorica solo global, diferenciada del histórico transaccional.

CA-84.4 Operación. gráficos separados de físico/reservado/necesidad adicional por material; lotes creados en período planificados frente a terminados al corte; materiales planificados frente a consumos y mermas registrados para la cohorte de pedidos; plazos esperados frente a recepciones aceptadas por proveedor/material. No sumar unidades incompatibles ni confundir holgura con merma real.

CA-84.5 Evidencia y acción. tablas accesibles con valores exactos y definiciones junto a los gráficos; enlaces a pedidos, producción, calidad, recepción e HU-82. Gráficos y CSV reflejan el mismo filtro, corte y clasificación. No atribuir causalidad a fechas comerciales sintéticas.

CA-84.6 Proyección. sección explica que el nuevo motor todavía no entrega pronósticos ni intervalos. No se inventan ventas futuras, rangos de confianza, rankings de ahorro ni recomendaciones automáticas. Se conserva el acceso a la proyección existente como herramienta separada.

CA-84.7 Interacción. gráficos reales con leyendas/tooltip, controles accesibles y detalle; sin JavaScript, tablas y filtros siguen disponibles. Moneda CLP, ejes con unidades, colores distinguibles, estado textual, lectura a 390/800/1280 px y tablas con desplazamiento interno.

CA-84.8 Verificación. pruebas de totales, devolución/entrega sin duplicación, aislamiento, filtros inválidos, datos vacíos, cantidades cero, series discontinuas, exportación, gráficos renderizados y navegación a HU-82. La visualización local no acredita preparación productiva ni aceptación empresarial.

Especificación y aceptación: docs/requisitos/HU84_TABLERO_ANALISIS.md, CA-84.1 a CA-84.8. Resultados y límites en docs/BITACORA_DESARROLLO.md y backend/evidencia/hu84/. La verificación técnica local no equivale a aceptación empresarial, impacto medido o aprobación docente.

### 4.2.10 Unificación visual de componentes, formularios y jerarquía operativa

HU-85. Como usuario del sistema, quiero que los formularios, filtros, tablas, tarjetas y acciones principales mantengan una estructura visual y táctil uniforme en los módulos operativos y en el catálogo público, para identificar de inmediato la acción principal y operar sin controles ambiguos en computador, tablet y teléfono.

RF-25: Homologar controles, formularios, barras de filtro, paneles y jerarquía de acciones operativas y públicas con zona táctil mínima de 44 px y sin avisos duplicados. Prioridad Must; incremento I10. Necesidades N-05, N-06, N-08 y N-12; relacionados RF-18, RF-20, RF-21, RF-22 y RF-24. La ampliación HU-85/HU-86 del 12-11-2026 incorpora RF-25/RF-26 e I10 para unificación visual y armonización cromática del sistema antes del nuevo motor. El alcance vigente es de 86 historias: 79 estimadas por 311 puntos y HU-80 a HU-86 sin estimación. La implementación, pruebas y regeneración de las 75 capturas locales se registran en la bitácora; aceptación en tablet física, validación empresarial y calendario permanecen pendientes. No se despliega al servidor remoto ni se altera la lógica de negocio.

La revisión visual de las 75 pantallas del sistema identificó asimetrías entre los módulos consolidados (bandeja de pedidos, portal mayorista y taller) y las vistas incorporadas en los incrementos posteriores (gestión de privacidad, centro de notificaciones, disponibilidad de abastecimiento y calidad de históricos). En estas últimas, algunos botones y campos carecían de las clases de superficie y borde del sistema, lo que reducía la claridad táctil en tablet y escritorio.

Se homologan los formularios y barras de filtro en rejillas horizontales responsivas con campos de 44 px de altura mínima, bordes con contraste >= 3:1 y botones con jerarquía explícita (.boton-primario, .boton-secundario y .boton-peligro). En el centro de notificaciones se incorpora aria-current='page' y destaque visual para la pestaña activa; en gestión de privacidad se elimina la inclusión duplicada del parcial de mensajes globales y se agrupan las acciones en paneles.

En el detalle de pedido se destaca con estilo primario la acción operativa principal (Preparar orden de trabajo o abrir la orden activa) frente a los enlaces administrativos secundarios. En el catálogo público se equilibra la altura descriptiva de las tarjetas de producto y se incorpora un emblema de respaldo en la sección institucional cuando no se ha cargado una fotografía secundaria.

Diseño técnico: actualización de tokens CSS en frontend/src/comun/tokens.css, reglas de componentes en estilos.css, publico.css, notificaciones.css y analisis.css, paleta de series en series.ts y plantillas Django de privacidad, notificaciones, indicadores, compras, ventas, paneles y sitio público. No se agregan migraciones ni dependencias externas.

CA-85.1 Controles y formularios. los botones primarios, secundarios y de peligro utilizan clases explícitas (`.boton-primario`, `.boton-secundario`, `.boton-peligro`), relleno visible, borde o superficie diferenciada y altura mínima táctil de 44 px en gestión de privacidad (`/privacidad/gestion/`), centro de notificaciones (`/notificaciones/`, `/notificaciones/configurar/`), evaluación de abastecimiento (`/compras/disponibilidad/`), calidad de históricos (`/analisis/calidad/`) y tablero de análisis (`/analisis/`).

CA-85.2 Barras de filtro y pestañas. los formularios de filtro en centro de notificaciones, calidad de históricos y tablero de análisis se disponen en rejillas horizontales responsivas con campos de 44 px de alto y bordes definidos; las pestañas del centro de notificaciones distinguen visualmente la vista activa y exponen `aria-current="page"`.

CA-85.3 Mensajes y paneles en privacidad. la vista `/privacidad/gestion/` elimina la inclusión duplicada de `_mensajes.html` (ya provista por `base.html`), agrupa las secciones operativas en contenedores `.panel` y destaca la advertencia de plazo legal sin configurar con estilo semántico `.aviso.estado-alerta`.

CA-85.4 Jerarquía en detalle de pedido. en `/ventas/pedidos/<id>/`, la acción principal del flujo productivo (`Preparar orden de trabajo` o acceso a la orden activa) se presenta con estilo primario diferenciado respecto de las acciones administrativas secundarias.

CA-85.5 Escaneabilidad en abastecimiento. en `/compras/disponibilidad/`, el desglose por material y por pedido separa con claridad las métricas de saldo, reserva, consumo y compras pendientes de los formularios de aprobación de alternativa, manteniendo etiquetas visibles y controles alineados.

CA-85.6 Equilibrio en catálogo público. las tarjetas de producto del catálogo público homologan la altura descriptiva para alinear precio y botón en cada fila, y la sección «Nuestra esencia» incorpora un contenedor visual de respaldo con emblema cuando no se ha cargado una imagen secundaria del taller.

CA-85.7 Accesibilidad y adaptabilidad. todas las vistas intervenidas mantienen lectura sin desbordamiento horizontal en anchos de 390 px, 800 px y 1280 px, con foco visible (`:focus-visible`) y etiquetas asociadas a cada control.

CA-85.8 Verificación. pruebas automatizadas de vistas, menú de trabajo por rol, componentes frontend y recorrido E2E en navegador real sin errores de consola ni regresiones funcionales.

Especificación y aceptación: docs/requisitos/HU85_UNIFICACION_INTERFAZ_OPERATIVA.md, CA-85.1 a CA-85.8. Resultados, pruebas y regeneración de capturas en docs/BITACORA_DESARROLLO.md y capturas_paginas/. La verificación técnica local no equivale a aceptación empresarial, impacto medido o aprobación docente.

### 4.2.11 Armonización cromática de talabartería y semántica de estados

HU-86. Como dueño o usuario operativo, quiero una paleta cálida coherente con la identidad de talabartería y colores de estado reservados para lo que requiere atención, para distinguir sin fatiga visual las alertas reales, los faltantes de material y las series de análisis.

RF-26: Armonizar la paleta cálida de talabartería con contraste WCAG AA y reservar los colores semánticos para alertas, faltantes e indicadores que requieren atención. Prioridad Must; incremento I10. Necesidades N-05, N-06, N-08 y N-12; relacionados RF-18, RF-20, RF-21, RF-22 y RF-24. La ampliación HU-85/HU-86 del 12-11-2026 incorpora RF-25/RF-26 e I10 para unificación visual y armonización cromática del sistema antes del nuevo motor. El alcance vigente es de 86 historias: 79 estimadas por 311 puntos y HU-80 a HU-86 sin estimación. La implementación, pruebas y regeneración de las 75 capturas locales se registran en la bitácora; aceptación en tablet física, validación empresarial y calendario permanecen pendientes. No se despliega al servidor remoto ni se altera la lógica de negocio.

Se armoniza la temperatura cromática de las superficies de trabajo reemplazando el gris verdoso frío (--mesa-ceniza: #ECEDE8) por piedra/pergamino cálido (#F3EFEA) y bordes en tono arena (#D8CFC2), coherentes con el cuero vaqueta (#3E2617), la suela curtida (#7B4321) y el hilo crudo (#E9D9B8). En el sitio público se sustituye el tono mostaza verdoso por bronce de talabartería (--publico-oro: #C8963E; --publico-oro-texto: #7D5314) y se refuerza el borde de tarjetas con --publico-taupe-claro (#CFC0AD), cumpliendo contraste WCAG AA.

Se aplica el principio de reservar el color semántico para lo que requiere atención. En los paneles por rol, las tarjetas de tareas y decisiones con conteo cero («Nada pendiente») se presentan con insignia neutra (estado-neutro) en la plantilla, evitando que ocho pastillas verdes simultáneas compitan con las alertas ámbar o críticas rojas. Asimismo, se incorpora .estado-pendiente_pago en ámbar junto a .estado-pendiente_revision y se añaden insignias semánticas en abastecimiento (/compras/disponibilidad/) y calidad de históricos (/analisis/calidad/).

Finalmente, las series de Chart.js en frontend/src/analitica/series.ts y el mapa de calor estacional (.intensidad-0 a .intensidad-4 en analisis.css) adoptan los tonos cuero, bronce, verde, azul y rojo del sistema de diseño, eliminando la escala fría desconectada de la identidad visual del proyecto.

Diseño técnico: actualización de tokens CSS en frontend/src/comun/tokens.css, reglas de componentes en estilos.css, publico.css, notificaciones.css y analisis.css, paleta de series en series.ts y plantillas Django de privacidad, notificaciones, indicadores, compras, ventas, paneles y sitio público. No se agregan migraciones ni dependencias externas.

CA-86.1 Superficies cálidas. los tokens base `--mesa-ceniza` (`#f3efea`) y `--borde` (`#d8cfc2`) sustituyen el matiz gris verdoso frío por piedra/pergamino cálido, armonizando los paneles operativos con los tonos cuero vaqueta (`#3e2617`), suela curtida (`#7b4321`) e hilo crudo (`#e9d9b8`).

CA-86.2 Bronce de talabartería y contraste público. en el tema público, los acentos mostaza verdosos se reemplazan por bronce cálido de herraje (`--publico-oro: #c8963e`, `--publico-oro-oscuro: #a87624`, `--publico-oro-texto: #7d5314`, `--publico-oro-claro: #dfb464`) y el borde de tarjetas se refuerza con `--publico-taupe-claro` (`#cfc0ad`), cumpliendo contraste WCAG AA (`>= 4,5:1` en texto normal y `>= 3:1` en bordes de controles y foco).

CA-86.3 Jerarquía semántica en paneles. en los tableros por rol, las tarjetas de tareas o decisiones con conteo `0` («Nada pendiente») se presentan con estilo visual neutro (`estado-neutro`) en la plantilla para reservar los colores semánticos (verde, ámbar y rojo) a los indicadores activos y pendientes reales.

CA-86.4 Cobertura de estados de pedido y pago. se incorpora la regla `.estado-pendiente_pago` asociada al ámbar de alerta (`--alerta` / `--alerta-fondo`) junto a `.estado-pendiente_revision`, manteniendo el color púrpura (`--pendiente`) exclusivo para operaciones locales pendientes de sincronización en tablet.

CA-86.5 Señalización cromática en abastecimiento. la vista `/compras/disponibilidad/` distingue mediante insignias semánticas (`.estado-peligro`, `.estado-alerta`, `.estado-ok`) y avisos destacados los materiales con faltante neto o con órdenes de compra vencidas frente a los materiales cubiertos.

CA-86.6 Semántica en calidad de históricos. la tabla de revisión mensual en `/analisis/calidad/` incorpora insignias semánticas para diferenciar meses preparados/revisados, meses pendientes o sin comprobar y registros sintéticos.

CA-86.7 Paleta de analítica y mapa de calor. el módulo `frontend/src/analitica/series.ts` y la escala `.intensidad-0` a `.intensidad-4` en `analisis.css` adoptan la paleta cromática del sistema (cuero suela `#7b4321`, bronce `#b4893a`, verde `#24613a`, azul `#23507a`, rojo `#9b2318` y gradiente cálido de pergamino a cuero en el mapa estacional).

CA-86.8 Verificación. comprobación de contraste, pruebas unitarias de frontend y backend, regresión visual E2E en 390/800/1280 px y regeneración de las 75 capturas de referencia del sistema.

Especificación y aceptación: docs/requisitos/HU86_ARMONIZACION_CROMATICA_ESTADOS.md, CA-86.1 a CA-86.8. Resultados, pruebas y regeneración de capturas en docs/BITACORA_DESARROLLO.md y capturas_paginas/. La verificación técnica local no equivale a aceptación empresarial, impacto medido o aprobación docente.

### 4.2.12 Motor predictivo y escenarios de decisión

HU-87. Como dueño, quiero comparar métodos con los datos de partida, conservar pronósticos y explorar demanda adicional, materiales y capacidad, para anticipar decisiones con explicaciones y supuestos visibles.

El 14-11-2026 se incorpora HU-87, RF-27 e I11 por instrucción del usuario. El alcance alcanza 87 historias: las 79 estimadas conservan 311 puntos y HU-80 a HU-87 permanecen sin estimar. Se implementa un primer motor predictivo evaluable con los datos de partida del caso; no se exige información empresarial real como condición de desarrollo. No se espera coincidencia exacta con el futuro. Las pruebas, resultados y limitaciones se registran en la bitácora y en backend/evidencia/hu87/. Esta entrega es local. No se incorporan CP-SAT ni nuevas bibliotecas científicas y no se despliega al servidor.

RF-27: Comparar métodos mediante cortes temporales, versionar predicciones y generar escenarios explicables de demanda adicional, capacidad y materiales. Se relaciona con RF-12, RF-22, RF-23 y RF-24. El historial de referencia y las entregas registradas se seleccionan por separado; no se suman ni se rellenan meses ausentes con ceros.

La investigación de Hyndman y Athanasopoulos (2021), capítulos 3, 5 y 8, fundamenta la referencia estacional, el ajuste por componentes, la evaluación temporal y el suavizamiento. Winters (1960) constituye un antecedente científico del pronóstico de ventas mediante promedios exponenciales; no se atribuye a esta implementación propia equivalencia con todo su método ni se transfieren sus resultados al caso.

Se comparan el mismo mes del año anterior, el motor ponderado vigente y un nivel suavizado sobre datos ajustados por efectos estacionales aditivos. Todos los métodos elegibles usan los mismos orígenes y horizontes. Se selecciona por MAE y desempate determinista; se informa también sesgo, RMSE y WAPE cuando su denominador es válido. Los cortes reservados pertenecen al conjunto del caso, no requieren datos reales. El desempeño se interpreta dentro de ese conjunto y del protocolo declarado.

La decisión D-59 compara reutilizar el núcleo Python con incorporar Statsmodels o StatsForecast: se implementan fórmulas acotadas y verificables sin dependencias nuevas en este incremento. Se conserva el motor anterior como referencia. La comparación de resultados y las pruebas fundamentan esta implementación limitada, sin afirmar superioridad universal ni equivalencia con AutoETS. La auditoría académica de las otras tecnologías de los informes sigue abierta.

Cada ejecución conserva fuente, datos, parámetros, huella, fecha, versión y errores por corte. El rango orientativo usa errores anteriores del horizonte y no representa probabilidad calibrada. Un ajuste comercial por mes y motivo es un supuesto del dueño, no un efecto causal aprendido. La previsión se concilia con entregas y compromisos, manteniendo íntegros los pedidos aunque superen el pronóstico.

La fotografía operativa actual se distingue de la evaluación histórica. Los materiales se calculan mediante HU82 más la demanda adicional bajo mezcla y color declarados; no se vuelven a descontar reservas. Las cantidades de compra son orientativas y no acreditan cupo, crédito, espacio ni llegada oportuna. La capacidad es un agregado teórico, no una programación detallada. Ninguna ejecución modifica stock, pedidos, compras ni fechas comprometidas.

CA-87.1 a CA-87.12: permisos de dueño, CSRF, idempotencia, series consecutivas, cortes temporales sin fuga, conservación de compromisos, escenarios, versiones, materiales, capacidad y navegación accesible. Especificación en docs/requisitos/HU87_MOTOR_PREDICTIVO.md; fundamento y evaluación en docs/MOTOR_PREDICTIVO_HU87.md. La optimización avanzada de producción se tratará en un incremento separado, sin presentar sus capacidades como implementadas.

### 4.2.13 Acceso de trabajadores desde Intranet

HU-88. Como visitante o cliente, se requiere que la pantalla de ingreso muestre únicamente el acceso de clientes y que el acceso de trabajadores se encuentre en un enlace Intranet del pie de página, para distinguir el ingreso comercial del acceso interno.

La historia precisa HU-72 y RF-19, relacionados con la navegación pública de RF-18 y con la necesidad N-06. Tiene prioridad Must y sus puntos quedan por estimar, igual que HU-80 a HU-87. El alcance vigente alcanza 88 historias: las 79 estimadas conservan 311 puntos. Es un ajuste de navegación del incremento I6, sin bibliotecas nuevas ni cambios de arquitectura.

Separar ambos ingresos evita que la pantalla de clientes invite a usar el acceso del personal y mantiene en cada formulario solo las opciones que corresponden a su público: registro, recuperación de clave y Google para clientes; ingreso del equipo, con sus propios controles, para trabajadores. El acceso interno sigue disponible desde cualquier página pública mediante el pie de página.

CA-88.1 a CA-88.4: el ingreso de clientes conserva su formulario, recuperación, registro y Google, sin invitación ni enlace al equipo; el pie público muestra un único enlace Intranet navegable con teclado hacia /equipo/ingresar/; se conservan rutas, permisos, separación de roles, límites de intentos y política de autenticación de cada entorno; la verificación incluye la regresión de accesos separados y registro y la inspección del HTML renderizado. Especificación en docs/requisitos/HU88_ACCESO_INTRANET.md.

Verificación: 88 pruebas de accesos separados y registro de clientes aprobadas, y la suite completa del backend con 1.289 pruebas aprobadas el 16-11-2026. La historia se registró después de implementar el cambio; no se atribuye una secuencia documental previa inexistente.

El 16-11-2026 se publicaron HU-87 y HU-88 en la demostración HTTPS, con respaldo previo, la migración del motor predictivo aplicada y las cuentas, la configuración y los datos conservados. En el servidor, la portada muestra el enlace Intranet y la pantalla del motor exige sesión del dueño. Este registro reemplaza la indicación anterior de que HU-87 era una entrega solo local.

## 4.3 Modelo de datos

El modelo lógico define cómo se organiza la información oficial del sistema en PostgreSQL. Se compone de 34 entidades y 217 atributos, agrupados en ventas, materiales, producción y seguridad. Las entidades se normalizaron hasta la tercera forma normal, para evitar datos repetidos y mantener una sola fuente de información. Por ejemplo, el precio aplicado se conserva en la línea del pedido, aunque después cambie la lista de precios, porque representa un hecho histórico. El detalle de cada atributo se presenta en el diccionario de datos del Anexo H.


### 4.3.1 Diagramas del modelo lógico

Figura 11

Modelo lógico de ventas

Nota. Elaboración propia. PK: clave primaria. FK: clave foránea. UK: valor único. Solo se muestran atributos principales.

La Figura 11 muestra que el pedido es el centro de la operación comercial. De él dependen sus líneas, pagos, documentos y despachos. La línea de despacho se vincula con el lote, lo que permite relacionar una devolución con su fabricación.

Figura 12

Modelo lógico de materiales

Nota. Elaboración propia. PK: clave primaria. FK: clave foránea. UK: valor único. Solo se muestran atributos principales.

La Figura 12 separa la lista de materiales, que define qué se necesita, de las reservas y movimientos, que registran lo ocurrido. ListaMateriales se vincula con Variante y Proyeccion con Producto, entidades presentadas en el diagrama de ventas.

Figura 13

Modelo lógico de producción y control

Nota. Elaboración propia. PK: clave primaria. FK: clave foránea. UK: valor único. Solo se muestran atributos principales.

La Figura 13 relaciona cada orden con sus lotes, avances, defectos y plan de corte. Los registros de avance y defecto incluyen una clave generada en la tablet, que evita duplicados al sincronizar. Las entidades Usuario y Bitacora permiten auditar acciones críticas.


### 4.3.2 Reglas de integridad

Tabla 27

Reglas de integridad del modelo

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

La Tabla 27 traslada las reglas críticas a la base de datos o a transacciones del servidor. Esta decisión agrega una protección adicional: aunque una pantalla falle, la base de datos rechaza un registro inválido. El saldo se mantiene en Material para responder rápido, y los movimientos conservan el historial que permite recalcularlo y auditarlo. Esta redundancia controlada debe verificarse mediante una conciliación periódica.


### 4.3.3 Datos locales en la tablet

Tabla 28

Almacenamiento local en IndexedDB

| Colección | Contenido | Vigencia | Restricción |
|---|---|---|---|
| Lotes asignados | Código, producto, cantidad y estación | Mientras el lote esté activo | Sin precios, costos ni clientes |
| Cola de registros | Avances y defectos pendientes | Hasta confirmación del servidor | Clave única por registro |
| Sesión de trabajo | Usuario y estación actual | Según expiración de sesión | Se elimina al revocar el acceso |

Nota. Elaboración propia.

La Tabla 28 limita lo que se guarda en la tablet al mínimo necesario para continuar trabajando. Esto reduce el efecto de perder un dispositivo, ya que no contiene información comercial sensible. La base local no reemplaza a PostgreSQL: es una memoria temporal que se vacía a medida que el servidor confirma los registros.


## 4.4 Topología de comunicaciones

La topología describe cómo se conectan los dispositivos, redes y servicios. Su principal desafío se encuentra entre la casa y el taller, donde la señal es inestable. El resto de las comunicaciones usa Internet y conexiones cifradas. Los usuarios entran al sistema por https://talabarteriachillan.cl, donde se publica con el nombre comercial Talabartería Chillán; la razón social que emite boletas y facturas sigue siendo Correas del Itata SpA.

Figura 14

Topología de comunicaciones

Nota. Elaboración propia. Las líneas punteadas indican alimentación eléctrica de respaldo.

Tabla 29

Características de transmisión y protocolos

| Enlace | Medio | Protocolo | Puerto | Seguridad |
|---|---|---|---|---|
| Tablet y nodo del taller | Wi-Fi 802.11ac | TCP/IP | No aplica | WPA2 o superior |
| Nodo del taller y router | Enlace Wi-Fi | TCP/IP | No aplica | WPA2 o superior |
| Empresa y servidor | Internet del hogar | HTTPS | 443 | TLS |
| Clientes y servidor | Internet | HTTPS | 443 | TLS |
| Redirección web | Internet | HTTP a HTTPS | 80 | Sin datos sensibles |
| Servidor y base de datos | Red privada de la nube | PostgreSQL | Según clúster | TLS con verificación |
| Aplicación y Redis | Red interna de Docker | Redis | Sin exposición pública | Red aislada |
| Servidor y OpenFactura o Webpay | Internet | HTTPS y JSON | 443 | TLS y credenciales |

Nota. Elaboración propia. El puerto de la base de datos lo define cada clúster gestionado.

La Figura 14 y la Tabla 29 muestran que el sistema no abre puertos hacia la red de la empresa: las tablets y el notebook inician las conexiones hacia el servidor. Esto simplifica la seguridad en una red de hogar.

El tráfico esperado es bajo. Un registro de avance pesa unos pocos kilobytes, y se estiman cerca de 8.600 avances al año, por lo que el mayor consumo será la primera carga de la PWA. Por lo tanto, la velocidad del plan de internet no es la principal restricción; el problema es su continuidad. El sistema Wi-Fi de dos nodos mejora la cobertura, y la cola local cubre los cortes restantes. La base de datos usa la red privada de la nube y verificación del servidor, porque el modo de conexión básico cifra el tráfico, pero no comprueba su identidad.


## 4.5 Infraestructura

Figura 15

Diseño de infraestructura

Nota. Elaboración propia.

Tabla 30

Elementos de infraestructura

| Elemento | Especificación | Función | Crecimiento |
|---|---|---|---|
| Servidor virtual | 4 GB de RAM, 2 vCPU y 80 GB SSD | Ejecutar los contenedores | Aumentar recursos |
| Nginx | Contenedor | Recibir HTTPS y entregar archivos | Sin cambios |
| Gunicorn y Django | Contenedor | Atender vistas y API | Agregar procesos |
| Celery y Redis | Contenedores | Tareas, avisos y reintentos | Separar en otro servidor |
| PostgreSQL 17 | 2 GB gestionado | Datos oficiales y respaldos | Agregar nodo de respaldo |
| Almacenamiento | Objetos en la nube | Etiquetas y documentos | Pago por uso |
| Monitoreo | Métricas y alertas | Detectar fallas | Agregar reglas |
| Equipos de la empresa | Tablets, notebook, impresora, Wi-Fi y UPS | Operación local | Agregar dispositivos |

Nota. Elaboración propia.

La Figura 15 y la Tabla 30 definen una infraestructura pequeña, pero separada por funciones. Los contenedores permiten reiniciar o actualizar un servicio sin instalar todo otra vez. La base de datos se mantiene como servicio gestionado para delegar respaldos y actualizaciones, ya que la empresa no tiene personal para administrarla. La configuración inicial no contempla redundancia completa del servidor, porque su costo no se justifica para este volumen; esa decisión se compensa con el objetivo de recuperación de cuatro horas y con el trabajo local del taller.


## 4.6 Arquitectura de la solución

Figura 16

Arquitectura de la solución por capas

Nota. Elaboración propia. En rojo se destacan los elementos de mayor aporte técnico.

La Figura 16 integra los componentes de software y hardware en siete capas. Cada capa tiene una responsabilidad: la presentación muestra información, el acceso protege las entradas, el negocio aplica reglas, la capa de decisión calcula recomendaciones, la integración conecta procesos y servicios, y las capas inferiores conservan los datos y sostienen la operación. Esta separación permite probar los motores sin depender de las pantallas.

Tabla 31

Cumplimiento de atributos de arquitectura

| Atributo | Decisión | Evidencia prevista |
|---|---|---|
| Disponibilidad | Base gestionada, monitoreo y PWA local | Medición mensual de disponibilidad |
| Escalabilidad | Crecimiento de servidor, procesos y base de datos | Prueba de carga con 20 usuarios |
| Seguridad | TLS, permisos, segundo factor y bitácora | Pruebas de acceso y análisis de seguridad |
| Mantenibilidad | Módulos, adaptadores y entornos reproducibles | Cobertura de pruebas y revisión de código |
| Rendimiento | Motores en servidor, consultas con índices y tareas en segundo plano | Tiempos de RNF-02 y RNF-03 |
| Continuidad | Respaldos, restauración y cola local | Simulacro y prueba de cortes de red |

Nota. Elaboración propia a partir de los requisitos no funcionales del informe de formulación.

La Tabla 31 conecta la arquitectura con requisitos verificables. Estas decisiones siguen las referencias ISO/IEC 25010:2023 para calidad y OWASP para seguridad, sin afirmar certificación. Los atributos se evaluarán en el plan de pruebas, por lo que aquí se presentan como objetivos de diseño y no como resultados.


## 4.7 Síntesis de la arquitectura

El capítulo definió la solución desde sus procesos hasta su infraestructura. Los modelos BPMN muestran dónde intervienen las decisiones; los casos de uso, qué puede hacer cada actor; el modelo de datos, cómo se conserva la información; y las vistas técnicas, cómo se ejecuta y se protege el sistema. El diseño mantiene una idea central: las decisiones críticas se toman en un servidor consistente, mientras el taller puede seguir trabajando cuando falla la conexión.


# V. IMPLEMENTACIÓN DE LOS KPI Y SLA

Los indicadores clave de desempeño miden si el negocio mejora, mientras los acuerdos de nivel de servicio definen la calidad con que el sistema debe operar. Ambos se complementan: un servicio disponible no garantiza mejores entregas, y una meta de negocio no se alcanza si el sistema falla.


## 5.1 Indicadores clave de desempeño

El informe de formulación definió los indicadores, su línea base y sus metas. Esta sección especifica cómo se obtendrán desde el sistema, para que el cálculo no dependa de registros manuales.

Tabla 32

Implementación de los indicadores de negocio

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

La Tabla 32 conecta cada indicador con las entidades del modelo de datos. Como los datos se generan durante la operación, el sistema puede calcularlos sin una digitación adicional. Esto exige registrar correctamente los hitos del pedido: si una entrega no se registra, el indicador OTIF quedará incompleto. Por ello, el tablero debe mostrar también los datos faltantes.

Tabla 33

Umbrales de seguimiento

| Indicador | Base | Meta | En alerta | Crítico |
|---|---|---|---|---|
| OTIF | 65 % | 90 % | Menos de 90 % | Menos de 75 % |
| Confirmación con fecha | 32 h | 3,3 h | Más de 3,3 h | Más de 8 h |
| Error de fecha | 6,5 días | 2 días | Más de 2 días | Más de 4 días |
| Exactitud de inventario | 70 % | 95 % | Menos de 95 % | Menos de 85 % |
| Faltas de material | 3 al mes | 1 al mes | Más de 1 | Más de 2 |
| Correas de 4 cm por piel | 27,2 | 28,6 | Menos de 28,6 | Menos de 27,5 |

Nota. Elaboración propia. Los umbrales son propuestas y deberán ajustarse con datos de operación.

La Tabla 33 define cuándo un indicador requiere atención. Los umbrales críticos indican una situación cercana a la línea base y deben analizarse en la revisión mensual. El tablero mostrará valor actual, tendencia y estado, y permitirá abrir el detalle de los pedidos que explican el resultado. Los indicadores se presentarán con una lectura simple porque quienes los usan no son especialistas.


## 5.2 Acuerdo de nivel de servicio

El acuerdo describe el servicio que el proveedor técnico entrega a la empresa. Se presenta como una propuesta, porque su aprobación debe registrarse antes de la puesta en marcha.

Tabla 34

Acuerdo de nivel de servicio

| Elemento | Definición |
|---|---|
| Nombre del servicio | Plataforma de gestión de pedidos, producción y abastecimiento de Correas del Itata SpA, publicada como Talabartería Chillán en talabarteriachillan.cl |
| Gestor del nivel de servicio | Equipo del proyecto, Marcelo Moyano y José Ravanal |
| Cliente | Rodrigo Sepúlveda, dueño de Correas del Itata SpA |
| Autorización | Chillán, fecha por definir. Propuesta pendiente de aprobación y firma del cliente |
| Resultado deseado | Registrar pedidos, calcular fechas, controlar materiales, seguir lotes y emitir documentos |
| Procesos apoyados | Gestión de pedidos, abastecimiento, producción y trazabilidad, venta y cobranza |
| Activos críticos | Base de datos, servidor, tablets, integración con OpenFactura y Webpay |
| Horario del servicio | Sistema disponible todos los días. Soporte de lunes a viernes, de 08:00 a 18:00. Incidentes críticos, todos los días, de 08:00 a 22:00 |
| Mantenimiento | Domingos de 22:00 a 24:00, con aviso previo. No se realizarán cambios mayores en septiembre y diciembre |
| Disponibilidad | 99 % mensual del servidor |
| Condición de no disponibilidad | El servidor no responde desde el exterior durante más de 5 minutos, fuera de la ventana de mantenimiento |
| Exclusiones | Fallas de internet o electricidad de la empresa y de servicios externos, sin perjuicio de su registro |
| Desempeño | 95 % de operaciones comunes en 2 s o menos; evaluación en 3 s o menos; simulación en 5 s o menos |
| Continuidad | RTO de 4 horas y RPO de 1 hora. El taller mantiene el registro local durante una caída |
| Reporte | Informe mensual de disponibilidad, incidentes, respaldos e indicadores |
| Revisión | Cada seis meses y después de cada temporada alta |

Nota. Elaboración propia.

La Tabla 34 reúne las condiciones del acuerdo. Una disponibilidad de 99 % permite cerca de 7,2 horas sin servicio en un mes de 30 días. Esta meta es razonable para un servidor único y una empresa pequeña; exigir más requeriría redundancia que el volumen actual no justifica. Los cortes de la red de la empresa quedan fuera de esta medición porque el proveedor no los controla, aunque la cola local reduce su efecto.

Tabla 35

Niveles de atención de incidentes

| Prioridad | Ejemplo | Respuesta inicial | Resolución | Meta |
|---|---|---|---|---|
| Crítica | Sistema caído o datos en riesgo | 1 hora | 4 horas | 90 % |
| Alta | No se pueden aprobar pedidos ni sincronizar | 2 horas | 1 día hábil | 90 % |
| Media | Falla con alternativa manual | 1 día hábil | 3 días hábiles | 85 % |
| Baja | Consulta o ajuste menor | 2 días hábiles | Próxima mantención | 85 % |

Nota. Elaboración propia. Los tiempos se cuentan dentro del horario de atención de cada prioridad.

La Tabla 35 define tiempos de atención según el efecto sobre la operación. Estos niveles son consistentes con las 10 horas mensuales de soporte consideradas en la evaluación económica. Si los incidentes superan ese tiempo, deberá revisarse el contrato de soporte.


## 5.3 Monitoreo, reporte y mejora continua

Tabla 36

Monitoreo de los niveles de servicio

| Métrica | Herramienta | Frecuencia | Acción ante incumplimiento |
|---|---|---|---|
| Disponibilidad | Monitoreo externo del sitio | Cada 5 minutos | Alerta al equipo técnico |
| Tiempo de respuesta | Métricas de la aplicación | Continua | Revisar consultas y carga |
| Uso de recursos | Monitoreo del servidor | Continua | Aumentar capacidad |
| Respaldos | Base gestionada y prueba de restauración | Diaria y trimestral | Repetir y corregir |
| Registros pendientes | Panel de sincronización | Diaria | Revisar dispositivos |
| Incidentes | Registro de tickets | Por evento | Analizar causa |

Nota. Elaboración propia.

La Tabla 36 permite comprobar el cumplimiento con datos. Cada mes se revisarán los resultados con el dueño, y cada temporada alta se evaluará si deben ajustarse capacidad, umbrales o tiempos de atención. Este ciclo aplica la mejora continua de ITIL 4 de forma proporcional a la empresa.


# VI. PLAN DE PRUEBAS Y NORMAS

El plan de pruebas define cómo se comprobará que el sistema cumple sus requisitos antes de ser usado en la operación. Este capítulo describe lo que se ejecutará durante la construcción y la validación, por lo que sus valores son criterios de aceptación y no resultados obtenidos.


## 6.1 Enfoque y alcance

Las pruebas se organizan en tres momentos: durante el desarrollo, antes de la entrega y con los usuarios. Esta separación permite encontrar los errores de lógica cuando su corrección es más barata y reservar a los usuarios la evaluación de lo que solo ellos pueden juzgar, como la utilidad de una pantalla en el taller.

El esfuerzo se concentra donde una falla causa más daño: una fecha mal calculada compromete una entrega, una reserva concurrente puede dejar stock negativo, y un avance perdido rompe la trazabilidad. Por ello, los motores de decisión y la sincronización reciben pruebas más exigentes que las pantallas de consulta. El plan cubre las historias Must y agrega las Should o Could solo cuando se construyan. No se prueba la infraestructura interna de OpenFactura ni de Transbank, sino el comportamiento del sistema frente a sus respuestas.


## 6.2 Ambientes y datos de prueba

Tabla 37

Ambientes de prueba

| Ambiente | Composición | Servicios externos | Uso |
|---|---|---|---|
| Local | Docker Compose con PostgreSQL 17 y Redis | Simulados | Pruebas unitarias y depuración |
| Integración continua | GitHub Actions con base de datos temporal | Simulados | Pruebas automáticas en cada cambio |
| Preproducción | Infraestructura contratada, antes de la puesta en marcha | OpenFactura de desarrollo y Webpay de integración | Humo, alfa, carga, estrés, seguridad y recuperación |
| Taller | Preproducción, tablets Android y red Wi-Fi de la empresa | Los mismos de preproducción | Beta y aceptación |

Nota. Elaboración propia.

La Tabla 37 separa los ambientes según lo que cada uno puede demostrar. Las pruebas de carga se ejecutan en la infraestructura contratada, porque un resultado obtenido en un computador de desarrollo no representa el servidor de 4 GB. Al realizarse antes de la puesta en marcha, no requieren un servidor adicional. El ambiente de taller es necesario porque la señal inestable no se reproduce por completo en un laboratorio.

Los datos de prueba reproducen el caso: productos, materiales, proveedores, diez clientes y el stock del Anexo B. Los nombres, RUT y contactos serán sintéticos, de modo que las pruebas no expongan datos personales. En la prueba beta, los pedidos reales se registran con el código del cliente, sin agregar datos de contacto. Los datos se cargan con un script repetible, para que cada ejecución parta del mismo estado y sus resultados puedan compararse.


## 6.3 Tipos de prueba

Tabla 38

Pruebas que se realizarán

| Tipo | Qué valida | Herramienta | Momento | Criterio de aprobación |
|---|---|---|---|---|
| Unitarias | Reglas, cálculos, estados y componentes React | pytest y Vitest | Cada cambio | Cobertura de 80 % general y 90 % en reglas críticas |
| De propiedades | Reglas que deben cumplirse con cualquier dato | Hypothesis | Cada cambio | Ninguna regla violada |
| Integrales | Módulos, base de datos, tareas y adaptadores | pytest | Cada cambio | Todas aprobadas |
| Funcionales | Flujos completos en el navegador | Playwright | Cierre de cada incremento | Flujos del incremento aprobados |
| De regresión | Que un cambio no afecte lo construido | Conjunto automático | Cada cambio | Sin fallas nuevas |
| De humo | Que la versión desplegada funcione | Script y Playwright | Cada despliegue | Ingreso, base de datos, tareas, PWA y sincronización operan |
| Alfa | Sistema completo, operado por el equipo | Escenarios CA | Semana 16 | Escenarios Must aprobados |
| Carga y estrés | Rendimiento y límite de capacidad | Locust | Semana 16 | RNF-02 y RNF-03 cumplidos |
| Seguridad | Accesos, vulnerabilidades y dependencias | OWASP ZAP, Bandit, pip-audit y npm audit | Cada cambio y semana 16 | Sin hallazgos críticos ni altos |
| Recuperación | Restauración y cortes de red | Simulacro cronometrado | Semana 17 | RNF-05 y RNF-08 cumplidos |
| Beta | Uso real en el taller y la oficina | Lista de control y SUS | Semana 17 | RNF-04 cumplido y sin defectos críticos |
| Aceptación | Conformidad de la empresa | Acta de aceptación | Semana 18 | Aprobación del dueño |

Nota. Elaboración propia. Vitest se agrega para las pantallas construidas con React.

La Tabla 38 reúne las pruebas del proyecto. Las unitarias, integrales y de regresión se ejecutan automáticamente, porque repetirlas a mano no sería viable con dos personas. Las pruebas de humo son breves y deciden si una versión desplegada puede seguir evaluándose; si fallan, se vuelve a la versión anterior. Vitest usa la configuración de Vite y evita mantener otra cadena de herramientas para el código de React.


## 6.4 Pruebas de las reglas críticas

Tabla 39

Reglas verificadas mediante pruebas de propiedades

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

La Tabla 39 expresa reglas que no dependen de un ejemplo específico. Una prueba tradicional confirma que una reserva concreta funciona; una prueba de propiedades genera muchas secuencias y busca aquella que rompe la regla, lo que resulta adecuado para errores de combinación difíciles de anticipar. La concurrencia requiere además una prueba integral contra PostgreSQL, porque los bloqueos reales no se reproducen en una prueba unitaria. Esa prueba ejecuta 20 reservas simultáneas sobre el mismo material, según RNF-06.


## 6.5 Pruebas de carga y estrés

Tabla 40

Perfiles de carga y estrés

| Perfil | Condición | Duración | Resultado esperado |
|---|---|---|---|
| Carga nominal | 20 usuarios simultáneos en operaciones comunes | 15 minutos | 95 % de respuestas en 2 s o menos |
| Motores | 30 órdenes activas, con evaluaciones y simulaciones | 15 minutos | Evaluación en 3 s y simulación en 5 s o menos |
| Estrés | Aumentos de 20 a 80 usuarios, en escalones de 20 | 5 minutos por escalón | Identificar el límite y recuperar sin intervención |
| Sincronización | Dos tablets envían 200 registros pendientes cada una | Hasta terminar | Sin pérdidas ni duplicados |
| Resistencia | 10 usuarios con actividad continua | 2 horas | Sin aumento sostenido de memoria ni errores |

Nota. Elaboración propia. Los escalones y volúmenes son criterios de diseño de la prueba.

La Tabla 40 distingue dos preguntas. La carga comprueba que el sistema cumple sus metas con el uso esperado, mientras el estrés busca el punto donde deja de cumplirlas y observa si se recupera. Cuatro personas no generan 80 sesiones, pero el portal y la tienda reciben usuarios externos, y el resultado indica cuánto margen existe antes de aumentar el servidor. El perfil de sincronización representa el peor caso operativo: las tablets vuelven a conectarse después de un corte prolongado y envían sus registros al mismo tiempo.


## 6.6 Pruebas alfa, beta y de aceptación

La prueba alfa se realiza en preproducción con el equipo del proyecto, siguiendo los escenarios de principio a fin. Su propósito es encontrar los defectos de integración antes de que los usuarios dediquen tiempo a la operación. Esto importa porque la empresa tiene cuatro personas, y cualquier hora de prueba se resta a la producción.

La prueba beta se realiza durante cinco días hábiles con el dueño, la administración y los dos operarios. Los pedidos reales se registran en paralelo: el sistema aún no reemplaza el método actual, de modo que una falla no afecte una entrega. Se observa el registro en las tablets, el tiempo por avance y los problemas de señal. Al término se aplica el cuestionario SUS, cuya meta es de al menos 70 puntos. Los documentos tributarios y los pagos siguen en ambientes de prueba, por lo que esta etapa no emite documentos válidos ni realiza cobros.

La prueba de aceptación se realiza con el dueño, quien ejecuta los escenarios principales en el taller, con los pedidos registrados durante la beta, y revisa los defectos pendientes. El resultado se registra en un acta con la versión evaluada, la fecha, los escenarios aprobados y las observaciones. La aprobación permite preparar la puesta en marcha, que incluye la validación que Transbank exige antes de operar en producción.


## 6.7 Trazabilidad de las pruebas

Para comprobar la cobertura, se cruzaron los 28 casos de uso con los escenarios de aceptación. Seis situaciones no contaban con un escenario propio, por lo que se agregan los siguientes.

Tabla 41

Escenarios de aceptación agregados

| Código | Escenario | Resultado esperado |
|---|---|---|
| CA-18 | Exportar la información contable de un mes | El archivo incluye ventas y compras del período, y sus totales coinciden con el sistema |
| CA-19 | Recibir un lote de cuero con una cantidad menor a la comprada | Aumenta el stock recibido y mantiene la diferencia pendiente |
| CA-20 | Generar una orden e imprimir el QR de un lote | La tablet lee la etiqueta y abre el lote correcto |
| CA-21 | Registrar un pago parcial de una factura vencida | Actualiza el saldo y mantiene el documento en cobranza |
| CA-22 | Desactivar un usuario con una sesión abierta | El usuario pierde el acceso y la acción queda en la bitácora |
| CA-23 | Comprar en la tienda con tarjetas de prueba aprobada y rechazada | Solo el pago aprobado confirma el encargo |

Nota. Elaboración propia.

La Tabla 41 completa el conjunto, que aumenta a 23 escenarios. Estos casos verifican situaciones comunes de la operación, como la recepción incompleta o el pago parcial, que suelen originar diferencias entre el sistema y la realidad.

Tabla 42

Trazabilidad entre casos de uso y escenarios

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

La Tabla 42 muestra que los 28 casos de uso tienen al menos un escenario. De ellos, 4 son condicionales: sus pruebas se ejecutarán solo si la historia se construye. Esta condición evita presentar como validado un alcance que podría postergarse.

Tabla 43

Verificación de los requisitos no funcionales

| Requisito | Criterio | Prueba | Evidencia |
|---|---|---|---|
| RNF-01 | Notebook, tablet y teléfono | Funcional en tres tamaños | Informe de Playwright |
| RNF-02 | 95 % en 2 s con 20 usuarios | Carga nominal | Informe de Locust |
| RNF-03 | Evaluación en 3 s y simulación en 5 s | Perfil de motores | Informe de Locust |
| RNF-04 | Tres toques, 10 s y SUS de 70 | Beta | Observación y cuestionario |
| RNF-05 | 50 cortes sin pérdidas ni duplicados | Recuperación | Conciliación de registros |
| RNF-06 | 20 reservas sin stock negativo | Integral de concurrencia | Informe de pytest |
| RNF-07 | Disponibilidad de 99 % | Monitoreo desde preproducción | Reporte de disponibilidad |
| RNF-08 | RPO de 1 hora y RTO de 4 horas | Simulacro de restauración | Acta con tiempos |
| RNF-09 | Roles, HTTPS y segundo factor | Seguridad y casos negativos | Informe de ZAP y pruebas |
| RNF-10 | Registro de acciones críticas | Integral | Revisión de bitácora |
| RNF-11 | Sin datos de tarjeta y confirmación en servidor | CA-14 y CA-23 | Resultado del escenario |
| RNF-12 | Datos mínimos y acceso limitado | Revisión de campos y permisos | Lista de control |
| RNF-13 | Cobertura de 80 % y 90 % | Unitarias | Informe de cobertura |

Nota. Elaboración propia a partir de los requisitos no funcionales.

La Tabla 43 asigna a cada requisito una prueba y una evidencia. RNF-07 tiene una limitación: las tres semanas de validación permiten revisar el monitoreo, pero el cumplimiento mensual solo se podrá demostrar después de la puesta en marcha. RNF-04 tampoco puede validarse sin usuarios, por lo que depende de la prueba beta.


### 6.7.1 Evidencia local del incremento I6 y HU-80

La construcción local incorpora la navegación pública con sesión, el retorno al destino previo después de ingresar por correo o Google y, sin destino previo, la portada para clientes. Los accesos del personal permanecen separados. El catálogo de demostración utiliza una base SQLite independiente; pagos y documentos continúan simulados. El ingreso Google es real en modo de prueba. El perfil Gmail puede enviar mensajes reales cuando está habilitado; la autenticación SMTP se comprobó sin enviar correos.

La suite general ejecutada el 11 de noviembre de 2026 aprobó 1.105 pruebas, omitió 26 por condiciones del entorno y excluyó 12 pruebas de extremo a extremo. La cobertura de esa ejecución fue de 92,63 %. Posteriormente se ampliaron los recorridos de privacidad: las 22 pruebas específicas aprobaron y la cobertura acumulada alcanzó 93,50 %, con 96 % en el módulo de privacidad. Tras el ajuste final que conserva huellas de identidades Google cerradas, se ejecutaron 44 pruebas de privacidad y registro, todas aprobadas. Estas ejecuciones se superponen y sus cantidades no se suman como si fueran pruebas distintas.

La validación comprende política versionada, aceptación por correo y Google, cuentas anteriores sin evidencia inventada, permisos por titular, solicitudes y respuestas, ingreso reciente para operaciones sensibles, descarga temporal y de un uso, cierre con pedidos pendientes, revocación de acceso y desvinculación segura. Se comprobaron también la recepción externa sin vinculación por correo y la minimización de los perfiles Google. Ruff y Bandit no informaron hallazgos en el alcance comprobado; mypy revisó 66 archivos sin incidencias y Django no detectó errores de configuración. Las seis migraciones de privacidad se aplicaron exclusivamente a la base demo, después de crear un respaldo consistente.

Las omisiones incluyen pruebas que requieren PostgreSQL y bibliotecas de generación PDF ausentes. Los triggers de evidencia y el bloqueo real de filas requieren validación sobre PostgreSQL; no se declara verificada la concurrencia por ejecutar SQLite. Tampoco se acreditan la operación productiva, la entrega de correos, la aceptación de usuarios en el taller ni los resultados económicos mediante estas pruebas. La captura backend/evidencia/hu80/politica-local.png registra la revisión visual de la política de demostración.

La matriz obligación, criterio, control, prueba y límite se conserva en docs/PRIVACIDAD_HU80.md. La aprobación de la política real, conservación y eliminación comercial, contratos, transferencias, responsables y ejercicio operativo permanece pendiente. El documento docs/DEFINICIONES_EMPRESA_HU80.md reúne las respuestas de la empresa necesarias para completarlos. La evidencia local constituye avance técnico y no certificación jurídica ni cierre completo de HU-80.


### 6.7.2 Complemento técnico HU-80: decisiones revisadas y construcción local

El documento «Decisiones de la Empresa HU-80 (Revisadas)2.pdf» se utiliza como antecedente de definición empresarial, sin equipararlo a una política publicada ni a una aprobación jurídica. La mayoría de edad se declara mediante una casilla obligatoria, sin solicitar fecha de nacimiento ni documento de identidad. El registro por correo y Google conserva la fecha de esa declaración; las cuentas anteriores mantienen el campo vacío y la solicitud mayorista exige una declaración explícita antes de guardar nueva evidencia. La declaración no constituye verificación documental de edad.

El cierre incorpora la comprobación de saldos mediante el cálculo utilizado por cobranza, además de impedir el cierre con pedidos activos. Los pedidos, pagos y documentos se conservan. La confirmación se guarda en una bandeja transaccional y se intenta después de confirmar la transacción; un fallo SMTP no reactiva la cuenta. Los reintentos conservan temporalmente el destinatario, que se elimina de la bandeja cuando el envío queda confirmado. La confirmación SMTP no acredita lectura ni entrega final, y una interrupción entre envío y confirmación puede producir un aviso duplicado.

La conciliación de restauraciones utiliza una exportación firmada de huellas de correo e identidad Google, sin identificadores originales. Su clave de firma es independiente y exige identificar el entorno; también comprueba la compatibilidad de la clave HMAC de las huellas. Por defecto simula sin modificar datos. La aplicación explícita revoca accesos y conserva bloqueos incluso para cuentas ausentes del respaldo. Las coincidencias se resuelven por huella y no por identificador de usuario. Un archivo alterado, un entorno incompatible o una coincidencia con personal interno detienen la operación.

El registro externo debe mantenerse actualizado y custodiarse fuera de los respaldos restaurables, con acceso restringido. Un archivo firmado no detecta por sí solo que se eligió una exportación antigua: el operador debe acreditar su fecha, integridad y cobertura hasta el último cierre antes de reabrir el tráfico. La programación, custodia externa, cifrado y simulacro sobre infraestructura real permanecen pendientes; el comando local no acredita esas condiciones.

La suite general de esta revisión aprobó 1.119 pruebas, omitió 26 y excluyó 12 de extremo a extremo. Las nueve pruebas del complemento comprueban la casilla obligatoria, el envío posterior a la confirmación transaccional, el reintento tras fallo SMTP, la deuda de un pedido entregado, la exportación sin identificadores originales y la restauración por identidad Google, con simulación, repetición y rechazo de alteraciones. Los correos de prueba permanecieron en memoria. Las ejecuciones específicas se superponen con la suite general y no se suman. Continúan pendientes las pruebas de concurrencia y triggers sobre PostgreSQL y los recorridos productivos. No se ha repetido la medición de cobertura en esta revisión.

Las definiciones de RUT, domicilio y contacto requieren respaldo documental y comprobación operativa antes de publicarse. Las propuestas de conservación, contratos, transferencias y plazos requieren revisión jurídica y aprobación por tratamiento. La historia permanece abierta para su cierre empresarial y operativo; no se ejecutaron purgas comerciales ni cambios en Google Cloud ni despliegue productivo.

## 6.8 Gestión de defectos y calendario

Tabla 44

Clasificación de defectos

| Severidad | Definición | Ejemplo | Condición para aprobar |
|---|---|---|---|
| Crítica | Pérdida de datos, riesgo de seguridad o flujo principal detenido | Stock negativo | Ninguno abierto |
| Alta | Función principal incorrecta, sin alternativa razonable | Fecha mal calculada | Ninguno abierto |
| Media | Falla con alternativa disponible | Filtro de un listado | Hasta cinco, con alternativa documentada |
| Baja | Problema visual o de redacción | Texto cortado | Registrados para una mantención |

Nota. Elaboración propia.

La Tabla 44 define cuándo una versión puede avanzar. Cada defecto se registra en GitHub Projects con pasos para reproducirlo, severidad, responsable y versión. Una corrección crítica o alta incluye una prueba automática que reproduce el error, de modo que no reaparezca sin ser detectado. Para iniciar una etapa, la anterior debe estar aprobada, y las pruebas se suspenden si una falla impide continuar.

Tabla 45

Calendario de validación

| Semana | Actividad | Horas | Responsable |
|---|---|---|---|
| 16 | Prueba alfa | 18 | Equipo |
| 16 | Carga, estrés y seguridad | 12 | Equipo |
| 17 | Prueba beta | 18 | Equipo y empresa |
| 17 | Simulacros de recuperación | 6 | Equipo |
| 17 y 18 | Corrección de defectos | 16 | Equipo |
| 18 | Prueba de aceptación | 8 | Dueño y equipo |
| 18 | Informe de pruebas y cierre | 12 | Equipo |
| Total |  | 90 |  |

Nota. Elaboración propia. Las pruebas automáticas se realizan durante las semanas 6 a 15.

La Tabla 45 distribuye las 90 horas de validación y cierre, a razón de 30 horas por semana entre ambos integrantes. Se reservan 16 horas para corregir defectos, porque una validación sin tiempo de corrección solo documentaría fallas. El principal riesgo es que los incrementos lleguen atrasados a la semana 16; si esto ocurre, se reduce el alcance Should o Could, y se mantienen las pruebas de las reglas críticas.


## 6.9 Normas y estándares

Las normas se seleccionaron por su aporte al proyecto. Incorporar una norma significa usarla como guía para decidir o evaluar, y no implica una certificación, la cual requeriría una auditoría externa.

Tabla 46

Normas y estándares incorporados

| Norma o estándar | Uso en el proyecto | Motivo de su incorporación |
|---|---|---|
| ISO/IEC 29110-5-1-2:2025 | Guía para gestión del proyecto e implementación del software | Está dirigida a entidades de hasta 25 personas, y su escala se ajusta a un equipo de dos |
| ISO/IEC 25010:2023 | Clasificar y evaluar requisitos de calidad | Evita que la calidad quede como una apreciación |
| ISO/IEC/IEEE 29119-3:2021 | Estructura del plan, casos e informe de pruebas | Permite una documentación comparable y aplicable a un desarrollo iterativo |
| OWASP ASVS 5.0 | Lista de verificación de seguridad | Convierte la seguridad en requisitos comprobables |
| OWASP Top 10:2025 | Riesgos prioritarios en las pruebas de seguridad | Orienta el esfuerzo a las fallas web más relevantes |
| ISO/IEC 27001:2022 | Referencia para controles de acceso, respaldo e incidentes | Ordena los controles sin el costo de una certificación |
| ITIL 4 y COBIT 2019 | Servicios, cambios, incidentes y gobierno de TI | Dan estructura a la operación posterior a la entrega |
| BPMN 2.0.2 | Modelado de procesos | Notación común para validar los flujos con la empresa |
| UML 2.5.1 | Casos de uso y componentes | Notación conocida para documentar y mantener el diseño |
| WCAG 2.2, nivel AA | Contraste, etiquetas y uso con teclado en portal y tienda | Facilita el uso en tablets y por clientes externos |
| ISO/IEC 18004:2024 | Generación de los códigos QR | Asegura que cualquier lector compatible pueda leer las etiquetas |
| PEP 8 y reglas de ESLint | Estilo del código, revisado con Ruff y ESLint | Facilita la mantención por otra persona |
| Normativa chilena | Datos personales, consumidores, tributación y firma electrónica | Es obligatoria y se analizó en la factibilidad legal |

Nota. Elaboración propia. Se indica la edición vigente a noviembre de 2026.

La Tabla 46 presenta las normas según su función. ISO/IEC 29110 es la más cercana al tamaño del equipo, ya que está orientada a organizaciones muy pequeñas que desarrollan un producto con un solo equipo. ISO/IEC/IEEE 29119-3 se usa solo como modelo documental, y es compatible con el ciclo incremental del proyecto. En seguridad, ASVS se aplicará en su nivel 1, con requisitos del nivel 2 para autenticación, control de acceso y registro, porque el sistema maneja datos comerciales y personales. El Top 10 no reemplaza esa lista: solo ayuda a priorizar las pruebas. WCAG se aplica en el portal y la tienda, donde los usuarios son externos y el equipo no puede capacitarlos.

Se descartan algunas opciones. No se busca la certificación ISO/IEC 27001, porque exige implantar y auditar un sistema de gestión, una carga desproporcionada para una empresa de cuatro personas. CMMI e ISO 9001 tampoco se adoptan, ya que su valor aparece en organizaciones con varios equipos o con exigencias contractuales de certificación. PCI DSS no se incorpora como marco de desarrollo, debido a que el sistema no recibe ni guarda datos de tarjetas; aun así, se mantiene la obligación de cumplir las condiciones del contrato con Transbank.


## 6.10 Síntesis del plan

El plan combina pruebas automáticas durante la construcción con validaciones que requieren el ambiente real y a los usuarios. Cada requisito tiene una prueba, cada caso de uso un escenario y cada etapa un criterio de aprobación. Los resultados se presentarán en el informe de pruebas, y solo entonces podrá afirmarse que el sistema cumple sus requisitos.


# VII. PLAN DE IMPLEMENTACIÓN

El plan de implementación describe cómo el sistema aceptado pasará a la operación de la empresa y cómo se mantendrá después. Comprende la puesta en marcha, la disponibilidad, la continuidad y la mantención. Su enfoque responde a una condición del caso: la empresa no tiene personal de TI, por lo que cada procedimiento debe tener un responsable y una alternativa manual.


## 7.1 Puesta en marcha

La implementación será gradual y comenzará después de la aceptación. Un reemplazo simultáneo de todas las funciones obligaría a cuatro personas a cambiar sus hábitos a la vez, mientras siguen produciendo. Además, según la demanda del caso, conviene evitar septiembre y diciembre, que superan la capacidad mensual. Las mejores ventanas son febrero a marzo y junio a julio, con 980 a 1.280 y 1.040 correas mensuales, respectivamente, ya que ambas dejan margen antes de un peak.

Tabla 47

Fases de la puesta en marcha

| Semana | Fase | Actividades | Responsable | Condición para avanzar |
|---|---|---|---|---|
| 1 | Preparación | Activar el dominio talabarteriachillan.cl, la firma electrónica, OpenFactura y la validación de Webpay | Equipo y dueño | Cuentas a nombre de la empresa |
| 1 y 2 | Datos iniciales | Cargar catálogo, clientes y proveedores; contar bodega; registrar pedidos en curso | Administración y equipo | Stock del sistema igual al conteo |
| 2 | Capacitación | Sesiones por rol con los flujos de cada usuario | Equipo | Cada usuario completa su flujo |
| 3 | Flujo central | Registrar pedidos, evaluar fechas, reservar y comprar | Dueño y administración | Pedidos nuevos solo en el sistema |
| 4 | Taller | Imprimir QR y registrar avances y defectos | Operarios y dueño | Lotes activos con registro completo |
| 5 | Documentos | Emitir documentos, despachar, cobrar y abrir el portal | Administración | Primer documento aceptado por el SII |
| 6 | Tienda y cierre | Abrir la tienda y traspasar a soporte | Equipo y dueño | Acta de cierre de implementación |

Nota. Elaboración propia a partir de la secuencia del reconocimiento de la empresa.

La Tabla 47 ordena la implementación según las dependencias del negocio. El flujo central parte antes que el taller, porque un avance solo puede registrarse sobre una orden existente. La tienda queda al final porque representa la menor parte de las ventas y depende de una validación externa: Transbank revisa las evidencias de integración antes de autorizar la operación en producción. Por esa razón, el trámite se inicia en la primera semana, aunque su resultado se usa en la sexta.

Tabla 48

Distribución de las horas de implementación

| Actividad | Detalle | Horas |
|---|---|---|
| Capacitación | Dueño 6, administración 6, operarios 4 y guías de uso 4 | 20 |
| Carga de datos | Catálogo 6, clientes y proveedores 6, conteo 8 y pedidos en curso 4 | 24 |
| Puesta en marcha | Configuración de producción 8 y acompañamiento 8 | 16 |
| Total |  | 60 |

Nota. Elaboración propia. El total corresponde a la evaluación económica; su detalle es una propuesta.

La Tabla 48 detalla las horas consideradas en la evaluación económica. El conteo de bodega recibe la mayor asignación individual porque el sistema parte con el stock registrado: si el conteo es incorrecto, las fechas y las compras sugeridas también lo serán. La capacitación usa pedidos reales de la empresa y se organiza por rol, de modo que cada persona aprenda solo lo que usará. Con los operarios, se explicará que el registro entrega instrucciones claras y evita interrupciones, y que no busca controlarlos personalmente.

Cada fase puede revertirse. Si un incidente crítico no se resuelve en un día hábil, la función afectada vuelve al método anterior hasta su corrección. Por ello, las agendas y planillas se conservan durante 30 días después de la fase correspondiente. Las reglas evitan también el doble registro prolongado: desde la semana 3, un pedido nuevo existe solo en el sistema, ya que mantener dos fuentes genera diferencias y resta valor a los datos.


## 7.2 Gestión de disponibilidad

La gestión de disponibilidad asegura que la infraestructura, los procesos y las herramientas permitan cumplir lo acordado. El objetivo general es de 99 % mensual, es decir, un máximo cercano a 7,2 horas sin servicio.

Tabla 49

Objetivos y acciones de disponibilidad

| Servicio | Objetivo | Acciones | Medición |
|---|---|---|---|
| Evaluación y planificación | 99 % mensual | Base gestionada, reinicio automático y monitoreo externo | Reporte de disponibilidad |
| Registro en taller | Operación sin señal | Cola local, sincronización y segunda tablet | Registros pendientes |
| Portal de clientes | 99 % mensual | Monitoreo externo y certificado renovado | Reporte de disponibilidad |
| Tienda y pagos | 99 % mensual | Reintento controlado y transferencia como alternativa | Pagos sin confirmar |
| Documentos tributarios | Según proveedor | Cola con reintentos y estado visible | Documentos pendientes |
| Respaldos | RPO de 1 hora | Recuperación a un punto en el tiempo y copia semanal externa | Revisión diaria y restauración trimestral |

Nota. Elaboración propia a partir de los niveles de servicio definidos.

La Tabla 49 define acciones acordes con cada servicio. No se contempla un servidor redundante, porque su costo no se justifica para este volumen. La disponibilidad se apoya en tres medidas de menor costo: la política de reinicio de Docker recupera un contenedor detenido sin intervención, la base de datos gestionada delega respaldos y actualizaciones, y las alertas avisan al equipo técnico. Este diseño tiene una limitación: una caída nocturna que requiera intervención podría consumir por sí sola el margen mensual. Por ello, el acuerdo contempla atención de incidentes críticos todos los días, de 08:00 a 22:00, y se acepta el riesgo restante porque la operación del taller no ocurre de noche.

Tabla 50

Umbrales de capacidad y alertas

| Recurso | Alerta | Acción |
|---|---|---|
| Sitio web (talabarteriachillan.cl) | Sin respuesta durante más de 5 minutos | Atender como incidente crítico |
| CPU del servidor | Sobre 80 % durante 15 minutos | Revisar procesos; aumentar recursos si se repite |
| Memoria del servidor | Sobre 85 % durante 15 minutos | Revisar procesos y tareas |
| Disco | Sobre 80 % de uso | Limpiar registros o ampliar el disco |
| Certificado TLS | 14 días antes de vencer | Revisar la renovación automática |
| Tareas en cola | Más de 30 minutos sin procesar | Revisar Celery y servicios externos |

Nota. Elaboración propia. Los umbrales se ajustarán con datos de operación.

La Tabla 50 anticipa problemas antes de que los usuarios los perciban. DigitalOcean entrega métricas de CPU, memoria, disco y red sin costo adicional, junto con alertas configurables; el monitoreo externo puede realizarse con su servicio Uptime, que revisa la URL, la latencia y el certificado. El costo de este último servicio debe confirmarse al contratar. La capacidad se revisará antes de septiembre y diciembre, cuando aumentan los pedidos y el uso del sistema.


## 7.3 Gestión de continuidad

La continuidad se ocupa de interrupciones graves. Las acciones proactivas reducen su probabilidad o su efecto, mientras las reactivas permiten reanudar el servicio dentro de un RTO de 4 horas y un RPO de 1 hora.

Tabla 51

Acciones proactivas de continuidad

| Riesgo | Acción | Frecuencia | Responsable |
|---|---|---|---|
| Pérdida de datos | Recuperación a un punto en el tiempo de la base gestionada | Continua | Proveedor de nube |
| Falla de la cuenta o región | Copia cifrada en una ubicación distinta | Semanal | Equipo técnico |
| Respaldo inútil | Restauración de prueba y medición de tiempos | Trimestral | Equipo técnico |
| Caída del servidor | Lista de órdenes activas y planilla de contingencia | Diaria | Sistema y administración |
| Corte de internet | Conexión móvil en administración | Revisión mensual | Administración |
| Corte eléctrico | UPS para la red | Revisión semestral | Administración |
| Dependencia del equipo | Cuentas de la empresa, procedimientos y código entregado | Cada versión | Dueño y equipo |
| Proveedor externo detenido | Colas con reintento y alternativas manuales | Permanente | Sistema y administración |

Nota. Elaboración propia.

La Tabla 51 incluye riesgos técnicos y organizacionales. La restauración de prueba es indispensable, porque un respaldo solo es confiable después de comprobar que puede recuperarse. La lista diaria de órdenes permite seguir fabricando durante una caída. El riesgo de dependencia es particular de una empresa sin personal técnico: el dominio, la nube y los servicios externos deben quedar a nombre de la empresa, y las credenciales deben guardarse en un gestor bajo su control. Así, la empresa podría contratar a otro proveedor sin perder sus datos.

Tabla 52

Procedimiento reactivo ante una caída grave

| Paso | Acción | Responsable | Tiempo |
|---|---|---|---|
| 1. Detección | Confirmar la alerta y registrar el incidente | Equipo técnico | 15 min |
| 2. Activación | Evaluar la causa, avisar al dueño y activar la contingencia | Equipo técnico y dueño | 30 min |
| 3. Datos | Restaurar la base de datos en el último punto válido | Equipo técnico | 60 min |
| 4. Aplicación | Levantar los contenedores con la última versión estable | Equipo técnico | 30 min |
| 5. Verificación | Ejecutar pruebas de humo y revisar sincronización | Equipo técnico | 30 min |
| 6. Retorno | Avisar a los usuarios y digitar lo registrado en contingencia | Administración | 30 min |
| Total |  |  | 195 min |

Nota. Elaboración propia. Los tiempos son estimaciones que se validarán en el simulacro.

La Tabla 52 estima 3 horas y 15 minutos para el peor caso, lo que deja 45 minutos de margen respecto del RTO. Este valor deberá comprobarse en el simulacro de la semana 17. Mientras dura la interrupción, el taller sigue registrando en las tablets; administración usa la lista de órdenes y no promete fechas nuevas, porque sin el sistema no puede verificar la capacidad ni el stock. Si un cliente consulta, se informa que la respuesta llegará cuando se restablezca el servicio. Después de una pérdida de datos, se revisan los registros pendientes y se cuentan los materiales afectados. Las respuestas ante fallas de internet, Webpay u OpenFactura siguen el plan básico de continuidad del reconocimiento de la empresa.


## 7.4 Plan de mantención


### 7.4.1 Gestión de configuración

La gestión de configuración controla qué elementos componen el servicio, cuál es su versión y quién responde por ellos. Una herramienta especializada no se justifica para esta cantidad de elementos, por lo que la base de configuración será un archivo versionado en el repositorio. De esta forma, cada cambio queda con fecha y autor.

Tabla 53

Elementos de configuración

| Elemento | Datos que se controlan | Ubicación | Responsable |
|---|---|---|---|
| Código fuente | Versión y etiqueta de entrega | Repositorio GitHub | Equipo técnico |
| Imágenes de contenedores | Versión desplegada | Registro de imágenes | Equipo técnico |
| Dependencias | Versiones exactas | Archivos de bloqueo | Equipo técnico |
| Base de datos | Versión, migración aplicada y plan | DigitalOcean | Equipo técnico |
| Servidor y red | Tamaño, firewall y dominio talabarteriachillan.cl | Registro de configuración | Equipo técnico |
| Secretos | Fecha de rotación, nunca el valor | Gestor de credenciales | Dueño y equipo |
| Tablets e impresora | Serie, sistema y usuario | Registro de configuración | Administración |
| Contratos | Proveedor, plan y renovación | Registro de configuración | Dueño |
| Parámetros del negocio | Tiempos, topes, lotes y capacidad | Sistema, con bitácora | Dueño |

Nota. Elaboración propia.

La Tabla 53 incluye los elementos técnicos y también los parámetros del negocio. Estos últimos son relevantes porque una modificación en el tope de fragua o en un tiempo de proceso cambia las fechas calculadas, aunque el código no se altere. Los secretos se registran solo por su fecha de rotación, para que el inventario no exponga credenciales.


### 7.4.2 Gestión de cambios

Tabla 54

Tipos de cambio

| Tipo | Ejemplo | Aprobación | Plazo |
|---|---|---|---|
| Estándar | Actualización menor de seguridad o ajuste de un parámetro | Preautorizado | Mantención programada |
| Normal | Nueva función, cambio de regla o de integración | Comité de cambios | Revisión mensual |
| De emergencia | Corrección de un incidente crítico o una vulnerabilidad | Dueño y responsable técnico | Inmediato, con revisión posterior |

Nota. Elaboración propia a partir de la práctica de habilitación de cambios de ITIL 4.

La Tabla 54 ajusta el control al riesgo de cada cambio. El comité de cambios está compuesto por el dueño y un representante del equipo técnico, y se reúne en la revisión mensual; un comité mayor no aportaría valor en una empresa de cuatro personas. Toda solicitud indica su motivo, impacto, riesgo, pruebas y forma de reversión. Una vez aprobada, el cambio se desarrolla en una rama, pasa las pruebas automáticas, se revisa en preproducción y se despliega en la ventana de mantención. Antes de desplegar, se verifica el respaldo; después, se ejecutan las pruebas de humo. Si fallan, se vuelve a la imagen anterior. Las migraciones de base de datos deben ser compatibles con la versión previa, para que esa reversión sea posible. Durante septiembre y diciembre solo se realizan cambios de emergencia.


### 7.4.3 Gestión de incidentes

Los usuarios reportarán los incidentes mediante un formulario de soporte o por correo, y las alertas automáticas abrirán un registro. Cada ticket queda en GitHub Projects con su fecha, prioridad, descripción, responsable y solución.

Tabla 55

Ciclo de atención de incidentes

| Etapa | Acción | Responsable |
|---|---|---|
| Registro | Abrir el ticket con usuario, hora y efecto | Usuario o alerta |
| Clasificación | Asignar prioridad según el nivel de servicio | Equipo técnico |
| Diagnóstico | Revisar registros, métricas y cambios recientes | Equipo técnico |
| Resolución | Aplicar una solución o alternativa temporal | Equipo técnico |
| Comunicación | Informar el estado a la administración | Equipo técnico |
| Cierre | Confirmar con el usuario y documentar la causa | Usuario y equipo técnico |
| Análisis | Revisar los incidentes críticos o repetidos y proponer un cambio | Equipo técnico y dueño |

Nota. Elaboración propia.

La Tabla 55 separa la recuperación del servicio del análisis de su causa. Primero se restablece la operación, incluso con una solución temporal; después, los incidentes críticos o repetidos se revisan para evitar su recurrencia. Los usuarios no deben clasificar técnicamente el problema, sino describir qué intentaban hacer y cómo les afecta.

Tabla 56

Calendario de mantención

| Frecuencia | Actividad | Responsable |
|---|---|---|
| Diaria | Revisar respaldos, alertas y registros pendientes | Equipo técnico |
| Mensual | Aplicar parches, auditar dependencias y emitir el reporte de servicio | Equipo técnico |
| Trimestral | Restaurar un respaldo y revisar accesos | Equipo técnico y dueño |
| Semestral | Revisar el acuerdo de servicio y rotar credenciales | Dueño y equipo técnico |
| Anual | Renovar el dominio talabarteriachillan.cl en NIC Chile, la firma electrónica y los contratos | Dueño y administración |
| Antes de abril de 2028 | Migrar a la siguiente versión de soporte extendido de Django | Equipo técnico |

Nota. Elaboración propia.

La Tabla 56 concentra las tareas recurrentes. Las 10 horas mensuales de soporte se distribuyen de manera referencial en 4 horas de mantención, 4 de incidentes y 2 de reportes y revisión. Las revisiones diarias deben ser automáticas y generar un aviso solo si existe una anomalía, para no consumir ese tiempo. Las nuevas funciones y la migración de Django no forman parte de esta bolsa: requieren una estimación y una aprobación propias, porque su esfuerzo excede el soporte regular.


## 7.5 Gobierno de TI y prácticas de servicio

Tabla 57

Relación con COBIT 2019 e ITIL 4

| Tema | Objetivo COBIT | Práctica ITIL | Aplicación |
|---|---|---|---|
| Niveles de servicio | APO09 | Gestión de niveles de servicio | Acuerdo y reporte mensual |
| Riesgos | APO12 | Gestión de riesgos | Revisión semestral |
| Disponibilidad y capacidad | BAI04 | Disponibilidad; capacidad y rendimiento | Monitoreo y umbrales |
| Cambios | BAI06 | Habilitación de cambios | Tipos de cambio y comité |
| Configuración | BAI10 | Configuración del servicio | Registro versionado |
| Incidentes | DSS02 | Gestión de incidentes y mesa de servicio | Tickets por prioridad |
| Continuidad | DSS04 | Continuidad del servicio | Respaldos y simulacros |
| Seguridad | DSS05 | Seguridad de la información | Accesos, secretos y parches |
| Desempeño | MEA01 | Mejora continua | KPI y revisión mensual |

Nota. Elaboración propia a partir de ISACA (2019) y AXELOS (2019).

La Tabla 57 relaciona los procedimientos con ambos marcos. COBIT responde a la pregunta sobre qué debe gobernarse, mientras ITIL orienta cómo prestar el servicio. Ninguno se aplica en su totalidad, porque ambos están pensados para organizaciones con más roles; se adoptan solo los objetivos asociados a riesgos reales del caso. El gobierno se resume en una reunión mensual de 30 minutos entre el dueño y el equipo técnico. En ella se revisan indicadores, incidentes y cambios, y se deciden las prioridades. El dueño conserva las decisiones de negocio y riesgo, y el equipo técnico entrega la información y las recomendaciones necesarias para tomarlas.


## 7.6 Síntesis del plan

La implementación avanza desde los datos y el flujo central hacia el taller, los documentos y la tienda, con una vía de retorno en cada fase. Después de la entrega, el servicio se sostiene con monitoreo, respaldos comprobados, un control simple de cambios y una atención de incidentes proporcional a la empresa. El plan depende de dos condiciones: mantener el soporte contratado y dejar los activos del sistema bajo el control de la empresa.


# VIII. CONCLUSIONES

Este informe transformó la formulación en especificaciones para construir, probar y operar el sistema de Correas del Itata SpA. Las conclusiones siguientes resumen las decisiones adoptadas y distinguen lo que ya está definido de lo que aún debe comprobarse.


## 8.1 Tecnologías y factibilidades

La pila seleccionada responde a las condiciones del caso. Django concentra usuarios, permisos, datos y reglas en un monolito modular, y React se reserva para las pantallas interactivas y el trabajo sin conexión. Esta combinación evita la complejidad de separar servicios cuando el volumen no lo exige, sin renunciar a una PWA capaz de operar con una señal inestable. Las factibilidades no identificaron impedimentos: el escenario base entrega un VAN de $9,63 millones, una TIR de 59,5 % y una recuperación en 1,7 años. Sin embargo, el resultado es sensible al costo de desarrollo y a la obtención de los beneficios, ya que con un 60 % de ellos el VAN es de solo $0,02 millones.


## 8.2 Arquitectura

La arquitectura relaciona los procesos con el diseño técnico. Los modelos BPMN ubican las decisiones del negocio, los 28 casos de uso definen lo que hace cada actor, y el modelo de 34 entidades conserva la información que permite calcular fechas y seguir lotes. La decisión central consiste en distribuir la responsabilidad: el servidor toma las decisiones que requieren datos consistentes, como reservar o prometer una fecha, mientras la tablet asegura que el registro del taller no dependa de la conexión. Esta separación aborda directamente la principal restricción técnica del caso.


## 8.3 Calidad y servicio

Los indicadores se obtienen de la operación, lo que evita depender de una digitación adicional. El acuerdo de servicio fija un 99 % de disponibilidad, con RTO de 4 horas y RPO de 1 hora, metas acordes con un servidor único. El plan de pruebas asigna una verificación a cada requisito no funcional y al menos un escenario a cada caso de uso, con 23 escenarios en total. Las pruebas más exigentes se concentran en las reglas críticas, porque un error en stock, fechas o sincronización afecta directamente la promesa al cliente.


## 8.4 Implementación y operación

La implementación gradual reconoce que el mayor cambio es de hábitos y no técnico. Seis semanas en un período de baja demanda permiten cargar datos, capacitar y activar funciones en orden, con una vuelta al método anterior en cada fase. La empresa no tiene personal de TI, por lo que la operación se apoya en 10 horas mensuales de soporte, procedimientos simples y prácticas seleccionadas de ITIL 4 y COBIT 2019. Dejar los activos a nombre de la empresa reduce su dependencia del proveedor técnico.


## 8.5 Condiciones pendientes

Tabla 58

Condiciones que deben cerrarse

| Condición | Motivo | Momento |
|---|---|---|
| Medición de la línea base en el taller | Permite demostrar la mejora de los indicadores | Antes de la puesta en marcha |
| Aprobación del acuerdo de servicio | Formaliza los compromisos con la empresa | Antes de la puesta en marcha |
| Vigencia de la Ley 21.719 | Define la fecha de sus exigencias | Antes de la puesta en marcha |
| Exclusiones del derecho de retracto | Afecta las condiciones de la tienda | Antes de abrir la tienda |
| Exigencias tributarias con el contador | Confirma documentos y exportación contable | Durante la construcción |
| Cotizaciones formales | Confirman los costos estimados | Antes de contratar |
| Disponibilidad del taller y sus usuarios | Permite ejecutar la prueba beta y la aceptación | Semanas 17 y 18 |
| Resultados de las pruebas | Demuestran el cumplimiento de los requisitos | Semanas 16 a 18 |

Nota. Elaboración propia.

La Tabla 58 separa las decisiones de diseño de los hechos que aún deben confirmarse. Ninguna condición impide iniciar la construcción, pero la línea base y los resultados de las pruebas son indispensables para afirmar que el sistema mejoró la operación.


## 8.6 Conclusión general

El diseño cubre lo necesario para construir la solución y sostenerla después de su entrega. Su valor no se encuentra en digitalizar los registros, sino en permitir que una empresa pequeña prometa fechas con respaldo en su capacidad, sus materiales y su avance real, aun con una conexión inestable. La siguiente etapa debe comprobar esa propuesta con el sistema en funcionamiento y con datos medidos en la operación.


# IX. REFERENCIAS BIBLIOGRÁFICAS

Allauth. (s.f.). Multi-factor authentication. django-allauth documentation. Recuperado el 6 de noviembre de 2026, de https://docs.allauth.org/en/latest/mfa/introduction.html

Anthropic. (2026). Claude (versión de noviembre) [Modelo de lenguaje grande]. https://claude.ai/

AXELOS. (2019). ITIL foundation: ITIL 4 edition. The Stationery Office.

Brooke, J. (1996). SUS: A quick and dirty usability scale. En P. W. Jordan, B. Thomas, B. A. Weerdmeester e I. L. McClelland (Eds.), Usability evaluation in industry (pp. 189-194). Taylor & Francis.

Carey. (2024). Publican reglamento que establece exclusiones al derecho de retracto. https://www.carey.cl/api/archivo/publican-reglamento-que-establece-exclusiones-al-derecho-de-retracto?lang=es

Carey. (2026). Publican decreto que establece metas de recolección y valorización de residuos de pilas y aparatos eléctricos y electrónicos. https://www.carey.cl/publican-decreto-que-establece-metas-de-recoleccion-y-valorizacion-de-residuos-de-pilas-y-aparatos-electricos-y-electronicos

DigitalOcean. (s.f.-a). Droplet pricing. Recuperado el 6 de noviembre de 2026, de https://www.digitalocean.com/pricing/droplets

DigitalOcean. (s.f.-b). How to connect to PostgreSQL database clusters. Recuperado el 6 de noviembre de 2026, de https://docs.digitalocean.com/products/databases/postgresql/how-to/connect/

DigitalOcean. (s.f.-c). Managed PostgreSQL. Recuperado el 6 de noviembre de 2026, de https://www.digitalocean.com/products/managed-databases-postgresql

DigitalOcean. (s.f.-d). Monitoring. DigitalOcean Documentation. Recuperado el 6 de noviembre de 2026, de https://docs.digitalocean.com/products/monitoring/

DigitalOcean. (s.f.-e). Uptime. DigitalOcean Documentation. Recuperado el 6 de noviembre de 2026, de https://docs.digitalocean.com/products/uptime/

Django Software Foundation. (s.f.). Download. Django. Recuperado el 6 de noviembre de 2026, de https://www.djangoproject.com/download/

Docker Inc. (s.f.-a). Start containers automatically. Docker Docs. Recuperado el 6 de noviembre de 2026, de https://docs.docker.com/engine/containers/start-containers-automatically/

Docker Inc. (s.f.-b). What is Docker? Docker Docs. Recuperado el 6 de noviembre de 2026, de https://docs.docker.com/get-started/docker-overview/

Google. (s. f.). Google API Services User Data Policy. https://developers.google.com/terms/api-services-user-data-policy

Google. (s. f.). OAuth 2.0 Policies. https://developers.google.com/identity/protocols/oauth2/policies

Garrigues. (2026). El Senado chileno aprueba el proyecto de ley que busca postergar al 15 de octubre de 2027 la entrada en vigencia de la nueva ley de protección de datos personales. https://www.garrigues.com/es_ES/noticia/senado-chileno-aprueba-proyecto-ley-busca-postergar-15-octubre-2027-entrada-vigencia-nueva

GitHub Inc. (s.f.). Understanding GitHub Actions. GitHub Docs. Recuperado el 6 de noviembre de 2026, de https://docs.github.com/en/actions/get-started/understand-github-actions

Hypothesis Developers. (s.f.). Hypothesis documentation. Recuperado el 6 de noviembre de 2026, de https://hypothesis.readthedocs.io/en/latest/

International Organization for Standardization y International Electrotechnical Commission. (2022). Information security, cybersecurity and privacy protection—Information security management systems—Requirements (ISO/IEC 27001:2022).

International Organization for Standardization y International Electrotechnical Commission. (2023). Systems and software engineering—Systems and software quality requirements and evaluation (SQuaRE)—Product quality model (ISO/IEC 25010:2023).

International Organization for Standardization y International Electrotechnical Commission. (2024). Information technology—Automatic identification and data capture techniques—QR code bar code symbology specification (ISO/IEC 18004:2024).

International Organization for Standardization y International Electrotechnical Commission. (2025). Systems and software engineering—Lifecycle profiles for very small entities (VSEs)—Part 5-1-2: Software engineering—Basic profile—Management and engineering guide (ISO/IEC 29110-5-1-2:2025). https://www.iso.org/standard/82669.html

International Organization for Standardization, International Electrotechnical Commission e Institute of Electrical and Electronics Engineers. (2021). Software and systems engineering—Software testing—Part 3: Test documentation (ISO/IEC/IEEE 29119-3:2021). https://www.iso.org/standard/79429.html

ISACA. (2019). COBIT 2019 framework: Introduction and methodology. ISACA.

Ley 19.496. Establece normas sobre protección de los derechos de los consumidores. (7 de marzo de 1997). En Ley Chile. https://www.bcn.cl/leychile/navegar?idNorma=61438

Ley 19.628. Sobre protección de la vida privada. (28 de agosto de 1999). En Ley Chile. https://www.bcn.cl/leychile/navegar?idNorma=141599

Ley 21.719. Regula la protección y el tratamiento de los datos personales y crea la Agencia de Protección de Datos Personales. (13 de diciembre de 2024). En Ley Chile. https://www.bcn.cl/leychile/navegar?idNorma=1209272

Locust Developers. (s.f.). What is Locust? Locust documentation. Recuperado el 6 de noviembre de 2026, de https://docs.locust.io/en/stable/what-is-locust.html

Microsoft. (s.f.). Installation. Playwright for Python. Recuperado el 6 de noviembre de 2026, de https://playwright.dev/python/docs/intro

Mozilla. (s.f.). Barcode Detection API. MDN Web Docs. Recuperado el 6 de noviembre de 2026, de https://developer.mozilla.org/en-US/docs/Web/API/Barcode_Detection_API

Object Management Group. (2014). Business process model and notation (BPMN), version 2.0.2. https://www.omg.org/spec/BPMN/2.0.2/

Object Management Group. (2017). OMG Unified Modeling Language (OMG UML), version 2.5.1. https://www.omg.org/spec/UML/2.5.1/

OWASP Foundation. (2025a). Application Security Verification Standard 5.0. https://owasp.org/www-project-application-security-verification-standard/

OWASP Foundation. (2025b). OWASP Top 10:2025. https://owasp.org/www-project-top-ten/

PyCQA. (s.f.). Bandit documentation. Recuperado el 6 de noviembre de 2026, de https://bandit.readthedocs.io/en/latest/

pytest-dev. (s.f.). pytest documentation. Recuperado el 6 de noviembre de 2026, de https://docs.pytest.org/en/stable/

Sercotec. (2026). Bases Ruta Digital: Kit Digital 2026, Región del Maule. https://www.sercotec.cl/wp-content/uploads/2026/06/Bases-RUTA-DIGITAL-Kit-Digital-2026-Maule-VB°.docx

Servicio de Impuestos Internos. (2008). Resolución Exenta N.º 19. https://www.sii.cl/documentos/resoluciones/2008/reso19.doc

Sommerville, I. (2016). Software engineering (10ª ed.). Pearson.

Transbank. (s.f.). Cómo empezar. Transbank Developers. Recuperado el 6 de noviembre de 2026, de https://www.transbankdevelopers.cl/documentacion/como_empezar

typescript-eslint. (s.f.). Dependency versions. Recuperado el 6 de noviembre de 2026, de https://typescript-eslint.io/users/dependency-versions/

van Rossum, G., Warsaw, B. y Coghlan, A. (2001). PEP 8: Style guide for Python code. https://peps.python.org/pep-0008/

Vitest. (s.f.). Getting started. Recuperado el 6 de noviembre de 2026, de https://vitest.dev/guide/

World Wide Web Consortium. (2024). Web Content Accessibility Guidelines (WCAG) 2.2. https://www.w3.org/TR/WCAG22/

ZAP Dev Team. (s.f.). ZAP documentation. Recuperado el 6 de noviembre de 2026, de https://www.zaproxy.org/docs/


Winters, P. R. (1960). Forecasting sales by exponentially weighted moving averages. Management Science, 6(3), 324–342. https://doi.org/10.1287/mnsc.6.3.324

Hyndman, R. J., y Athanasopoulos, G. (2021). Forecasting: Principles and practice (3.ª ed.). OTexts. https://otexts.com/fpp3/

# X. ANEXOS

Los anexos se presentan en archivos separados, con el siguiente contenido:

- Anexo E. Evaluación económica: archivo Factibilidad_Economica_Correas_del_Itata.xlsx.
- Anexo F. Diagramas: carpeta Anexo_Diagramas, con formatos PNG, PDF y SVG.
- Anexo G. Especificación de casos de uso: archivo Anexos_Informe2_Correas_del_Itata.docx.
- Anexo H. Diccionario de datos: archivo Anexos_Informe2_Correas_del_Itata.docx.
Los anexos A a D acompañan al informe de formulación. El Anexo D declara la procedencia de los datos y el uso de inteligencia artificial como apoyo en la elaboración de los documentos (Anthropic, 2026).

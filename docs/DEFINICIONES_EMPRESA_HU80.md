# Decisiones de la empresa para completar la historia HU-80

**Proyecto:** Talabartería Chillán — Correas del Itata SpA  
**Fecha de preparación:** 11 de noviembre de 2026  
**Estado:** documento para completar; no constituye una política publicada ni una aprobación jurídica.  
**Completado por:** ____________________  
**Fecha de respuesta:** ____________________

## Para qué sirve este documento

La historia HU-80 busca que los clientes conozcan cómo se usan sus datos y puedan ejercer sus derechos, incluso cuando ingresan con Google. El sistema ya tiene controles locales, pero necesita decisiones reales de la empresa para completar su configuración y preparar la publicación.

Este documento permite reunir esas decisiones sin que tengas que conocer programación. Donde no tengas una respuesta, escribe **«por confirmar»** e indica quién puede ayudar. Los plazos y fundamentos legales deben validarse: no deben elegirse solamente por conveniencia. No incluyas contraseñas, claves de Google, datos de tarjetas ni documentos personales de clientes.

Completar este documento no autoriza automáticamente a publicar el sitio, aceptar contratos o cambiar permisos de Google. Esas acciones se revisan al final, sobre un resultado concreto.

## Contexto del proyecto y de los datos

El sitio permite conocer la empresa, navegar por el catálogo, crear una cuenta de consumidor o solicitar una cuenta mayorista y realizar encargos. Los trabajadores tienen un acceso separado. Las cuentas de clientes pueden ingresar con correo y contraseña o con Google.

**Google Sign-In** identifica al cliente mediante su identificador de Google, nombre y correo. El proyecto no solicita leer su bandeja Gmail y está configurado para no guardar tokens de acceso. El perfil persistido se limita a campos de identidad. Desconectar Google en el sitio y retirar permisos desde la cuenta Google son operaciones distintas; ninguna equivale por sí sola a eliminar todos los datos comerciales.

**Gmail SMTP** utiliza la cuenta empresarial para enviar verificaciones y avisos transaccionales. Google procesa el destinatario y contenido de esos mensajes cuando se envían. No es una autorización para leer los correos de los clientes. La nueva contraseña de aplicación fue aceptada en una prueba de autenticación; esa comprobación no envió mensajes ni demuestra por sí sola la entrega de todos los correos del sistema.

**La demo local** utiliza una base separada, artículos de prueba y pagos/documentos simulados. Con el perfil Gmail se pueden enviar correos reales. La política que se incorporó a la demo está marcada como ejemplo y no es el texto definitivo para producción.

**El marco normativo** debe revisarse antes de publicar: Ley 19.628, cambios introducidos por la Ley 21.719 y políticas de Google. La fecha de aplicación de nuevas exigencias debe comprobarse en fuentes oficiales; una propuesta de postergación no se debe tratar como una ley publicada. Este documento reúne información para esa revisión y no reemplaza el análisis jurídico.

## Qué está construido y qué sigue pendiente

| Área | Implementado localmente | Qué falta para el cierre |
|---|---|---|
| Política | Versiones publicadas, fecha, historial y protección de evidencia | Aprobar el contenido real y publicarlo en el entorno que corresponda |
| Aceptación | Guarda versión, fecha y método; no inventa aceptaciones antiguas | Revisar cuándo se necesita consentimiento y qué cambios requieren nueva información o aceptación |
| Derechos | Centro del cliente, solicitudes externas registradas por el dueño, bandeja, vencimientos y respuestas | Designar responsables, definir reglas aplicables y ejecutar el procedimiento operativo |
| Exportación | JSON de datos de cuenta, enlace temporal y de un uso, acceso por titular | Preparar entregas adicionales cuando una solicitud requiera más información |
| Cierre | Desactiva y seudonimiza la cuenta, revoca sesiones y bloquea cierre automático con pedidos pendientes | Aprobar conservación, excepciones y tratamiento de otros datos comerciales |
| Google | Desvinculación con acceso alternativo verificado, comprobación de identidad reciente y minimización del perfil | Completar la configuración pública y el procedimiento empresarial |
| Operación | Registros de proveedores, tratamientos e incidentes; limpieza de enlaces vencidos | Completar inventario, contratos, conservación, respaldos y ejercicio operativo |
| Validación | Pruebas locales y documentación técnica | Validar infraestructura productiva, controles PostgreSQL, revisión jurídica y publicación |

Las cuentas anteriores pueden tener una fecha de aceptación sin que conste la versión del texto. El sistema no atribuye una versión de manera retroactiva; ofrece revisar la vigente. La exportación de cuenta no sustituye una revisión completa de acceso o portabilidad. Cerrar una cuenta no borra automáticamente facturas, pedidos, pagos ni toda la evidencia.

## 1 Identificación y contacto del responsable

**Contexto.** La política debe explicar quién responde por el tratamiento. El nombre comercial del sitio puede ser distinto de la persona jurídica responsable. Una identificación incompleta dificulta que el cliente sepa a quién dirigirse.

**Información actual para confirmar:** nombre comercial Talabartería Chillán; razón social Correas del Itata SpA; dominio talabarteriachillan.cl; correo talabarteria.chillan87@gmail.com. Estos datos provienen del proyecto y deben confirmarse antes de usarlos como identificación definitiva.

**Completa:**

- ¿La razón social responsable es Correas del Itata SpA? ____________________
- Identificación tributaria y domicilio de contacto que deben publicarse, previa revisión: ____________________
- Persona o cargo que toma decisiones sobre estos datos: ____________________
- Correo oficial para solicitudes de privacidad: ____________________
- Canal alternativo si ese correo no está disponible: ____________________

**Efecto en el sistema:** completar la política, enlaces de contacto y procedimiento de atención. La persona que coordina estas tareas no debe presentarse como un delegado legal obligatorio sin revisar si corresponde.

## 2 Finalidades y datos realmente necesarios

**Contexto.** No basta con decir «para mejorar el servicio». Se necesita saber qué operación utiliza cada dato y por qué. Crear una cuenta, entregar un pedido, emitir un documento y enviar publicidad son finalidades distintas. La aceptación general de una política no reemplaza el fundamento que necesita cada tratamiento.

**Completa o corrige esta tabla:**

| Operación | Datos previstos en el proyecto | ¿Se utilizará? ¿Para qué exactamente? | ¿Qué dato puede omitirse? |
|---|---|---|---|
| Cuenta de cliente | Nombre, correo e información de acceso | ____________________ | ____________________ |
| Ingreso Google | Identificador, nombre y correo de Google | ____________________ | ____________________ |
| Entrega de compra | Contacto y datos de entrega | ____________________ | ____________________ |
| Cuenta mayorista | Datos de empresa, contacto y antecedentes necesarios para aprobación | ____________________ | ____________________ |
| Documentos y pagos | Datos comerciales y tributarios; referencia del pago | ____________________ | ____________________ |
| Avisos transaccionales | Destinatario y contenido del aviso | ____________________ | ____________________ |
| Soporte y derechos | Solicitud, contacto, verificación y respuesta | ____________________ | ____________________ |
| Seguridad | Eventos de acceso y referencias de acciones | ____________________ | ____________________ |

**Define además:**

- ¿Se enviarán promociones? Sí / No / Por confirmar: ____________________
- Si habrá promociones, ¿por qué canal y cómo podrá retirarse esa autorización? ____________________
- ¿Se incorporarán analítica, publicidad, seguimiento o cookies adicionales a las necesarias para operar? ____________________
- ¿El servicio se dirigirá a menores o se prevé aceptar cuentas de menores? ____________________

**Revisión necesaria:** el profesional deberá identificar el fundamento aplicable por finalidad y revisar el tratamiento de menores si corresponde. No se ha construido una campaña de marketing ni se debe activar usando la aceptación de privacidad como permiso general.

## 3 Quién atiende las solicitudes y cómo

**Contexto.** El cliente puede presentar solicitudes desde «Mis datos y derechos». Quien no logra ingresar puede usar el canal alternativo y el dueño registra la solicitud externa. Una coincidencia de correo no demuestra por sí sola que alguien pueda recibir datos de una cuenta.

**Completa:**

- Responsable principal de revisar la bandeja: ____________________
- Reemplazante en vacaciones o ausencia: ____________________
- Frecuencia de revisión de solicitudes y correos: ____________________
- Quién verificará identidad y representación cuando sea necesario: ____________________
- Cómo se resolverán los casos de personas que perdieron su cuenta o representan a otra persona: ____________________
- Medio seguro para entregar información que no pueda consultarse en el centro: ____________________
- Quién revisará el fundamento de una respuesta negativa o parcial: ____________________

**Para validar jurídicamente:** plazo aplicable, cómo se cuenta, posibles extensiones, información necesaria para responder y forma de documentar excepciones. El sistema permite definir vencimiento por solicitud; no se ha inventado un plazo legal. Un parámetro general positivo cuenta días corridos y no sirve automáticamente para reglas que requieran otro cómputo.

**Efecto en el sistema:** completar responsables y vencimientos, establecer el seguimiento y preparar las respuestas. Registrar «resuelta» no realiza por sí solo la rectificación o eliminación: esas operaciones deben ejecutarse y comprobarse antes de responder.

## 4 Conservación y eliminación de datos

**Contexto.** No todos los datos se conservan por el mismo tiempo. Algunos dejan de ser necesarios al cerrar la cuenta; otros deben mantenerse por obligaciones, pedidos pendientes o controversias. La limpieza automática general está pendiente de reglas aprobadas. Solo se automatizó la retirada de enlaces de exportación vencidos.

**Completa con apoyo jurídico y contable:**

| Categoría | ¿Desde cuándo se cuenta el plazo? | Plazo y fundamento por validar | Excepciones | Acción al vencer |
|---|---|---|---|---|
| Cuenta e identidad Google | ____________________ | ____________________ | ____________________ | ____________________ |
| Datos de entrega guardados | ____________________ | ____________________ | ____________________ | ____________________ |
| Solicitud mayorista aprobada o rechazada | ____________________ | ____________________ | ____________________ | ____________________ |
| Pedidos, pagos y documentos tributarios | ____________________ | ____________________ | ____________________ | ____________________ |
| Correos enviados y soporte | ____________________ | ____________________ | ____________________ | ____________________ |
| Registros de seguridad y bitácora | ____________________ | ____________________ | ____________________ | ____________________ |
| Aceptaciones y solicitudes de derechos | ____________________ | ____________________ | ____________________ | ____________________ |
| Evidencia y huellas de cuentas cerradas | ____________________ | ____________________ | ____________________ | ____________________ |
| Respaldos | ____________________ | ____________________ | ____________________ | ____________________ |

**Define:** quién aprueba la limpieza, quién la ejecuta y qué evidencia mínima se guardará: ____________________

**Efecto en el sistema:** convertir reglas aprobadas en tareas de limpieza comprobables. No se eliminarán pedidos, documentos o pagos por una decisión general de «borrar todo». Las huellas HMAC de correo e identidades Google son datos seudonimizados para impedir reaperturas automáticas; también necesitan una regla de conservación.

## 5 Cierre de cuenta y desconexión de Google

**Contexto.** Actualmente, el cierre automático exige confirmar identidad y que no existan pedidos pendientes. Desactiva la cuenta y retira los accesos; no elimina todos los antecedentes comerciales. Para desconectar Google y mantener la cuenta, el cliente necesita una contraseña y un correo verificado.

**Completa:**

- ¿Quién resolverá un cierre con pedidos, devoluciones, pagos o controversias pendientes? ____________________
- ¿Cómo se informará al cliente qué datos se conservarán y por qué? ____________________
- ¿Quién atenderá una petición posterior de volver a registrarse tras un cierre? ____________________
- ¿Qué validación y evidencia se exigirán para una reapertura excepcional, si se decide ofrecerla? ____________________

**Efecto en el sistema:** completar el procedimiento de excepción. El código actual no permite reactivar una cuenta cerrada desde la administración habitual ni reabrirla automáticamente mediante el mismo correo o identidad Google.

## 6 Proveedores y transferencias

**Contexto.** La política debe reflejar los servicios realmente utilizados. No basta con mencionar Google: deben revisarse también hosting, respaldos, pagos, documentos y despacho. El país y las garantías deben comprobarse con la configuración y los contratos; no se deben deducir del nombre del proveedor.

**Completa una fila por servicio:**

| Servicio | Proveedor y cuenta contratante | Datos que recibe | Países o regiones confirmados | Contrato o condiciones disponibles | Pendientes |
|---|---|---|---|---|---|
| Google Sign-In | ____________________ | Identidad de cuenta | ____________________ | ____________________ | ____________________ |
| Envío Gmail | ____________________ | Destinatario y contenido de mensajes | ____________________ | ____________________ | ____________________ |
| Hosting y base | ____________________ | ____________________ | ____________________ | ____________________ | ____________________ |
| Respaldos | ____________________ | ____________________ | ____________________ | ____________________ | ____________________ |
| Pago | ____________________ | ____________________ | ____________________ | ____________________ | ____________________ |
| Documentos tributarios | ____________________ | ____________________ | ____________________ | ____________________ | ____________________ |
| Despacho | ____________________ | ____________________ | ____________________ | ____________________ | ____________________ |

**Revisión necesaria:** papel de cada proveedor, obligaciones contractuales, acceso a los datos y condiciones de transferencias internacionales cuando correspondan.

**Efecto en el sistema:** completar el inventario, reducir información enviada y ajustar la política. Si un servicio continúa simulado, debe quedar indicado como tal, separado de la configuración prevista para producción.

## 7 Seguridad, respaldos e incidentes

**Contexto.** El proyecto tiene permisos, sesiones y controles de privacidad, pero la protección también depende del equipo y del servidor donde se publique. La prueba local no acredita cifrado de discos, protección de respaldos o capacidad de respuesta de la empresa.

**Completa:**

- Quién administrará servidor, base, secretos y cuentas de proveedores: ____________________
- Quién tendrá acceso a datos personales y para qué tarea: ____________________
- Ubicación y protección de los respaldos: ____________________
- Persona autorizada para restaurarlos: ____________________
- Dónde se mantendrá el registro protegido de cierres y supresiones posteriores a cada respaldo: ____________________
- Cómo se evitará que una restauración reactive cuentas o datos que debían permanecer restringidos: ____________________
- Responsable y reemplazante para incidentes de seguridad: ____________________
- Canal de aviso urgente al detectar un incidente: ____________________
- Quién evaluará el riesgo y, con asesoría, decidirá si corresponden notificaciones: ____________________
- Quién aprobará y realizará esas comunicaciones: ____________________
- Fecha prevista para practicar un simulacro y una restauración controlada: ____________________

**Efecto en el sistema y operación:** completar registros operativos y comprobar el procedimiento. Un simulacro debe identificarse como ejercicio; no debe presentarse como una filtración real ni generar comunicaciones externas sin autorización.

## 8 Revisión jurídica y aprobación de la política

**Contexto.** El software aporta evidencia y controles, pero no puede confirmar por sí solo todos los fundamentos legales, contratos o excepciones. La política de prueba no debe publicarse como un texto definitivo.

**Completa:**

- Persona o entidad que revisará los aspectos jurídicos: ____________________
- Persona que aportará los antecedentes contables y tributarios: ____________________
- Documentos e información que se les entregarán: ____________________
- Fecha prevista de revisión: ____________________
- Responsable empresarial que aprobará el texto final: ____________________
- Forma de dejar constancia de aprobación y observaciones: ____________________

**El resultado que se necesita:** texto aprobado, fundamentos por tratamiento, derechos y plazos aplicables, reglas de conservación, revisión de proveedores/transferencias y lista de observaciones pendientes. Debe constar la fecha de la revisión normativa.

## 9 Apertura del servicio y acciones finales

**Contexto.** OAuth permanece en modo de prueba. La política definitiva deberá estar disponible públicamente e incorporarse a la configuración de Google antes de abrir el servicio a clientes reales. Las comprobaciones de Google que correspondan no se sustituyen por la aprobación interna de la empresa.

**Completa:**

- Entorno y dominio donde se publicará: ____________________
- Responsable de las cuentas Google, dominio y hosting: ____________________
- Grupo autorizado para la primera prueba con clientes: ____________________
- Responsable de revisar los resultados antes de abrir a más personas: ____________________
- ¿Quién autoriza el despliegue final? ____________________
- ¿Qué debe ocurrir para suspender o revertir la apertura? ____________________

**Para el final:** publicar la versión aprobada, comprobar su enlace, completar Google, verificar el entorno real, registrar evidencias y autorizar el despliegue. Completar este formulario no ejecuta esas acciones.

## Hoja de seguimiento

| Entregable | Responsable | Fecha prevista | Estado o referencia de evidencia |
|---|---|---|---|
| Identificación y contactos confirmados | ____________________ | ____________________ | ____________________ |
| Finalidades, datos y fundamentos revisados | ____________________ | ____________________ | ____________________ |
| Atención de derechos y plazos definidos | ____________________ | ____________________ | ____________________ |
| Conservación y excepciones aprobadas | ____________________ | ____________________ | ____________________ |
| Proveedores y transferencias revisados | ____________________ | ____________________ | ____________________ |
| Seguridad, respaldos y simulacro comprobados | ____________________ | ____________________ | ____________________ |
| Política definitiva aprobada | ____________________ | ____________________ | ____________________ |
| Configuración pública Google verificada | ____________________ | ____________________ | ____________________ |
| Pruebas, informe y autorización de publicación | ____________________ | ____________________ | ____________________ |

## Qué se hará con tus respuestas

Se contrastarán con el inventario y el código, se completará la política y se configurarán únicamente las reglas aprobadas. Cuando una respuesta requiera un cambio de software, se implementará y probará localmente. Los vacíos se mantendrán identificados y se actualizarán la bitácora y la matriz de la historia. La sincronización y revisión visual del informe Word también deberán cerrarse antes de la entrega documental final.

La HU-80 podrá evaluarse para cierre cuando existan controles probados, procedimientos aplicables y evidencia de las decisiones empresariales y revisiones pendientes. No basta con completar casillas, publicar un texto o aprobar las pruebas automáticas.

## Documentos de apoyo del proyecto

- `docs/requisitos/historias.md`: HU-80 y CA-80.1 a CA-80.8.
- `docs/PRIVACIDAD_HU80.md`: funcionamiento, matriz de implementación, procedimientos y límites actuales.
- `docs/BITACORA_DESARROLLO.md`: plan y avance de construcción.
- `docs/fuentes/informe2_desarrollo.md`: sección 4.2.5 y avance técnico.

Los enlaces normativos y políticas oficiales se mantienen en `docs/PRIVACIDAD_HU80.md` para su comprobación durante la revisión jurídica.

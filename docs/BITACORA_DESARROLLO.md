# Bitácora de desarrollo

## 2026-11-09 — I1, fase 0 (base técnica)

**Qué se hizo**

- Entorno: `backend/.venv` creado con `uv sync` (Python 3.13.15, uv 0.13.7). Todas las versiones instaladas coinciden con `03_LIBRERIAS.md`. Frontend con `npm install` (Node 26.12.1), con `package-lock.json` y las versiones de la plantilla.
- Estructura de `01_DISENO.md` §4: `backend/config` (settings base, dev, test y prod; urls; celery; wsgi), `backend/motores/` (vacío), las 13 apps de `backend/apps/` y `backend/tests/`.
- `cuentas.Usuario` propio desde la primera migración: correo como identificador, `nombre`, `rol` (5 roles) y `cliente`, con una restricción que exige cliente al rol `cliente_empresa`. Argon2, allauth solo por correo y sin registro abierto, límite de intentos, TOTP y códigos de recuperación.
- Middleware que exige TOTP a dueño y administración. La sesión dura 8 h, y 12 h para el operario; esto se aplica también en el formulario de ingreso, porque allauth fija la expiración después de la señal.
- `Bitacora` inmutable (no admite update ni delete, ni desde el admin) y su servicio `cuentas.services.registrar()`.
- Permisos con `rules`: `administrar_usuarios`, `ver_bitacora` y `ver_costos`, según la matriz de §2.
- `ventas.Cliente` con datos tributarios (HU-07) y validación de RUT (módulo 11).
- `/salud/` con la base de datos y Redis; responde 503 si alguno falla.
- `cargar_caso` idempotente: 4 usuarios y 10 clientes. Las cuentas quedan sin clave, salvo que exista `CLAVE_DEMO` en `.env`.
- Frontend (agente de diseño): Vite 8 multientrada, Tailwind 4, tokens de la paleta "vaqueta, curtido y bronce" en `frontend/src/comun/tokens.css`, isla React del evaluador vacía y `base.html` con navegación según el rol y nonce de CSP.
- Infraestructura (agente de infraestructura): `infra/docker-compose.yml`, `backend.Dockerfile`, `compose.prod.yml`, nginx, CI de GitHub Actions, pre-commit, `.gitignore`, `.editorconfig` y `.dockerignore`.

**Revisión independiente (agente revisor) y correcciones**

- Crítico, corregido: el ingreso del admin permitía saltar el TOTP. Ahora `admin.site.login` pasa por allauth (`secure_admin_login`), y hay una prueba negativa.
- Corregidos además:
  - Las pruebas ya no leen el `.env` local.
  - El healthcheck de producción ya no cae en DisallowedHost ni en la redirección https.
  - El build de producción ahora escanea las plantillas para Tailwind.
  - El RUT se normaliza antes de validar la unicidad, y `0-0` es inválido.
  - La API sin MFA responde 403 en JSON.
  - El esquema OpenAPI queda solo para staff.
  - `cargar_caso` exige DEBUG o `--forzar` y lee la clave solo desde el entorno.
  - `registrar()` rechaza los textos largos en vez de recortarlos.
  - Nginx ya no duplica las cabeceras que emite Django.
  - La CI ahora ejecuta `makemigrations --check`, `check --deploy` y la cobertura del 90 % en motores y servicios.
- Quedan pendientes:
  - `/salud/` aún no revisa la cola de Celery: se hará cuando exista la primera tarea.
  - La protección de la bitácora a nivel de PostgreSQL (trigger o REVOKE): se hará con Docker.
  - Registrar en la bitácora los cambios de usuarios hechos en el admin: va con HU-54.
  - La revocación de sesiones.

**Pruebas**

- Backend: 55 pruebas, 99 % de cobertura general y 100 % en los servicios. Cubren CA-22 (usuario desactivado), la matriz de permisos y la negación del acceso, MFA, la bitácora inmutable, la salud, la carga y el RUT con Hypothesis.
- Ruff, ruff format, mypy, `manage.py check` y Bandit pasan.
- Frontend: ESLint, tsc, Vitest (4) y el build pasan.
- La app se ejecutó con `runserver`: la pantalla de ingreso y el inicio del operario se ven a 800 × 1280, la isla React se monta y la consola no muestra errores de CSP.

**Pendientes**

- pip-audit: PYSEC-2026-1605 en marshmallow, que llega a través de transbank-sdk (decisión abierta en `06_DECISIONES.md`).
- npm audit: 12 hallazgos moderados y 2 bajos, solo en herramientas de desarrollo (eslint y workbox-build).
- `git init` y el repositorio en GitHub, para que corran la CI y pre-commit.
- No se probó en una tablet real ni en un navegador de teléfono.
- Siguiente: HU-01 (pedido de cualquier canal con número correlativo común), y luego el catálogo (HU-06 y HU-08).

## 2026-11-09 — Docker instalado y entorno completo verificado

- Docker Desktop 4.98.0 (motor 29.9.2 y Compose v5.6.1) instalado por el usuario, con WSL 2.
- Primera construcción de `infra/backend.Dockerfile` (etapa dev): sin errores. Los paquetes de sistema de WeasyPrint existen en la imagen base.
- `docker compose -f infra/docker-compose.yml up -d`: postgres y redis sanos; web, worker (Celery listo), beat y vite (Vite 8.3.7) en marcha.
- Migraciones y `cargar_caso` aplicados en PostgreSQL 17 dentro del contenedor.
- `/salud/` responde 200, con la base de datos y Redis en `true`.
- La pantalla de ingreso se sirve desde el contenedor, sin errores en la consola.
- Las 55 pruebas pasan contra PostgreSQL 17, con 99 % de cobertura.
- El `.env` local apunta a PostgreSQL y Redis en `localhost` (puertos 5432 y 6379).
- Pendientes:
  - La etapa `prod` del Dockerfile y `compose.prod.yml` no se han construido.
  - Las pruebas de concurrencia (CA-05 y RNF-06) llegan con I2.

## 2026-11-09 — HU-01 Registrar un pedido de cualquier canal (y HU-06 parcial)

**Qué se hizo**
- Catálogo:
  - `Producto`, `Variante` (única por producto, color y largo) y `PrecioCliente`.
  - Unicidad del precio general y del especial con restricciones parciales, válidas también en SQLite.
  - Validación de que el canal del precio corresponda al tipo de cliente.
  - `precio_vigente()`: el especial del cliente tiene prioridad sobre el general del canal y no se toman vigencias futuras.
- Ventas:
  - `Pedido`, `LineaPedido` y `Correlativo` (D-13).
  - `Pedido.objects.for_user()`: dueño y administración ven todos los pedidos; los clientes, solo los suyos.
  - Los pedidos no se borran.
- `registrar_pedido()`:
  - Número común asignado con bloqueo de fila (RN-01) e idempotencia por `clave_operacion` (RN-06).
  - Mínimo de 50 correas para empresas (RN-08) y variantes activas.
  - Precio vigente conservado en la línea (HU-06).
  - Precio manual mayor que cero, con motivo obligatorio cuando difiere del vigente.
  - Bitácora: `registrar_pedido` y `precio_manual`.
- Permisos con `rules`: `ventas.registrar_pedido`, `ventas.ver_bandeja` y `ventas.ver_pedido` (por objeto).
- Pantallas, con plantillas del agente de diseño:
  - Bandeja común con filtros por canal, estado y búsqueda, más paginación.
  - Registro con formset de líneas y motivo del precio manual.
  - Detalle con totales en CLP.
  - El enlace "Pedidos" de la navegación ya funciona.
- Formatos de Chile (`config/formatos/es_CL`): "$15.588.000" y fechas d-m-Y.
- `cargar_caso` ahora carga 4 productos, 48 variantes, 8 precios (el de persona, sin IVA) y los 6 pedidos de la Tabla B.11 como confirmados (D-15). Los largos se reparten con la mezcla 15/35/30/20 %.

**Pruebas**
- 105 pruebas en PostgreSQL 17 (103 y 2 omitidas en SQLite). Cobertura: 99 % general y 99 % en los servicios.
- CA-01 automatizado: los pedidos presencial y de portal reciben números distintos en la misma bandeja.
- Concurrencia en PostgreSQL:
  - 10 registros simultáneos reciben los números 1 a 10, sin repetir ni saltar.
  - 8 envíos simultáneos con la misma clave crean 1 solo pedido.
- Ruff, mypy, Bandit, `makemigrations --check`, ESLint, Prettier y el build pasan. Las migraciones son reversibles (verificado por el revisor).
- Revisión en el navegador, en Docker:
  - Bandeja a 800 × 1280 y a 375 px, sin scroll horizontal.
  - Registro real del pedido N° 7 (CL-03, WhatsApp, 60 correas a $10.000) con su detalle.
  - Sin errores en la consola.

**Revisión independiente**
- Sin hallazgos críticos.
- Corregido:
  - El precio manual ahora exige motivo y queda en la bitácora; no acepta $0.
  - Las restricciones de unicidad de precios funcionan en ambos motores.
  - `cargar_caso` usa `precio_vigente` y el correlativo del servicio.
  - Se agregó la prueba de concurrencia con la misma clave.
  - Los textos quedaron en tuteo.

**Pendientes**
- HU-06: completada después (ver la entrada siguiente).
- HU-02 (portal): CA-01 "desde el portal" hoy se prueba con canal=portal desde la administración.
- CA-09 con un pedido real de otro cliente: llega con HU-04.
- El pedido de prueba N° 7 quedó en la base de desarrollo de Docker; se borra con `docker compose down -v` y una nueva carga.

## 2026-11-09 — HU-06 Manejar precios por cliente y canal (completa)

**Qué se hizo**
- Pantalla `/precios/` para dueño y administración:
  - precio vigente por producto y canal (empresa neto; persona neto y con IVA), con aviso "Sin precio vigente" cuando falta;
  - precios programados y precios especiales vigentes por cliente;
  - historial filtrable con quién registró cada precio y su motivo, incluidos los anulados.
- `/precios/nuevo/`: registra un precio nuevo con vigencia desde hoy o futura, motivo obligatorio e idempotencia por clave. Si la misma clave llega con otros datos, la rechaza. El monto puede ingresarse neto o con IVA.
- `/precios/<id>/anular/`: anula con motivo un precio que aún no se aplica (futuro, o de hoy sin pedidos desde su registro). Si el precio ya no puede anularse, la pantalla lo explica y ofrece registrar uno nuevo.
- Bitácora `registrar_precio` y `anular_precio`. Guarda el motivo, el precio anterior y el nuevo en formato chileno, y anota si se ingresó con IVA.
- Protecciones en la base de datos:
  - precio mayor que cero;
  - unicidad parcial que excluye los anulados;
  - prohibido borrar precios, también en masa.
  - Además, el admin de Django queda en solo lectura para precios (D-16).
- Plantillas del agente de diseño. Agrega el enlace "Precios" en la navegación interna.

**Pruebas**
- 149 pruebas en PostgreSQL 17 y 145 en SQLite (4 omitidas, que necesitan bloqueo real). Cobertura: 99 % general y 99 % en los servicios.
- Concurrencia en PostgreSQL:
  - dos precios del mismo día a la vez: solo se guarda uno;
  - cuatro anulaciones simultáneas: una sola entrada en la bitácora.
- Criterio de HU-06 automatizado: un pedido conserva su precio después de un alza, y el pedido siguiente toma el precio nuevo.
- Navegador (Docker, 800 × 1280):
  - la página de precios muestra "$13.000 con IVA" exacto desde el neto guardado;
  - se registró un precio programado de prueba (C4-L a $10.500 desde el 01-12-2026) y luego se anuló.

**Revisión independiente**
- Sin hallazgos críticos.
- Corregido el alto: un precio de hoy mal digitado ahora se puede anular si no se ha usado.
- Corregidos también los medios y bajos: documentación, pruebas de concurrencia, clave reutilizada, formato de la bitácora, CHECK de precio mayor que cero, borrado masivo, POST de roles externos y aviso de precio ya anulado.

**Pendientes**
- `resumen_precios` lee todo el historial de precios activos. Hoy son pocos (4 productos), pero conviene limitarlo con una subconsulta cuando el historial crezca.
- Si hay un precio anulado y otro activo del mismo día, la migración 0003 no puede revertirse sin limpiar antes esos datos.
- En la base de desarrollo quedaron el precio de prueba anulado (C4-L, $10.500) y el pedido N° 7.

## 2026-11-09 — HU-02 Solicitar un pedido en el portal

**Qué se hizo**
- `ventas.services`:
  - Núcleo común `_crear_pedido` (correlativo, idempotencia, reglas, precio vigente y bitácora), que usan `registrar_pedido` (HU-01) y la nueva `solicitar_pedido_portal` (HU-02).
  - En el portal el servidor fija el cliente y el canal `portal`, rechaza cualquier precio enviado y valida la fecha preferida (desde hoy hasta un año, D-17).
  - Una clave de operación de otro cliente se rechaza sin revelar su pedido.
- `catalogo.services.precios_vigentes()`: resuelve los precios de todos los productos en una sola consulta (antes había una por línea). `precio_vigente` la usa.
- Permiso `ventas.solicitar_pedido`: solo un `cliente_empresa` activo vinculado a un cliente de tipo empresa.
- Portal (`/portal/solicitar/` y `/portal/solicitudes/<n>/`), con plantillas del agente de diseño:
  - inicio del cliente con "Solicitar un pedido";
  - formulario sin precios y con aviso de que nada queda confirmado;
  - confirmación con "Fecha de entrega: Por confirmar".
  - Los clientes no ven la navegación interna. La isla del evaluador ahora solo se carga para dueño y administración.
- El selector del portal solo ofrece variantes activas con precio vigente para ese cliente. Los mensajes van en tuteo y nunca muestran ids internos.
- Bitácora: `solicitar_pedido`.

**Pruebas**
- 185 pruebas en PostgreSQL 17 y 180 en SQLite (5 omitidas, que necesitan bloqueo real).
- CA-01 con el portal real: un pedido presencial y uno del portal reciben números consecutivos y distintos y aparecen en la misma bandeja.
- Pruebas negativas:
  - dueño, administración, operario y consumidor no solicitan en el portal;
  - un cliente_empresa vinculado a un consumidor tampoco;
  - un usuario desactivado tampoco;
  - una solicitud ajena responde 404.
- Inyecciones en el POST: un precio inyectado se ignora y el cliente y el canal los fija el servidor.
- Concurrencia en PostgreSQL: 6 envíos simultáneos del mismo formulario crean 1 sola solicitud.
- Consultas: el envío hace las mismas consultas con 1 línea o con 10. La confirmación hace 8 consultas o menos.
- Navegador (Docker):
  - Se envió la solicitud N° 8 de CL-04 (60 correas C3-L miel), que quedó "Pendiente de revisión" con la fecha de entrega "Por confirmar" y sin precios.
  - Sin scroll horizontal a 800 px ni a 375 px.

**Revisión independiente**
- Sin hallazgos críticos ni altos.
- Corregidos:
  - el mensaje interno de "sin precio vigente";
  - el N+1 de precios;
  - los mensajes de Django en usted y con ids;
  - los enlaces sin permiso;
  - la fecha sin tope.
- Se agregaron las pruebas de concurrencia, de consultas y del selector.

**Pendientes**
- HU-04: según CU-02, el intento de abrir un pedido ajeno "queda registrado". Hoy responde 404 y no deja rastro. Se hará con la pantalla "Mis pedidos".
- HU-03: el paso 3 de CU-01 (revisar el carro y ver la fecha estimada).
- En la base de desarrollo quedaron la solicitud N° 8 y la cuenta de prueba `comprador.prueba@cl04.test`, ya desactivada.

## 2026-11-09 — HU-03 Armar un pedido en un carro y ver una fecha estimada

**Qué se hizo**
- Decisión del usuario: calcular la fecha estimada con el motor de capacidad de §1, adelantado desde I3 (D-18).
- `motores/capacidad.py`, en Python puro y con las pruebas escritas primero:
  - capacidad por persona y día;
  - reserva de consumidores (RN-09);
  - feriados y excepciones (gana la más restrictiva);
  - preparación en la primera estación de cada persona;
  - secuencia entre personas según el orden de sus estaciones.
- Planificación:
  - `Estacion`, `TiempoEstandar`, `Calendario` y `ParametrosPlanificacion` (fila única, creada en una migración), con el admin en solo lectura hasta las pantallas de HU-21 y HU-22;
  - servicio `estimar_para_carro`: lee los tiempos vigentes, exige un tiempo para cada estación activa, carga la cola comprometida y los feriados de 4 años, y no persiste nada.
- `cargar_caso`: 8 estaciones con sus responsables, 32 tiempos estándar y los parámetros del caso.
- Portal:
  - carro en la sesión del servidor: agregar (suma si la variante ya está), cambiar la cantidad (0 la quita), quitar y enviar;
  - se descartan las variantes que dejan de ofrecerse;
  - hasta 30 productos y 10.000 correas por producto;
  - el carro se vacía solo tras un envío nuevo.

  Reemplaza el formulario de filas de HU-02 y reutiliza `solicitar_pedido_portal`.
- Plantilla del carro, del agente de diseño:
  - fecha estimada destacada y marcada como estimación, sin el color de lo confirmado;
  - aviso de las correas que faltan para el mínimo;
  - botón de envío deshabilitado con su motivo;
  - sin precios ni la persona que limita la fecha.

**Pruebas**
- Calibración de §1: 1.589,68 correas al mes, a 0,83 % de 1.603.
- Caso de referencia calculado a mano (50 C4-L sin cola desde el lunes 9-nov): Luis termina el martes, Daniela el miércoles y Rodrigo el jueves; se despacha el viernes 13.
- Propiedades con Hypothesis. La fecha nunca se adelanta cuando:
  - crece la cola, crece el pedido, hay un feriado o aumenta la reserva de consumidores.

  Además:
  - la entrega cae en día hábil;
  - el pedido pasa por las tres personas antes del despacho;
  - el cálculo es determinista.
- 236 pruebas en PostgreSQL 17 y 231 en SQLite (5 omitidas). Cobertura: 96 % en `motores/capacidad.py` y en el servicio de planificación (meta 90 %).
- Rendimiento (revisor): 12 consultas con 10 o 24 ítems; unos 5 ms por estimación con una cola de 30 pedidos (RNF-03 pide 3 s o menos).
- Navegador, en Docker:
  - carro de 40 + 20 correas con su fecha estimada;
  - envío de la solicitud N° 9 con la fecha preferida 27-11-2026;
  - con la cola del caso (530 correas), 50 C4-L se estiman para el 27-11 (14 días hábiles).

**Revisión independiente**
- Sin hallazgos críticos.
- Corregido el alto: el motor trataba a las tres personas como si trabajaran en paralelo, y la fecha salía unos 2 días optimista.
- Corregidos también los medios y bajos:
  - `evaluado` ahora ocupa cola;
  - un producto con tiempos incompletos no se estima;
  - la preparación va en la primera estación;
  - feriados de 4 años;
  - el cupo de la semana lo fija su lunes;
  - gana la excepción más restrictiva;
  - un reintento no vacía el carro;
  - parámetros creados en la migración;
  - un pedido demasiado grande tiene su propio mensaje.

**Pendientes**
- I3: el motor de promesa (lotes, secado RN-11, materiales y tope de fragua) reemplazará esta estimación.
- HU-21 y HU-22: pantallas de parámetros, estaciones, tiempos y calendario con bitácora. Hoy solo se cargan con `cargar_caso` y se ven en el admin.
- En la base de desarrollo quedaron las solicitudes N° 8 y N° 9 de la cuenta de prueba `comprador.prueba@cl04.test` (desactivada).

## 2026-11-09 — HU-04 Ver el estado de mis pedidos

**Qué se hizo**
- Permiso `ventas.ver_mis_pedidos`: solo para un `cliente_empresa` activo vinculado a un cliente de tipo empresa.
- `/portal/pedidos/` ("Mis pedidos"):
  - todos los pedidos de la empresa, de cualquier canal, incluidos los que registra la administración por teléfono o WhatsApp;
  - número, estado, fecha y correas;
  - 20 por página y un número fijo de consultas.
- Detalle `/portal/solicitudes/<n>/`:
  - estado y fecha en lenguaje de cliente;
  - correas pedidas, entregadas y pendientes;
  - plazo de la propuesta solo mientras esté vigente.
- `portal/estados.py`: los 10 estados internos traducidos a textos para el cliente (D-19).
- CU-02 y CA-09:
  - un pedido ajeno responde 404, igual que uno inexistente: mismo código, cuerpo y cabeceras;
  - el intento queda como `acceso_denegado` en la bitácora, con deduplicación y tope por hora.
- Páginas 404 y 403 propias, en español.
- Plantillas del agente de diseño:
  - lista con filas que se abren al tocarlas;
  - fichas apiladas en teléfono;
  - tabla de entregas con totales;
  - enlace "Mis pedidos" en la navegación del cliente y en el inicio.

**Pruebas**
- 273 pruebas en PostgreSQL 17 y 268 en SQLite (5 omitidas). Cobertura total: 97,9 %.
- CA-09 automatizado: el pedido de otro cliente responde 404, sin datos ajenos, y queda registrado. Un número inexistente responde lo mismo, pero sin registro.
- Sin datos internos en la lista ni en el detalle: precio, limitante, prioridad, canal, quién registró y fecha sugerida.
- Pruebas negativas: dueño, administración, operario, consumidor, un cliente vinculado a un consumidor, un usuario desactivado y un usuario anónimo.
- Navegador (Docker, 800 px y 375 px, sin scroll horizontal):
  - la lista de CL-04 muestra el pedido N° 3 (confirmado, por teléfono) y las solicitudes N° 8 y N° 9;
  - el detalle muestra la fecha comprometida;
  - abrir el N° 1 (de CL-01) da 404 y queda en la bitácora.

**Revisión independiente**
- Sin hallazgos críticos.
- Corregido el alto: "aprobado" ya no pide una confirmación que hoy no se puede hacer desde el portal.
- Corregidos también:
  - el tope y la deduplicación de la bitácora;
  - el texto neutro para "No concretado";
  - el plazo vencido;
  - "Fecha del pedido" en vez de "Enviado";
  - la razón social sin código interno;
  - los ayudantes de permiso unificados.

**Pendientes**
- Que el cliente acepte la fecha propuesta desde el portal (con HU-25 y el flujo BPMN 1).
- Si un usuario cambia de cliente, abrir un pedido de su empresa anterior queda como `acceso_denegado` (es correcto que no lo vea; el registro es un falso positivo menor).

## 2026-11-09 — Revisión de nombres en español y comentarios

**Qué se hizo**
- Dos auditorías de solo lectura, una del backend y otra del frontend y la infraestructura. Luego dos agentes aplicaron las correcciones en paralelo, cada uno sobre archivos distintos, y al final hubo una revisión independiente.
- Por decisión del usuario se mantienen las convenciones del framework:
  - `request` en las vistas;
  - los sufijos `*Form`, `*Admin`, `*Config`, `*QuerySet`, `*Manager`, `*Middleware` y `*Error`;
  - `for_user`;
  - los campos `*_peak`;
  - `page_obj`, `logger` y `pk`.
- Backend:
  - unos 48 identificadores propios traducidos (unos 190 sitios), entre ellos:
    - las claves de contexto `formulario`, `formulario_agregar`, `formulario_envio`, `lineas_carro` y `parametros_sin_pagina`;
    - el campo GET de la bandeja `q` → `buscar`;
    - `Item` → `LineaCarro`;
    - las fixtures (`navegador`, `administracion`);
    - las iniciales de una letra;
  - unos 195 docstrings y unos 30 comentarios de lógica no obvia (bloqueos, idempotencia RN-06, redondeo de dinero, motor y calendario);
  - 10 comentarios desactualizados corregidos;
  - valores mágicos llevados a constantes (`MAX_LINEAS`, `MAX_CANTIDAD`, `MAX_MOTIVO`);
  - conftest unificado en `tests/conftest.py`.
- Frontend e infraestructura:
  - `--accion-hover` → `--accion-intensa`;
  - `.cantidad-item` → `.cantidad-linea`;
  - `Props` → `PropiedadesEvaluador`;
  - ancla `x-base-django`;
  - etapas del Dockerfile `desarrollo`, `compilacion_frontend` y `produccion`;
  - volumen `modulos_node_vite`;
  - CSS sin uso eliminado;
  - unos 47 comentarios nuevos, entre ellos la fila clicable, el breakpoint de 40rem, el patrón sr-only y las clases `estado-*`.
- Fallas reales encontradas por la auditoría y corregidas:
  - nginx no repetía las cabeceras de seguridad en `/static/` ni en `sw.js`, porque `add_header` dentro de un `location` anula las del `server`;
  - la CI tenía un paso de Node que no se usaba;
  - un comentario decía que el montaje de `backend` en el servicio vite "no se usa", cuando Tailwind lo necesita.

**Pruebas**
- Ruff, ruff format, mypy, `makemigrations --check` y Bandit pasan.
- 273 pruebas pasan en PostgreSQL (antes de los últimos ajustes de la revisión) y 268 en SQLite, con 5 omitidas.
- ESLint, tsc, Vitest, Prettier y el build pasan.
- `docker compose up --build` funcionó con las etapas renombradas.
- En el navegador: bandeja con `?buscar=`, precios, carro y "Mis pedidos".

**Pendientes**
- Verificado después, con Docker Desktop abierto: pasan las 273 pruebas en PostgreSQL 17, incluidas las 5 de concurrencia, con 97,9 % de cobertura (97 % en motores y servicios). `/salud/` responde ok con la base de datos y Redis.
- Con `.env` apuntando a PostgreSQL, los comandos de `manage.py` esperan la conexión si Docker no está abierto.

## 2026-11-09 — HU-08 y HU-09 Lista de materiales y materiales por pedido (TERMINADA)

Bitácora en tiempo real: esta entrada se actualiza a medida que avanza el trabajo.

**Alcance acordado**
- HU-08 (dueño): una lista de materiales por variante, versionada, con cantidad por correa, unidad y holgura. Las versiones nuevas quedan en la bitácora.
- HU-09: lo que exige un pedido, por material: lo requerido (con 5 % de holgura en el cuero, RN-04) frente a lo disponible (físico − reservado), y el faltante.
- Modelos `Material`, `ListaMateriales` y `LineaLista` según el Anexo H. El stock inicial sale de la Tabla B.12.

**Registro de avance**
- [inicio] Leídos HU-08, HU-09, RN-04, CU-04, el modelo de datos y la lista de materiales de `05_DATOS_SEMILLA.md`.
- [inicio] Contradicción detectada: CA-03 espera −5,3 pieles de cuero café (280 correas / 27,2 = 10,3, sin holgura), pero RN-04 exige un 5 % de holgura (10,8 pieles; faltante −5,8). Se implementa RN-04 y se registra la diferencia en 06_DECISIONES.md (D-20), para resolverla en CA-03 (I3).
- [motor] `motores/materiales.py`, en Python puro y con las pruebas escritas primero: `necesidades()` suma por material la cantidad por correa con su holgura e informa las variantes sin lista, sin suponerles consumo cero.
  - Prueba de referencia: 150 C4-L + 50 C3-L negras dan 6,895 pieles sin holgura (≈ 6,9, Tabla B.12) y 6,895 × 1,05 con la holgura de RN-04.
  - Propiedades con Hypothesis: el cálculo es aditivo, es proporcional, la holgura nunca reduce el requerido y nada da negativo.
  - Resultado: 9 pruebas que pasan y 100 % de cobertura.
- [pantallas] El agente de diseño trabaja en paralelo en las plantillas de materiales, de lista por variante, de versión nueva y en la sección del pedido.
- [modelos] `Material`, `ListaMateriales` y `LineaLista` en `catalogo`, con la migración 0005.
  - `Material`: el stock tiene restricciones CHECK de que nunca sea negativo, y `disponible` = físico − reservado (RN-02).
  - `ListaMateriales`: una sola versión activa por variante y un número de versión único. Las listas no se borran.
  - `LineaLista`: cantidad por correa con 4 decimales y una holgura de 0 a 100 %.
  - Se agregan campos técnicos de motivo, autor y clave de operación (D-21).
- [servicios] En `catalogo/services.py`:
  - `crear_version_lista()`, que se describe abajo.
  - `recetas_activas()` arma las recetas para el motor en una consulta.
  - `materiales_de_pedido()` calcula lo pendiente de entregar con su holgura, frente a físico − reservado. No reserva ni cambia el stock.
- [servicios] `crear_version_lista()` hace lo siguiente:
  - la versión nueva rige desde hoy y la anterior se desactiva sin borrarla;
  - con la opción `aplicar_a_color`, aplica la misma receta a los cuatro largos;
  - es idempotente por clave (RN-06);
  - bloquea las filas de variante en orden de id;
  - valida: sin materiales repetidos, cantidad mayor que cero, holgura de 0 a 100 % y el cuero del mismo color que la variante;
  - deja una entrada `nueva_version_lista` en la bitácora.
- [permisos] `catalogo.ver_materiales` (personal interno) y `catalogo.gestionar_listas` (solo el dueño, porque HU-08 es una historia del dueño).
- [motor] `necesidades()` pasa a usar la sintaxis de genéricos de Python 3.12, a pedido de mypy y ruff.
- [vistas] `catalogo/views_materiales.py`, `forms_materiales.py` y `urls_materiales.py`, con las rutas:
  - `/materiales/`: stock de materiales y grilla de variantes con su versión vigente;
  - `/materiales/variantes/<id>/`: lista vigente e historial de versiones;
  - `/materiales/variantes/<id>/nueva/`: formulario de versión nueva, solo para el dueño, precargado con la versión vigente.
- [vistas] En el detalle interno del pedido se agrega la sección "Materiales que exige el pedido" (HU-09).
- [pantallas] El agente de diseño entregó 4 plantillas y el enlace "Materiales" en la navegación:
  - grilla de color × largo por producto;
  - las variantes sin lista se marcan con texto y no solo con color;
  - las filas con faltante llevan la insignia "Faltan N";
  - el aviso "alcanza" solo aparece si todas las variantes se pudieron calcular.
- [verificación parcial] Las 277 pruebas existentes siguen pasando en SQLite. Faltan las pruebas propias de HU-08 y HU-09 y los datos del caso.
- [datos] `cargar_caso` ahora carga materiales y listas, y se puede repetir sin duplicar:
  - 7 materiales con el stock de la Tabla B.12 (hilo y tinte: 3 [S]); la hebilla de fragua lleva un tope mensual de 200 (RN-10);
  - la versión 1 de la lista de las 48 variantes, con el cuero de su color a 1/27,2 o 1/36,3 piel por correa y 5 % de holgura, más la hebilla estándar o de fragua, 2 remaches y 0,001 de hilo y tinte;
  - no pisa las versiones que haya creado el dueño.
- [datos] Comprobación con los 6 pedidos en curso, que coincide con la Tabla B.12:
  - hebillas estándar: 470;
  - hebillas de fragua: 60;
  - remaches: 1.060;
  - cuero negro: 7,24 pieles (6,9 + 5 %);
  - cuero café: 10,82 pieles, lo que confirma la diferencia de D-20.
- [pruebas] `tests/catalogo/test_listas_materiales.py`, con 31 pruebas:
  - versiones: numeración, desactivación de la anterior, bitácora, idempotencia y aplicación a todos los largos de un color;
  - validaciones: material repetido, cuero de otro color, cantidad, holgura y motivo;
  - permisos: solo el dueño crea versiones y los roles externos no ven materiales;
  - HU-09: holgura en el cuero, faltante con lo reservado descontado, lo entregado no cuenta, variantes sin lista y el stock no cambia;
  - vistas y `cargar_caso`;
  - concurrencia en PostgreSQL: dos versiones simultáneas no repiten número.
- [corrección] `lista_variante.html` recorría el administrador de relación `lineas` en vez de una lista. Se cambió a `.lineas.all`, que viene precargado. Lo detectó la prueba de la vista.
- [navegador] En Docker a 800 px, `/materiales/` muestra el stock de la Tabla B.12 y la grilla de versiones, sin scroll horizontal. El detalle del pedido N° 5 (110 C4-L café) da 4,25 pieles de cuero café frente a 5 disponibles: alcanza. Sin errores en la consola.
- [corrección] El hilo y tinte (0,11 unidades) se mostraba como "0" por el formato de unidades enteras. Ahora las unidades usan "-2g": muestran decimales solo cuando los hay.
- [limitación anotada] Cada pedido se calcula por separado (HU-09). Los pedidos confirmados de la carga inicial aún no tienen reservas, porque llegan con HU-11 en I2, así que "disponible" no descuenta lo comprometido por los otros pedidos: los 3 pedidos café juntos exceden las 5 pieles, aunque cada uno por separado "alcance". Se resuelve en I2, cuando la carga inicial reserve los materiales de los pedidos confirmados.
- [revisión] Resultado de la revisión independiente: sin hallazgos críticos ni altos.
  - Verificado por el revisor: no hay N+1 (6, 6 y 8 consultas en las tres pantallas); los permisos tienen pruebas negativas; el portal no expone materiales.
  - Se aplicarán: precisión de la cantidad a 6 decimales; el cálculo solo para pedidos abiertos; la carga inicial no pisa el stock y hay un CHECK de reservado ≤ físico; cuánto comprar en piezas enteras; las variantes inactivas no reciben listas; una clave reutilizada en otra variante se rechaza; el historial muestra las recetas anteriores; y pruebas de la carrera con la misma clave y del tope de consultas.
- [correcciones de la revisión] Aplicadas:
  - `LineaLista.cantidad` ahora usa 6 decimales (migración 0006). 280 correas café dan 10,81 pieles y no 10,82.
  - CHECK de base de datos: reservado ≤ físico.
  - `materiales_de_pedido()` devuelve None si el pedido está en producción, despachado, entregado, cancelado o rechazado.
  - El detalle muestra "Comprar N", con el faltante redondeado hacia arriba.
  - Las variantes inactivas no reciben listas.
  - Una clave usada en otra variante se rechaza.
  - El historial muestra la receta de cada versión.
  - Repetir `cargar_caso` ya no pisa el stock: se fija solo al crear el material.
  - Pruebas nuevas: la carrera con la misma clave en PostgreSQL y un tope de consultas por pantalla.
- [verificación final]
  - 327 pruebas en PostgreSQL 17, sin omitir ninguna; 320 en SQLite, con 7 omitidas.
  - Cobertura: 98,1 % total y 98 % en motores y servicios; `motores/materiales.py` al 100 %.
  - Ruff, mypy, Bandit, `makemigrations --check` y Prettier pasan.
- [decisiones] D-20 actualizada: con 6 decimales, el faltante de café de CA-03 es −5,81. D-21 registrada: listas versionadas, 6 decimales, CHECK reservado ≤ físico y cálculo solo para pedidos abiertos.
- [pendientes]
  - I2: cuando existan reservas, lo disponible de un pedido aprobado debe sumarle de vuelta su propia reserva; si no, su consumo se contaría dos veces. Está anotado en el código.
  - I2: la carga inicial debe reservar los materiales de los 6 pedidos confirmados.
  - En la base de desarrollo, las 48 listas de la carga anterior conservan las cantidades con 4 decimales, porque la carga no pisa versiones existentes. Se igualan con `docker compose down -v` y una carga nueva.

## 2026-11-09 — HU-54 Administrar usuarios y roles (TERMINADA)

Bitácora en tiempo real.

**Alcance (CU-28, CA-22, RF-08)**
- Pantalla del dueño para crear y modificar usuarios, asignar el rol y el cliente, activar o desactivar el acceso y revocar sesiones (la tablet perdida de CU-28). Cada acción queda en la bitácora.
- Al crear un usuario no se escribe su clave: el sistema le envía un correo para que la cree él mismo.
- Para revocar sesiones se agrega un campo `version_sesion`, que entra en el hash de sesión: al incrementarlo, todas las sesiones abiertas dejan de valer al instante.
- Protecciones: el dueño no se desactiva a sí mismo, no cambia su propio rol y no puede dejar el sistema sin un dueño activo.
- El admin de Django queda en solo lectura para usuarios, para que todo cambio pase por la pantalla y quede en la bitácora (era un pendiente de la fase 0).
- Criterio de HU-54: una prueba que recorre las pantallas con costos o márgenes y verifica que operarios y clientes no las ven.
- Fuera de alcance: la delegación de aprobaciones de CU-28 ("plazo y responsable") se construye con HU-25 en I3, porque solo tiene sentido junto con la aprobación de fechas (RN-03). Queda registrada como D-22.

**Registro de avance**
- [inicio] Leídos HU-54, CU-28, CA-22, RF-08, RNF-09, RNF-10 y la matriz de permisos de 01_DISENO §2.
- [modelo] `Usuario.version_sesion` (migración de cuentas) y `get_session_auth_hash()`, que mezcla la clave con esa versión. Django compara ese hash en cada petición: al incrementar la versión, todas las sesiones abiertas se invalidan. Las 41 pruebas de cuentas siguen pasando.
- [pantallas] El agente de diseño trabaja en paralelo en `cuentas/usuarios.html`, `usuario_formulario.html` y `usuario_detalle.html`.
- [servicios] En `cuentas/services.py`:
  - `crear_usuario` crea la cuenta sin clave utilizable;
  - `modificar_usuario` registra en la bitácora `cambiar_rol` aparte, con el rol anterior y el nuevo;
  - `desactivar_usuario` (CA-22) quita el acceso e incrementa `version_sesion`, así que la sesión abierta cae al instante;
  - `activar_usuario` devuelve el acceso;
  - `revocar_sesiones` es para la tablet perdida.
- [reglas] Lo que validan los servicios:
  - motivo obligatorio;
  - cliente empresa con un cliente de tipo empresa, consumidor con un consumidor, y los roles internos y operarios sin cliente;
  - no cambiar el propio rol ni desactivarse a sí mismo;
  - nunca dejar el sistema sin un dueño activo, con bloqueo de las filas de los dueños;
  - `is_staff` e `is_superuser` siguen al rol de dueño.
- [vistas] `cuentas/views_usuarios.py`, `forms_usuarios.py` y `urls_usuarios.py`, bajo `/usuarios/`, con lista filtrable, alta, edición, detalle con historial, y activar, desactivar y cerrar sesiones por POST con motivo.
  - Al crear un usuario se usa el formulario de restablecimiento de allauth para enviarle el enlace de creación de clave. Si el correo falla, el alta no se deshace y el dueño ve un aviso.
  - La lista marca a los internos que aún no activan su segundo factor.
- [admin] `UsuarioAdmin` queda en solo lectura, así los cambios de acceso ya no pueden saltarse la bitácora. Esto cierra el pendiente de la fase 0.
- [verificación parcial] Las 320 pruebas existentes siguen pasando en SQLite.
- [pruebas] `tests/cuentas/test_usuarios.py`, con 31 pruebas:
  - servicios: alta sin clave, reglas de rol y cliente, motivo, permisos, cambio de rol en la bitácora, un dueño nuevo entra al admin, protecciones de uno mismo y del último dueño, desactivar y activar;
  - CA-22 con una sesión real: al desactivar, la sesión abierta cae en la siguiente petición y queda en la bitácora;
  - revocar sesiones: la tablet pierde la sesión, pero el usuario puede volver a ingresar;
  - vistas: lista y filtros, el alta envía el correo de clave, el correo no se puede cambiar, las acciones van por POST con motivo, y se prueban los 4 roles sin acceso y el admin en solo lectura.
- [pruebas] `tests/cuentas/test_criterio_hu54.py`, con 8 pruebas del criterio de HU-54:
  - operario, cliente empresa y consumidor reciben 403 en las 10 pantallas internas con precios, costos, stock o usuarios;
  - no tienen los permisos de costos;
  - el portal no muestra montos, precios, costos ni márgenes;
  - el inicio del operario no ofrece secciones internas.

  La lista de pantallas está en el archivo: cada pantalla nueva con costos debe sumarse ahí.
- [pantallas] El agente de diseño entregó `usuarios.html`, `usuario_formulario.html` y `usuario_detalle.html`, y el enlace "Usuarios" en la navegación, solo para el dueño.
  - Incluyen una guía de "qué ve cada rol" y tres formularios de acceso con su motivo.
  - El historial del usuario sale de la bitácora.
  - Se comprobaron contra el código las afirmaciones de los textos: el correo para crear la clave, que desactivar no borra nada y que al activar se conserva la clave.
- [verificación] 366 pruebas en PostgreSQL y 359 en SQLite, con 7 omitidas. Cobertura total: 98 %; `cuentas/services.py` al 100 %.
- [revisión] Se lanzó la revisión independiente, enfocada en seguridad: hash de sesión, escalada de privilegios, segundo factor al cambiar de rol, enumeración por el correo de clave y pantallas con costos fuera de la prueba del criterio.
- [navegador] En Docker a 800 px, `/usuarios/` muestra los 5 usuarios del caso sin scroll horizontal: roles, cliente, el comprador de prueba desactivado y el aviso "Sin segundo factor" de Carolina (correcto: aún no activa TOTP).
- [navegador, no completado] No se pudo probar en pantalla "Cerrar todas sus sesiones", porque el panel del navegador quedó oculto y la página no cargaba. El flujo está cubierto por las pruebas automáticas con sesiones reales.
- [incidente] Docker Desktop se reinició durante la prueba y todos los contenedores salieron con código 255, sin falla de la aplicación. Se volvieron a levantar con `docker compose up -d` y quedaron sanos.
- [revisión] Resultado de la revisión independiente: sin críticos; HU-54 y CA-22 se cumplen.
  - ALTO: `/cuentas/email/` de allauth permitía cambiar el correo de ingreso sin pasar por la bitácora.
  - MEDIO: el admin de Django dejaba agregar un EmailAddress a otro usuario (con eso se podía tomar su cuenta), borrar un TOTP o editar Groups.
  - MEDIO: el motivo de acceso aceptaba 200 caracteres en la pantalla y 120 en el formulario.
  - BAJOS:
    - el hash de sesión no cubría `SECRET_KEY_FALLBACKS`;
    - el dueño se cerraba a sí mismo la sesión;
    - un motivo largo en `crear_usuario` lanzaba un error;
    - `create_superuser` aceptaba otro rol;
    - el texto "con su clave de siempre" no aplica si el usuario nunca creó una;
    - el historial mostraba el código crudo de la acción.
  - Verificado por el revisor: la carrera del último dueño en PostgreSQL (3 corridas), CSRF en los 5 POST, que no hay oráculo de enumeración al pedir el enlace de clave y que el operario ascendido debe activar TOTP.
- [correcciones de la revisión] Aplicadas:
  - `/cuentas/email/` responde 403, porque el correo de ingreso solo lo administra el dueño.
  - Se quitan del admin EmailAddress, Authenticator y Group.
  - El motivo de acceso admite hasta 200 caracteres y la pantalla muestra el error real.
  - `_get_session_auth_hash(secret)` se sobrescribe para que `SECRET_KEY_FALLBACKS` también respete `version_sesion`.
  - El dueño que cierra sus otras sesiones conserva la actual (`update_session_auth_hash`).
  - `crear_usuario` recorta un motivo largo.
  - `create_superuser` solo crea dueños.
  - El historial muestra las acciones en palabras.
  - El texto de "Activar" aclara qué hacer si el usuario nunca creó su clave.
  - Se agregaron 8 pruebas, una por corrección.
- [despliegue] El hash de sesión cambió: al desplegar, todas las sesiones abiertas caen una vez y hay que volver a ingresar.
- [verificación final]
  - 374 pruebas en PostgreSQL 17, sin omitir ninguna; 367 en SQLite, con 7 omitidas.
  - Cobertura: 98 % total y 98 % en motores y servicios; `cuentas/services.py` al 100 %.
  - Ruff, mypy, Bandit, `makemigrations --check` y Prettier pasan.
- [pendientes]
  - Delegación de aprobaciones de CU-28: con HU-25 (D-22).
  - Flujo para recuperar un segundo factor perdido, con bitácora: hoy no existe y el admin ya no permite borrar el TOTP.
  - Un enlace de clave pendiente sigue vigente hasta que vence aunque se revoquen las sesiones (es un token de Django). Es bajo y queda anotado.

## 2026-11-09 — HU-13 Cargar datos iniciales e historial (TERMINADA)

Las correcciones de la revisión se cerraron en la entrada siguiente ("Continuación de I1: HU-13 y HU-05").

Bitácora en tiempo real.

**Alcance (D-23)**
- La carga se hace desde planillas Excel (.xlsx, con openpyxl, la librería elegida para HU-13). Hay tres tipos:
  - clientes: se crean o actualizan por código, con RUT validado;
  - historial de demanda: correas vendidas por mes, para la proyección de HU-19, que exige al menos 24 meses;
  - stock inicial de materiales.
- Productos, precios y listas de materiales no se cargan aquí: ya tienen sus pantallas con bitácora (HU-06 y HU-08).
- El flujo:
  - se sube la planilla;
  - se valida y se ven los errores por fila y columna (el criterio de HU-13);
  - si todo es válido, se confirma con un motivo;
  - la importación es todo o nada, en una transacción, y queda en la bitácora.
- Cada tipo tiene una planilla de ejemplo descargable.
- Seguridad: solo .xlsx (no .xlsm), tope de tamaño y de filas, valores ya calculados y no fórmulas, y solo dueño y administración.

**Registro de avance**
- [inicio] Leídos HU-13, RF-05, CU-10 (historial de al menos 24 meses), el modelo de datos y la tabla de demanda histórica de 05_DATOS_SEMILLA.
- [pruebas primero] `tests/inventario/test_cargas_validacion.py`. Cubre:
  - la lectura: encabezados normalizados, número de fila de Excel y filas vacías;
  - el rechazo de un archivo que no es .xlsx, de uno con macros, de uno que supera el tope de filas y de uno vacío;
  - clientes: normalización y errores por columna (obligatorias, RUT, tipo, plazo, cupo con formato chileno, categoría y largo), duplicados dentro de la planilla y columnas ausentes o desconocidas;
  - demanda: fechas y textos de mes, mes futuro, formato y que no se repita un mes;
  - stock: decimales, negativo y repetido.
- [pantallas] El agente de diseño trabaja en paralelo en `inventario/cargas.html` y el enlace "Carga de datos".
- [validación] `apps/inventario/cargas.py`: lee y valida, sin tocar la base de datos.
  - `leer_xlsx()` lee la primera hoja con valores calculados (`data_only`, sin fórmulas), en modo de solo lectura. Rechaza archivos que no son .xlsx, los .xlsm con macros, los de más de 2 MB y los de más de 5.000 filas. Normaliza los encabezados ("Razón social" pasa a `razon_social`) y conserva la numeración de Excel.
  - `validar()` revisa las columnas obligatorias ausentes (se informan una vez, en la fila de títulos), las desconocidas (son una advertencia y no impiden importar) y cada fila. También detecta repetidos dentro de la planilla.
  - Interpreta montos en formato chileno escritos como texto: "$8.900.000" y "2,5".
  - Resultado: 29 pruebas que pasan; se agregó `openpyxl` a las excepciones de mypy, porque no trae tipos.
- [modelo] `compras.DemandaHistorica`, con mes único, un CHECK de que el mes se guarda como su primer día y quién lo cargó (migración 0001 de compras).
- [servicios] `inventario/services.py`:
  - `validar_carga()` lee, valida y revisa contra la base: un RUT que ya es de otro cliente, un material inexistente o un stock menor que lo reservado. Cuenta las filas nuevas y las que se actualizan.
  - `importar_carga()` es todo o nada en `transaction.atomic`. Vuelve a revisar contra la base por si algo cambió entre la validación y la confirmación, y exige un motivo. Deja una entrada por carga en la bitácora y, en el stock, otra por material con el valor anterior y el nuevo, con bloqueo de filas en orden de código.
- [permisos] `inventario.cargar_datos`, para dueño y administración.
- [vistas] `inventario/views.py` y `urls.py`, bajo `/cargas/`:
  - validar (POST con el archivo) muestra el resultado y hasta 200 errores, sin guardar nada;
  - confirmar (POST con un token y el motivo) importa la carga;
  - cada tipo tiene una plantilla .xlsx de ejemplo con los títulos y una fila del caso.
- [vistas] Los registros validados viajan en la sesión en JSON, con un token de un solo uso que vence a los 30 minutos y que solo se acepta en la misma sesión. Validar otra planilla reemplaza la pendiente.
- [verificación parcial] 396 pruebas pasan en SQLite. Faltan las de integración: servicio, vistas y flujo completo.
- [pruebas] `tests/inventario/test_cargas_flujo.py`, con 18 pruebas:
  - servicio: clientes nuevos y actualizados, un RUT de otro cliente como error de fila, la demanda (incluida la actualización de un mes), el stock con bitácora por material, un stock menor que lo reservado, todo o nada si la base cambió, y el permiso y el motivo;
  - vistas: errores por fila sin guardar nada, el flujo completo con token de un solo uso, token ajeno o vencido, confirmar sin motivo, archivo inválido o con macros, plantillas que validan sin errores, roles externos con 403 y confirmar solo por POST.
- [corrección] El stock se normaliza a 2 decimales antes de anotarlo en la bitácora; antes se registraba "12.5" mientras la base guardaba "12.50".
- [datos] `cargar_caso` también carga 34 meses de demanda, de ene-2024 a oct-2026 (CU-10 pide al menos 24). Nov. y dic. de 2026 no se cargan, porque en el caso son proyecciones.
- [verificación]
  - 421 pruebas en PostgreSQL y 414 en SQLite, con 7 omitidas.
  - Cobertura: 98 % en motores y servicios y 97 % en `inventario`.
  - Ruff, mypy, Bandit y `makemigrations --check` pasan.
- [navegador] Prueba de punta a punta en Docker, con la sesión de Carolina:
  - se descargó la planilla de ejemplo de demanda desde la aplicación y se subió al formulario;
  - la validación dio "1 fila (0 nuevas y 1 que se actualiza)", correcto porque ene-2024 ya venía de `cargar_caso`;
  - se confirmó con un motivo: apareció el mensaje y la carga quedó en "Cargas anteriores" con la usuaria y el motivo.
- [corrección] Decía "1 filas importadas" y "(1 filas)"; ahora usa el singular cuando corresponde (`filas_en_texto`), con una prueba nueva.
- [revisión] Resultado de la revisión independiente: HU-13 todavía NO está terminada.
  - ALTO: actualizar un cliente borraba los campos opcionales que la planilla no traía (RUT, categoría, giro, ciudad), sin aviso.
  - ALTO: "NaN", "Infinity" y el año 0 provocaban un error 500 en vez de un error por fila.
  - MEDIOS:
    - decimales y rangos que pasaban la validación y fallaban al importar sin indicar la fila;
    - zip bomb: un .xlsx de 184 KB se inflaba a 120 MB en memoria;
    - las advertencias no se mostraban cuando la planilla era válida;
    - las carreras entre cargas daban un error 500;
    - la bitácora no detallaba los clientes ni los meses cambiados.
  - BAJOS: encabezados duplicados, "1_000", errores de Excel (#N/A), la doble confirmación simultánea, la sesión con registros vencidos, que `cargar_caso` pisaba la historia cargada, el desborde de texto en la tabla de errores y que al confirmar sin motivo no volvía el formulario.
  - Verificado por el revisor: el formato chileno de montos se interpreta bien, se rechazan los booleanos y los números de serie de Excel, no hay vía para escalar permisos, y el CSRF y el token están bien.
- [corrección] Comienzo las correcciones en `cargas.py`. Se actualizan solo las columnas opcionales que trae la planilla. Se rechazan NaN, Infinity, el año 0, "1_000" y los errores de Excel. Se controlan los decimales y los rangos según el modelo (12,2 y entero de 32 bits). Se agrega un tope de tamaño descomprimido y de razón de compresión antes de abrir el zip. Un encabezado repetido es un error.

## 2026-11-09 — Continuación de I1: HU-13 y HU-05

- **HU-13.** Se muestran las advertencias incluso en planillas que se pueden importar. Si falta el motivo, se conserva el resumen y reaparece el formulario de confirmación. Una carga vencida se descarta al abrir la pantalla o intentar confirmarla. La confirmación reclama una clave única en la misma transacción que escribe los datos y su bitácora (D-24). Volver a cargar los datos del caso conserva los meses históricos ya importados.
- **HU-05.** El registro interno asigna el lote semanal según el cupo configurado. Serializa el control de cupo con el correlativo de pedidos y cuenta también los encargos anteriores de esa semana. El abono por transferencia queda vinculado al pedido y registrado en la bitácora. El detalle muestra la semana y, a quienes tienen permiso para ver importes, el pago (D-25).
- **Verificación.** PostgreSQL: 430 pruebas, incluida la competencia simultánea por el último cupo, y 97,14 % de cobertura. SQLite: 422 pruebas, 8 omitidas por requerir PostgreSQL. Frontend: 4 pruebas, ESLint, TypeScript y compilación correctos. Ruff, mypy, Bandit y la comprobación de migraciones pasan.
- **Puesta en marcha.** Aplicar las migraciones nuevas de ventas, facturación e inventario antes de usar estas pantallas con una base existente.
- **Cierre de I1.** Quedan la demostración del incremento en navegador, la etiqueta `vI1` cuando el proyecto esté disponible en un repositorio Git y la revisión del bloqueo de `pip-audit` consignado en `06_DECISIONES.md`. La siguiente historia de I2 es **HU-10**, movimientos de inventario con motivo y usuario.

## 2026-11-09 — I2: HU-10, movimientos de inventario

- `/inventario/` muestra el stock físico, reservado y disponible. Dueño y administración pueden registrar entradas, consumos y mermas. El historial muestra el responsable, el motivo, la referencia y el estado de aplicación.
- Los ajustes exigen motivo. Administración propone y el dueño aprueba. Al aplicar se comprueba el saldo actual con bloqueo de fila. La clave de operación evita duplicar el movimiento y la aprobación repetida no vuelve a descontar stock.
- La carga inicial de Excel registra la diferencia como movimiento. Desde el primer movimiento, los cambios de saldo se tramitan en Inventario (D-26).
- PostgreSQL: 442 pruebas aprobadas y 96,92 % de cobertura. Incluye dos consumos concurrentes que compiten por el stock disponible, repetición de un envío, controles de permisos y aprobación con saldo cambiado. Frontend: 4 pruebas, ESLint, TypeScript y compilación correctos. Ruff, mypy, Bandit y la comprobación de migraciones también pasan.
- Para habilitar la pantalla en una instalación existente, aplicar `inventario.0002_movimientoinventario` con `manage.py migrate`. Esta revisión usó pruebas HTTP de Django y una base temporal de PostgreSQL. Queda por verificar la pantalla en navegador.
- Siguiente historia de I2: **HU-11**, reservar materiales al aprobar un pedido.

## 2026-11-10 — I2: reservas, proyección, alertas y compras

- **HU-11 y CA-05.** Al aprobar un pedido evaluado se recalculan sus materiales, se bloquean las filas por identificador y se guarda la reserva junto con la propuesta y la bitácora. Un faltante revierte toda la aprobación. Cancelar o registrar el rechazo libera las reservas vigentes. Veinte aprobaciones simultáneas en PostgreSQL dieron 13 aprobaciones y 7 rechazos, con 0,37 pieles todavía disponibles (D-27).
- **HU-19.** `/compras/proyeccion/` muestra pronóstico de 3, 6 o 12 meses, filtro de producto, MAPE, advertencias de capacidad y escenario de materiales por color. La prueba de Tabla B.8 reproduce el MAPE de referencia de enero a octubre de 2026 (≈ 10,4 %).
- **HU-14 a HU-16.** El escenario calcula quiebre y reorden, compara proveedores y muestra cantidad y costo según restricciones. El detalle del pedido y la proyección advierten si el requisito supera el tope configurado. La tarea de Celery Beat a las 07:00 de Chile actualiza las alertas cuando existe una mezcla de colores configurada. Se verificó el cálculo de septiembre y que repetir la tarea no duplica alertas (D-28).
- **HU-17 y CA-19.** `/compras/ordenes/` permite al dueño aprobar una compra y al equipo interno registrar su emisión y recepción. Una recepción incompleta deja pendiente el saldo y solo aumenta el stock aceptado. Se registra el rechazo por calidad y se actualiza la deuda cuando corresponde (D-29).
- **Pruebas de regresión.** PostgreSQL: 458 pruebas aprobadas, cobertura general 95,22 %. Frontend: 4 pruebas aprobadas, ESLint, TypeScript y compilación correctos. Ruff, mypy, Bandit y la comprobación de migraciones también pasan.
- **Instalación.** Aplicar migraciones de inventario y compras. En una base de demostración, `cargar_caso` agrega las condiciones de proveedores. Configurar la mezcla de colores y confirmar la deuda vigente antes de usar crédito. En una instalación operativa se debe verificar el ciclo de Celery Beat y el trabajador.
- **Verificación en navegador.** Playwright en Edge completó la aprobación, emisión y recepción parcial de una orden. La prueba automatizada del cuero café del caso obtuvo 5,81 pieles de faltante con la holgura de RN-04 (D-20).
- **Pendientes de cierre.** Completar la demostración del incremento y conciliar los pedidos confirmados anteriores a las reservas. El siguiente trabajo de I3 es el motor de promesa y la evaluación de pedidos. La caducidad automática de la propuesta y el consumo de reservas se conectarán con sus flujos respectivos.

## 2026-11-10 — I3: evaluación de pedidos y simulación de urgencia

- **Motor de promesa.** Programa la cola por prioridad, fecha, categoría y número. Divide cada línea en lotes, asigna capacidad por recurso, espera materiales, aplica secado y desplaza al mes siguiente los lotes que superan el cupo de fragua (D-30).
- **Evaluación interna.** Dueño y Administración pueden calcular la fecha desde el detalle del pedido. Se muestra el factor limitante y la holgura frente a la fecha solicitada. La evaluación guarda la fecha sugerida y deja la aprobación y la reserva al flujo existente del dueño.
- **Simulación.** El dueño puede comparar desde un pedido pendiente o evaluado la cola base con una que lo prioriza. La pantalla muestra fechas, días de diferencia y compromisos afectados. Se verificó con 30 pedidos y se compararon los registros antes y después.
- **Navegador.** Playwright en Edge abrió el detalle, evaluó el pedido y verificó que aparecieran el factor limitante y la opción de aprobar y reservar. El simulador se abrió desde ese mismo detalle.
- **Regresión.** SQLite: 456 pruebas aprobadas y 94,61 % de cobertura. Quedaron diez pruebas de concurrencia pendientes porque PostgreSQL local agotó el tiempo de conexión. En Edge pasaron los dos recorridos funcionales. El frontend compiló y pasó sus cuatro pruebas. Ruff, mypy, Bandit y la comprobación de migraciones también pasaron.
- **Alcance pendiente.** Quedan las pantallas de estaciones, tiempos y calendario, las alternativas de proveedor y entrega parcial, el margen y el cupo del cliente en la evaluación, y la vigencia de las propuestas. Falta aplicar la migración de parámetros en la instalación.
- **Reintento en PostgreSQL.** Se inició el contenedor local, que estaba detenido. Pasaron las 466 pruebas de la suite, incluidas las diez de concurrencia, con 94,85 % de cobertura. Los dos recorridos de Edge se verificaron por separado.

## 2026-11-10 — I3: configuración de planificación (HU-21 y HU-22)

- **Estaciones.** El dueño puede agregar estaciones y cambiar su orden, responsable o estado. El nombre de la estación de teñido se protege porque identifica el paso que activa el secado.
- **Tiempos estándar.** Se guardan por estación, producto y vigencia. Una nueva vigencia conserva las anteriores. Corregir la misma fecha queda registrado con el valor anterior y el nuevo. El motor usa el tiempo vigente al evaluar.
- **Calendario.** El dueño puede acortar o ampliar la jornada dentro del mismo día, registrar un cierre con cero minutos y retirar excepciones futuras. Se aplica por taller o por estación. Las estaciones activas que comparten responsable usan la jornada más restrictiva. Los feriados de Chile siguen en el calendario automático.
- **Integración.** Se verificó que al aumentar los minutos estándar y luego cerrar un día cambie la fecha sugerida. Retirar el cierre recupera la fecha que correspondía al nuevo tiempo estándar. La configuración se registra en la bitácora y entra en vigor al volver a evaluar.
- **Verificación.** Pasaron 468 pruebas en PostgreSQL con 94,75 % de cobertura, dos recorridos en Edge (uno incluye guardar un cierre desde Planificación) y cuatro pruebas del frontend. Compilación, lint, tipos y comprobación de migraciones correctos. La pantalla utiliza los modelos existentes y requiere que la instalación tenga aplicada la migración de parámetros de I3.
- **Instalación local.** Se aplicó `planificacion.0003`. Django la muestra con `[X]` y la fila de parámetros se leyó correctamente con inicio de jornada a las 08:00, lotes de 50 correas, secado de 4 horas y corte de secado a las 14:00.

## 2026-11-10 — I3: evaluación comercial y vigencia de propuestas (HU-24 y HU-25)

- El detalle permite comparar la fecha base con proveedores de respaldo, ver el costo neto de la compra por lote y calcular cuántas correas se podrían entregar a la fecha solicitada. Se muestra el margen sobre materiales y la exposición de crédito registrada (D-31).
- Si se supera el cupo, el servicio exige autorización explícita y motivo del dueño antes de reservar. La revisión se repite al aprobar con bloqueo de la fila del cliente.
- La aprobación registra un vencimiento de tres días hábiles. El dueño puede registrar la aceptación. Celery cierra las propuestas vencidas sin respuesta, libera sus reservas vigentes y registra el evento. La aceptación fuera de plazo se rechaza incluso si la tarea aún no ha corrido (D-32).
- Para activar la revisión periódica en la instalación, el trabajador y Celery Beat deben ejecutar el código actualizado. Los cambios reutilizan la columna de vencimiento existente.
- **Verificación.** Pasaron 471 pruebas en PostgreSQL con 94,69 % de cobertura, dos recorridos en Edge y cuatro pruebas del frontend. Se comprobó el registro de la tarea de vencimiento y su frecuencia de cinco minutos.

## 2026-11-10 — I4: órdenes de trabajo y lotes (HU-31)

- Desde un pedido confirmado, el dueño puede revisar la prioridad, la fecha y los lotes sugeridos, ajustar su tamaño y generar la orden. Producción muestra la bandeja y el detalle para dueño y administración.
- Los lotes se dividen por línea de pedido y cubren solo las correas pendientes de entregar. El máximo inicial viene de planificación. Cada lote queda vinculado a la línea original y recibe un UUID opaco que se usará en HU-32.
- El número de orden usa un correlativo separado. El bloqueo del pedido, la relación única y la clave de operación evitan duplicados. La orden, sus lotes y el evento de bitácora se guardan en una sola transacción.
- En Edge se verificó el recorrido desde el pedido confirmado hasta la orden, al dividir 50 correas en lotes de 30 y 20.
- **Verificación e instalación.** Pasaron 474 pruebas en PostgreSQL, incluida la de dos confirmaciones simultáneas, y dos recorridos en Edge. Se aplicó `produccion.0001` en la base local junto con las migraciones pendientes de ventas, facturación e inventario necesarias para abrir el detalle del pedido. La consulta local verificó las tablas y los nueve pedidos existentes.

## 2026-11-10 — I4: etiquetas QR por lote (HU-32)

- El detalle de la orden permite a dueño y administración abrir la etiqueta de un lote. Muestra orden, pedido, lote, variante y cantidad. El QR contiene solo el UUID del lote, que se conserva en reimpresiones.
- Se adoptó el formato de 80 × 50 mm. Segno genera el QR vectorial y WeasyPrint genera el PDF. Si faltan las bibliotecas gráficas de WeasyPrint, como en el Python local de Windows, se abre la misma etiqueta para imprimir o guardar como PDF desde el navegador.
- La bitácora registra cada emisión solicitada. Se verificó que el lote y el código se conserven al volver a emitir la etiqueta.
- Se generó un PDF en Docker, se revisó la página renderizada y se recuperó el UUID de prueba leyendo su QR con ZXing. La lectura en la tablet del taller queda para el flujo de registro de avance.
- **Verificación.** Pasaron 476 pruebas en PostgreSQL y dos recorridos en Edge. Uno de ellos abrió la etiqueta desde la orden y comprobó que el QR cargara en la vista de impresión.

## 2026-11-10 — I4: registro de avance por estación (HU-33)

- La pantalla Taller permite leer el UUID de un lote por cámara o pegarlo. El lector QR usa ZXing y sirve su WebAssembly desde los archivos locales. La cámara requiere un origen seguro en el navegador.
- Solo el responsable de una estación activa puede registrar inicio o término para esa estación. La cantidad se propone con el máximo disponible y puede reducirse. Las tandas parciales pasan a la estación siguiente conforme se terminan.
- El registro conserva operario, estación, cantidad, tipo y hora del servidor. La clave UUID evita duplicados y el bloqueo del pedido serializa avances de sus lotes. Al completar la última estación se actualiza el lote y, si corresponde, la orden.
- Quedan por validar la cámara y el tiempo de operación en la tablet del taller. La cola sin conexión, la sincronización y el consumo de las reservas al terminar el corte siguen pendientes.
- **Verificación e instalación.** Pasaron 477 pruebas en PostgreSQL, tres recorridos en Edge (incluido inicio y término al pegar el código del lote) y cuatro pruebas del frontend. Se aplicó `produccion.0002` en la base local y se confirmó que la tabla de avances está disponible.

## 2026-11-10 — I4: sugerencia de corte (HU-34)

- Desde la orden, el dueño puede revisar las dimensiones, calcular una vista previa y publicar el plan. El cálculo toma los lotes de la orden, agrupa por color y ancho y conserva los largos y cantidades de todas las tiras.
- El plan guarda las dimensiones y la holgura usadas. Muestra las combinaciones por columna, las pieles base, las pieles con holgura, el rendimiento teórico y el retazo geométrico. El retazo se calcula sobre las pieles enteras antes de la holgura. El responsable de la primera estación activa consulta el plan desde el lote en Taller.
- La prueba de referencia produjo 500 columnas para 1.000 correas de 4 cm, equivalentes a 30 correas por piel teóricas. El pedido requiere 34 pieles base tras redondear y estima 35,70 con holgura. Las pruebas de propiedades comprobaron la conservación de las cantidades y el límite de largo por columna.
- La publicación registra una versión y su evento de bitácora. Reenviar la misma vista previa conserva el mismo plan. El registro de rendimiento real, defectos y mermas se aborda en HU-36.
- **Verificación e instalación.** Pasaron 480 pruebas en PostgreSQL y tres recorridos en Edge, incluido el cálculo y la publicación del plan. Se aplicó `produccion.0003` en la base local.

## 2026-11-10 — I4: defectos y mermas (HU-36)

- El responsable de la estación puede registrar causa, cantidad de correas afectadas y resolución desde un lote en proceso. La reparación mantiene las correas en curso. El descarte reduce el saldo de esa estación y la cantidad que puede pasar a las siguientes.
- Se solicita la pérdida medida que falta descontar, en la unidad del material. Se admite un material de la receta vigente por registro. El descarte exige indicar esa pérdida. Una reparación puede quedar registrada sin merma.
- El defecto, su movimiento de inventario y el cambio de estado del lote se guardan en una transacción. El reenvío con la misma clave no repite el descuento. Si la pérdida invade el stock reservado, la operación se revierte.
- La orden muestra el total descartado por lote. Quedan pendientes el aviso de atraso al dueño, el registro sin conexión y la integración del consumo normal de reservas al terminar el corte.
- **Verificación e instalación.** Pasaron 481 pruebas en PostgreSQL y tres recorridos en Edge, incluido el registro de una reparación desde Taller. Se aplicó `produccion.0004` en la base local.

## 2026-11-10 — I4: despachos y entregas parciales (HU-38)

- Desde el detalle del pedido, Dueño y Administración pueden registrar un despacho por lote, con medio, bultos, guía y seguimiento. La fecha de despacho es la fecha local del registro. El pedido distingue correas terminadas, en tránsito y entregadas.
- Se toma como terminado el menor avance acumulado entre las estaciones activas. Se restan los despachos entregados y en tránsito para calcular el saldo por lote. También se controla el saldo de cada línea del pedido. La entrega confirmada, y no la salida del bulto, incrementa la cantidad entregada.
- El botón de falla y retorno requiere un motivo y libera las correas para reenvío una vez que volvieron. Se conserva el historial. El bloqueo del pedido y la clave del despacho impiden superar el saldo con envíos simultáneos o repetir un registro.
- El portal distingue un despacho parcial en tránsito de una entrega parcial confirmada.
- **Verificación e instalación.** Pasaron 483 pruebas en PostgreSQL, incluida la de dos despachos simultáneos que compiten por el mismo saldo, y tres recorridos en Edge. Se aplicó `ventas.0005` en la base local.

## 2026-11-10 — I4: Taller sin conexión y sincronización (HU-41 y HU-42)

- La PWA de Taller precachea la aplicación y el lector QR local con Workbox. Una sesión válida descarga a Dexie los lotes, sus saldos por estación y los materiales de las recetas. Los datos del cliente y los precios quedan fuera de la descarga.
- Inicio, término y defecto se guardan primero en una cola por usuario. Se reintentan al recuperar la señal y en lotes de hasta 50. Una respuesta perdida se vuelve a solicitar con las mismas claves. El servidor procesa cada evento en su propia transacción y conserva la hora del dispositivo para auditoría.
- Las acciones rechazadas se conservan como conflictos y aparecen en Producción para revisión del dueño. Al detectar una sesión revocada o vencida se retiran los lotes locales. La cola no confirmada queda asociada al usuario original para recuperarla con su sesión.
- Se aplicó `produccion.0005` en la base local. Pasaron 484 pruebas en PostgreSQL y la compilación del frontend. La prueba de aceptación en Edge simuló 50 cortes, una recarga sin conexión y una respuesta perdida después de aplicar el avance. El servidor conservó exactamente 50 avances, sin conflictos ni duplicados.
- Para preparar el uso en tablet, abrir la PWA con sesión y señal antes del primer corte. Quedan la verificación en Android real y el consumo normal de reservas al terminar el corte.

## 2026-11-10 — I4: consumo de reservas al terminar el corte

- Al aprobar un pedido se guarda el reparto de la reserva por línea. Cada término de corte descuenta del stock físico y del reservado la parte correspondiente a las correas terminadas, incluso si el lote avanza por tandas. El redondeo acumulado conserva el total reservado al procesar toda la línea.
- Un descarte en corte libera su parte de la reserva y registra la pérdida medida como merma. Un avance en otra estación no consume la reserva. La orden conserva como estación de corte la primera estación activa al generarse.
- El movimiento y el avance se aplican juntos y quedan en bitácora. Taller usa el mismo servicio para registrar en línea y sincronizar la cola. Repetir la clave del avance o del defecto no aplica otro descuento.
- Para una reserva vigente anterior sin reparto, se reconstruye el reparto con las cantidades de los lotes y la receta vigente si los totales coinciden con la reserva. Una discrepancia requiere conciliación. Los avances previos a este cambio no se descuentan retroactivamente y requieren revisar el saldo pendiente cuando corresponda.
- **Verificación e instalación.** Pasaron 486 pruebas en PostgreSQL con 93,80 % de cobertura y cuatro recorridos en Edge. La prueba de sincronización comprobó un único movimiento al reenviar un término. Se aplicaron `inventario.0004` y `produccion.0006` en la base local junto con tres migraciones pendientes de Compras. En esa base no había reservas vigentes por conciliar.

## 2026-11-10 — I5: tienda pública y carro (HU-43)

- `/tienda/` permite elegir modelo, color, largo y cantidad sin iniciar sesión. Solo ofrece variantes activas con precio general vigente para consumidores. El total con IVA se calcula en el servidor. El carro queda en la sesión y es independiente del carro del portal empresa.
- La fecha usa el cupo semanal de consumidores y los encargos que ya lo ocupan. Busca la primera semana disponible dentro de las próximas 53 semanas y estima siete días desde hoy si hay cupo actual o desde el lunes de la semana disponible. El cálculo es informativo y no reserva capacidad.
- La página no crea pedidos ni cobra. Los datos de entrega, la confirmación del cupo, la creación del encargo pendiente de pago y Webpay corresponden al flujo siguiente (HU-44). No se requieren migraciones.
- **Verificación.** Pasaron 490 pruebas en PostgreSQL con 93,83 % de cobertura y cinco recorridos en Edge. El recorrido de tienda verificó la selección y la actualización de cantidades a 390 px con los estilos compilados. El recorrido de Taller tuvo un fallo intermitente al sincronizar y pasó al repetir la suite de navegador. También pasaron la compilación del frontend, Ruff y mypy.

## 2026-11-10 — I5: datos de entrega y Webpay Plus (HU-44)

- El checkout recibe los datos de entrega y permite elegir abono del 50 % o pago total. El abono se redondea hacia arriba al peso. El servidor vuelve a calcular el precio y el cupo, guarda las líneas y reserva materiales antes de abrir Webpay. El encargo queda pendiente de pago.
- El retorno puede llegar sin la sesión del navegador. El servidor identifica el token, verifica el estado, código, monto, orden y sesión informados por Webpay, y confirma el encargo una sola vez. Si se pierde la respuesta del commit, consulta el estado. Una discrepancia queda visible para conciliación en el detalle interno del pedido.
- Si el pago se rechaza o se confirma que no se autorizó al vencer la ventana de 20 minutos, se cancela el encargo y se libera su cupo y stock. Celery revisa los vencimientos cada cinco minutos. Cuando la pasarela no responde, el encargo conserva su estado pendiente hasta poder consultar la transacción.
- La simulación local permite aprobar o rechazar sin cobrar. La integración usa `WEBPAY_MODO=real`, `WEBPAY_AMBIENTE=integracion`, las credenciales del ambiente y una URL HTTPS. La prueba con tarjetas de integración de Transbank queda pendiente. Una vez registrados encargos de invitados, revertir los campos de actor a obligatorio requiere conservar esa trazabilidad antes de revertir el esquema.
- **Verificación e instalación.** Pasaron 497 pruebas en PostgreSQL con 93,46 % de cobertura y cinco recorridos en Edge, incluido el checkout móvil. Las pruebas con el SDK simulado verificaron autorización, rechazo, monto adulterado, retorno sin cookie, reenvío y recuperación de respuesta perdida. Se aplicaron `cuentas.0003`, `ventas.0006` y `tienda.0001` en el PostgreSQL local. La configuración local quedó en modo simulado.

## 2026-11-10 — I5: documentos tributarios (HU-45, HU-46, HU-47, HU-48 y HU-50)

- Dueño y Administración pueden abrir los documentos desde el pedido. Cada despacho confirmado muestra el neto, IVA y total de sus cantidades entregadas y admite una factura o boleta base. Las notas de crédito y débito guardan la referencia al folio original, el monto y el motivo. La nota de débito se habilita para facturas.
- Celery solicita el folio a OpenFactura de desarrollo. El detalle tributario queda guardado al encolar. Las respuestas inciertas conservan la clave de envío, con reintento exponencial. Luego de 23 horas pasan a conciliación para mantenerse dentro de las 24 horas de vigencia de la clave del proveedor. Un rechazo definitivo permite preparar un nuevo envío. Con un token de seguimiento se puede consultar el folio en el registro del proveedor sin repetir la emisión.
- El modo local simula folios y se identifica en pantalla. Para la integración faltan una API key de desarrollo y los datos del emisor habilitado en `OPENFACTURA_EMISOR`. Las pruebas automatizadas usan respuestas simuladas, incluido el rechazo, un timeout y la recuperación por token.

## 2026-11-10 — I5: comparación anual (HU-58)

- El dueño puede elegir un año con doce meses de demanda y guardar una corrida con sus parámetros, insumos, pedidos reconstruidos y resultados. La simulación reparte cada mes en cuatro fechas de ingreso, usa la mezcla de productos y largos del caso y alterna los plazos solicitados de la Tabla B.1. Usa la mezcla de colores configurada o 40 % negro, 40 % café y 20 % miel como supuesto.
- Los escenarios comparten calendario, capacidad, stock inicial, tiempos y topes de fragua. Priorizan los plazos de diez días entre ingresos de la misma fecha. Sin sistema se promete la fecha solicitada y se compra cuando aparece un faltante. Con sistema se estima con el motor de promesa y se anticipan compras con el motor de reorden usando la demanda de los últimos 30 días. El atraso adicional del proveedor se aplica por igual a la ejecución de ambos escenarios y puede cambiarse por corrida.
- La pantalla muestra OTIF contra la fecha solicitada y la prometida, error absoluto de la promesa, fechas acertadas en ±1 día y pedidos sin stock al ingreso. La serie mensual se reconstruye con supuestos y no sustituye la medición real. Esta corrida no simula financiamiento del proveedor ni límites compartidos de bodega.
- **Verificación e instalación de I5.** Pasaron 505 pruebas en PostgreSQL, ocho pruebas enfocadas en SQLite y seis recorridos en Edge. El recorrido nuevo emitió una factura simulada y guardó la comparación de 2025. Se aplicaron `facturacion.0002` e `indicadores.0001` en el PostgreSQL local. Redis, el trabajador y Celery Beat quedaron activos y se comprobó el registro de las tareas de documentos y pagos. Webpay y OpenFactura siguen en modo simulado en el entorno local.

## 2026-11-10 — Revisión automática

**Qué se encontró**
- Las 40 historias Must de I1 a I5 coinciden con el código: apps, rutas, migraciones y pruebas.
- El cierre automático de una propuesta vencida se registraba en la bitácora a nombre del dueño que la aprobó.
- El paso automático de un documento a conciliación, al agotarse el plazo de 23 h, no quedaba en la bitácora.
- La cobertura de `produccion/sincronizacion.py` (82 %) y de `inventario/movimientos.py` (88 %) estaba bajo la meta del 90 % de RNF-13.
- El motor de promesa no tenía pruebas de propiedades, y la cola sin conexión de la PWA no tenía pruebas en el frontend.
- La revisión independiente de solo lectura dejó cuatro hallazgos de diseño que requieren decisión:
  - la conciliación de Webpay se puede trabar con encargos que no se pueden consultar;
  - la boleta puede diferir en $1 de lo cobrado por Webpay;
  - el checkout público no tiene límite de uso;
  - hay llamadas a Transbank dentro de transacciones con filas bloqueadas.
- No se encontró `float` en dinero, borrado físico de entidades protegidas, secretos ni datos de clientes o precios en la descarga a la tablet.

**Qué se corrigió**
- `ventas/aprobaciones.py`: el vencimiento automático se registra sin autor humano.
- `facturacion/documentos.py`: el paso a conciliación por plazo queda en la bitácora.
- 51 pruebas nuevas en el backend:
  - ramas de la sincronización de Taller;
  - validaciones de movimientos;
  - tareas, folio repetido y permisos de documentos;
  - propiedades del motor de promesa con Hypothesis.
- 6 pruebas nuevas en el frontend para la cola de Taller, con fake-indexeddb.

**Pruebas**
- PostgreSQL 17: 555 aprobadas, 93,44 % de cobertura.
- SQLite: 543 aprobadas y 12 omitidas.
- Playwright con Edge: 6 de 6.
- Vitest: 10 aprobadas.
- Sincronización y movimientos quedaron al 100 %.
- Ruff, formato, mypy, ESLint, tsc, build, Bandit y `makemigrations --check` pasan.
- pip-audit sigue fallando por marshmallow (pendiente ya registrado).

**Pendientes**
- Decidir sobre los cuatro hallazgos de diseño, la merma sobre stock completamente reservado y la desactivación de la estación de corte con órdenes en curso.
- Cubrir `produccion/defectos.py`, que está en 84 %.
- Validar en una tablet real y probar Webpay y OpenFactura en sus ambientes de integración.
- Detalle en `docs/informes/2026-11-10/`.

## 2026-11-10 — Corrección de seguridad: marshmallow (D-35)

**Qué se hizo**
- Se forzó marshmallow 3.26.2 con `override-dependencies` en `backend/pyproject.toml` y se regeneró `uv.lock`. transbank-sdk 6.1.0 declara `marshmallow<=3.26.1`, versión afectada por PYSEC-2026-1605.
- La decisión quedó registrada como D-35 en `06_DECISIONES.md` y se cerró la decisión abierta. También se agregó una nota en `03_LIBRERIAS.md`.

**Pruebas**
- pip-audit: sin vulnerabilidades conocidas.
- El SDK de Transbank se importa correctamente con marshmallow 3.26.2.
- PostgreSQL 17: 555 aprobadas, 93,44 % de cobertura. Playwright con Edge: 6 de 6.

**Pendientes**
- Confirmar Webpay con la 3.26.2 en el ambiente de integración de Transbank, porque las pruebas usan adaptadores falsos.
- Quitar el override cuando haya una versión del SDK que admita marshmallow 3.26.2 o superior.

## 2026-11-10 — Historias posteriores de la hoja de ruta

- **HU-12, HU-18, HU-20 y HU-51.** Inventario registra conteos físicos y deja los ajustes pendientes de aprobación. La aprobación se detiene si cambió el saldo contado. Compras vincula facturas recibidas a órdenes con recepción, registra pagos contra saldo neto y muestra vencimientos y cupo. Los escenarios comparan demanda, capacidad, bodega y crédito sin cambiar los parámetros operativos.
- **HU-27, HU-28, HU-52, HU-53 y HU-59.** Ventas registra cambios de fecha y cancelaciones con motivo, reevaluación y liberación del saldo reservado. Los pedidos con pagos autorizados requieren resolver la devolución antes del cambio. Los avisos usan el correo registrado y dejan el resultado del envío. Cobranza registra abonos con comprobante y muestra saldo y atraso. El CSV mensual reúne documentos emitidos de venta y facturas de compra, e identifica los RUT faltantes. El personal interno puede registrar accesos y rectificaciones tras verificar la identidad.
- **HU-29, HU-30, HU-35, HU-37 y HU-57.** Planificación propone una recalibración con al menos tres tandas completas del mismo día. El Gantt programa el saldo de hasta 30 pedidos suponiendo materiales disponibles y muestra carga y atrasos. Taller registra retazos en cm² con destino. El historial vincula avances, reservas, defectos, retazos y despachos. El costo usa el precio de la última recepción anterior al consumo y tarifas por vigencia. Las horas se calculan a partir de tandas cerradas y se muestran por separado si falta una tarifa.
- **HU-39, HU-40 y HU-49.** Despachos registra garantías y devoluciones por lote y permite vincular el documento. Las guías de despacho se encolan como DTE 52 en el ambiente de desarrollo. El courier se puede registrar manualmente o mediante `POST /api/courier/eventos/`. El cuerpo JSON lleva `evento` (UUID), `despacho` (ID), `seguimiento` y `estado`. La firma `X-Courier-Firma` es el HMAC-SHA256 hexadecimal del cuerpo con `COURIER_API_SECRETO`. `COURIER_NOMBRE` identifica al proveedor configurado. Queda conectar el adaptador del courier de la empresa y validar sus eventos.
- **HU-55 y HU-56.** El dueño puede filtrar la bitácora y consultar indicadores mensuales. Las entregas con fechas faltantes se identifican en OTIF. La utilización observada se calcula sobre tandas completas del mismo día y no mide actividad fuera del registro.
- **Verificación e instalación.** Pasaron 565 pruebas en PostgreSQL con 92,06 % de cobertura y siete recorridos en Edge. También pasaron Ruff, mypy, Bandit para severidad media o alta y la compilación del frontend. Se aplicaron ocho migraciones en el PostgreSQL local. El recorrido nuevo comprobó el conteo, la aprobación del ajuste, la bitácora y el tablero.
- **Validaciones externas.** La configuración local carece de credenciales para OpenFactura y Webpay, de un SMTP habilitado y de un adaptador de courier configurado. Se probaron la guía y los pagos en simulación, el aviso con correo en memoria y el seguimiento con eventos firmados de prueba. Queda la prueba de Taller en tablet Android.

## 2026-11-10 — Contraste de la bitácora con el código y verificación completa

**Qué se hizo**
- Se comparó la bitácora con el código: apps, rutas, migraciones, pruebas y frontend. Las 59 historias de la hoja de ruta tienen su código y sus pruebas.
- Correcciones en esta bitácora:
  - HU-13 pasa a "TERMINADA". Sus correcciones se cerraron en "Continuación de I1".
  - La entrada "Historias posteriores de la hoja de ruta" se movió al final, porque se escribió después de la revisión automática y de la corrección de marshmallow. Por eso la revisión informa 555 pruebas y la suite actual tiene 565.
  - HU-15, HU-23 y HU-26 no se nombran por número. Están en I2 (HU-15, alertas y reorden) y en I3 (HU-23 fecha sugerida y HU-26 simulación de urgencia, `planificacion/evaluacion.py`).
- Desviación registrada como D-36: el simulador y el Gantt son plantillas de Django y no islas React, y la isla del evaluador sigue siendo el placeholder de la fase 0.

**Pruebas**
- PostgreSQL 17 en Docker: 565 aprobadas, ninguna omitida (incluidas las de concurrencia). Cobertura total: 92 %.
- SQLite: 553 aprobadas y 12 omitidas por requerir PostgreSQL.
- Playwright en Edge: 7 de 7.
- Vitest: 10 aprobadas. Ruff, mypy, ESLint, tsc y `makemigrations --check` pasan.
- `/salud/` responde ok con la base de datos y Redis. El worker y beat ejecutan las tareas periódicas.

**Pendientes**
- `produccion/defectos.py` sigue en 84 % de cobertura (meta 90 %). `inventario/movimientos.py` está en 97 %, no en 100 % como dice la revisión automática.
- Decidir si se retira o se construye la isla del evaluador (D-36).
- Lo ya anotado: tablet Android real, Webpay y OpenFactura en integración, los cuatro hallazgos de diseño de la revisión automática y el repositorio git con la etiqueta `vI1`.
- Para las pruebas en SQLite hay que quitar `DATABASE_URL` del entorno. Si se deja vacía, Django no encuentra el motor de base de datos.

## 2026-11-10 — Isla React del evaluador de pedidos (CU-04 a CU-06) (TERMINADA)

Bitácora en tiempo real.

**Alcance (D-36)**
- La isla vive en el detalle del pedido, dentro de "Evaluación de entrega", para dueño y administración, mientras el pedido está pendiente o evaluado.
- "Calcular evaluación" llama a `POST /api/v1/pedidos/<numero>/evaluacion/` (01_DISENO §7). El cálculo no guarda nada: ni la fecha sugerida, ni el estado, ni la bitácora, ni reservas. Guardar la fecha sigue siendo el formulario "Evaluar fecha de entrega", y aprobar sigue siendo "Aprobar y reservar".
- Se retira el recuadro vacío de la fase 0 del inicio.

**Registro de avance**
- [backend] `apps/ventas/api_evaluacion.py`, sobre `comparar_alternativas`. Devuelve fecha, holgura, limitante explicado, faltantes con cuánto comprar, proveedores de respaldo que adelantan la entrega, entrega parcial, margen y cupo. El margen, el cupo y el costo de cada alternativa solo llegan con `cuentas.ver_costos`. Responde 401, 403, 404 (igual para un pedido ajeno y uno inexistente), 409 si el pedido no es evaluable, y 422 con el motivo si el motor no puede calcular.
- [backend] La explicación del limitante pasa a `planificacion.evaluacion.explicar_limitante()`, compartida por el detalle y la API. `ComparacionPedido` ahora incluye el limitante.
- [frontend] `frontend/src/evaluador/`: datos iniciales y respuesta validados con zod, formatos de Chile, estados de cálculo, resultado y error, `aria-busy` y región `aria-live`. Si los datos iniciales no son válidos, la isla no se monta y la página sigue con el formulario del servidor.
- [pruebas] `tests/ventas/test_api_evaluacion.py`, con 14 pruebas: cálculo sin persistir y la misma fecha que la evaluación guardada; alternativas, faltantes y entrega parcial; sin costos no hay montos; cupo excedido; solo POST; anónimo 401; operario, consumidor y cliente empresa 403; 404; 409; 422 sin tiempos vigentes; CSRF exigido; la isla solo se monta si el pedido es evaluable; el inicio sin recuadro.
- [pruebas] Vitest del evaluador: 8 pruebas en la primera versión (14 en total en el frontend). El recorrido de Edge `test_evaluacion` ahora calcula con la isla antes de guardar la evaluación.
- [verificación] PostgreSQL 17: 579 pruebas aprobadas, 92 % de cobertura, `api_evaluacion.py` al 100 %. Playwright en Edge: 7 de 7. Ruff, mypy, ESLint, tsc, Prettier y la compilación pasan.
- [navegador] Revisado en el servidor de Docker con los archivos compilados, a 800 px y a 375 px: sin scroll horizontal y sin errores de la isla en la consola. Queda un 404 previo de un recurso del navegador al abrir la página, ajeno a la isla. Para entrar se creó la cuenta local `revision.evaluador@correas.test` (dueño), que quedó desactivada.
- [corrección] La holgura cero se muestra como "Llega justo en la fecha solicitada, sin holgura" y no como "0 días de holgura". La hora usa 24 h ("10:25"), para evitar "a. m.." en el texto.
- [nota] En la suite e2e el servidor de pruebas usa el modo de desarrollo de Vite, y la CSP bloquea sus estilos en línea: las capturas desde `live_server` salen sin CSS. No afecta a las aserciones, pero para revisar el diseño hay que usar el servidor de Docker.
- [revisión] Resultado de la revisión independiente de solo lectura: sin críticos ni altos.
  - MEDIO: los materiales del pedido se calculaban 2 + k veces por evaluación (k = ofertas de respaldo).
  - MEDIO: la isla no avisaba si la fecha calculada difería de la propuesta guardada, que es la que prellena "Aprobar y reservar".
  - BAJOS: un token CSRF vencido daba un mensaje genérico; los montos negativos salían "$-12.345"; había dos regiones vivas anidadas; con 0 correas posibles se mostraba "0 de 50 correas".
  - Verificado por el revisor: permisos y 404 sin revelar pedidos ajenos, montos solo con `ver_costos`, CSRF, que el endpoint no escribe nada ni toma bloqueos, la misma fecha que `evaluar_pedido`, que no hay errores 500 alcanzables y el flujo sin JavaScript.
- [correcciones de la revisión] Aplicadas:
  - `comparar_alternativas` calcula los materiales una vez y los pasa a `_disponibilidad` y a la API (`ComparacionPedido.materiales`). Prueba nueva con tope de 25 consultas (hoy hace 23).
  - La API devuelve `fecha_sugerida`, y la isla avisa "La cola cambió" cuando difiere de la fecha calculada.
  - Un 403 sin JSON pide recargar la página.
  - Los montos negativos se muestran como "-$12.345". La plantilla `alternativas.html` sigue con el formato anterior.
  - Error en `role="alert"` y estado en `role="status"`, por separado.
  - Con 0 correas posibles dice "Ninguna correa alcanza a entregarse al …".
- [verificación final]
  - PostgreSQL 17: 581 pruebas aprobadas (16 de la API del evaluador), 92 % de cobertura, `api_evaluacion.py` al 100 %.
  - Vitest: 16 aprobadas (10 del evaluador). Playwright en Edge: 7 de 7.
  - Ruff, mypy, ESLint, tsc, Prettier y la compilación pasan.
- [pendientes]
  - `alternativas.html` muestra un margen negativo como "$-12.345".
  - El rechazo CSRF de Django responde HTML también en `/api/`; un `CSRF_FAILURE_VIEW` en JSON lo resolvería para todas las API.

## 2026-11-10 — Hallazgos de diseño de la revisión automática (A1, A2, A3, M1, M4 y M5) (TERMINADA)

Bitácora en tiempo real.

**Decisiones del usuario**
- A1, conciliación de Webpay trabada: tras varios intentos con espera creciente, el encargo pasa a revisión y se liberan su cupo y sus materiales (D-37).
- A2, boleta que no cuadraba con lo cobrado: se calcula desde el precio con IVA (D-38).
- A3, checkout público sin límite: se usa django-ratelimit (D-39).
- M5, merma sobre stock totalmente reservado: se acepta y se descuenta de la reserva del mismo pedido (D-40).
- M1, llamadas a Transbank con filas bloqueadas, y M4, estación de corte desactivada con órdenes en curso: son correcciones técnicas, sin decisión de negocio.

**Registro de avance**
- [A2] `catalogo.services.total_consumidor()` y `neto_desde_total()`. Los usan el checkout, el total del carro, el abono del consumidor y la cobranza. `facturacion.documentos.montos_boleta()` y `montos_entrega()` preparan la boleta con detalle con IVA incluido, y también la vista previa de la pantalla de documentos.
- [A2] Ejemplo verificado: 4 correas con neto $8.403 se publicaban a $10.000. Antes, el checkout cobraba $39.998, porque sacaba el IVA del neto total. Ahora cobra $40.000, y las boletas de entregas de 1 y 3 correas suman $10.000 + $30.000. La factura de empresa del mismo pedido sigue en $39.998.
- [A2] Pruebas nuevas: `tests/facturacion/test_boleta_consumidor.py`, con 4 pruebas. Incluye una propiedad con Hypothesis: neto + IVA siempre da lo cobrado, y el IVA no se aleja más de $1 del 19 %. Las suites de facturación, tienda y ventas pasan (104 en SQLite).
- [A1] `EncargoTienda.intentos_conciliacion` y `proximo_intento` (migración `tienda.0002`). La tarea posterga 5, 10, 20, 40 y 80 minutos. Al sexto fallo, `registrar_fallo_conciliacion` pasa el encargo a revisión, cancela el pedido (sale del cupo semanal), libera los materiales, deja el pago pendiente y registra `revisar_conciliacion_webpay`. Un error de dominio en un encargo no detiene la tarea.
- [M1] `iniciar_pago` y `resolver_pago` en dos fases: deciden con un bloqueo corto, llaman a Transbank fuera de toda transacción y aplican en una segunda transacción que vuelve a bloquear y revalida. Hay pruebas que fallan si Webpay se llama dentro de `atomic`.
- [A3] django-ratelimit 4.1.0 (publicada el 24-07-2023, verificada en PyPI). El POST que crearía un encargo admite `TIENDA_CHECKOUT_TASA` por IP (5/h) y responde 429. Hay un tope de `TIENDA_MAX_PENDIENTES_CONTACTO` (2) pendientes por correo o teléfono, y el teléfono se compara por sus dígitos y sin el 56. En producción la IP sale de `X-Real-IP`, y el caché es Redis.
- [M5] `Reserva.descontada`, `sin_cubrir` y `recuperada` (migración `inventario.0006`). La merma se acepta y el exceso se descuenta de la reserva del mismo pedido y material. El faltante se ve en el pedido y en Inventario y abre la alerta de compra.
- [M4] `planificacion/estaciones.py`: no se puede desactivar una estación de corte con órdenes en curso o con correas ya llegadas, y el mensaje nombra las órdenes.
- [verificación parcial] 618 pruebas en PostgreSQL. Falló una de concurrencia que el agente escribió sin poder ejecutarla: activaba Webpay real antes de crear el encargo, y en modo real el checkout exige HTTPS. Se corrigió el orden de la prueba y pasó 3 de 3 veces.
- [revisión] Revisión independiente de solo lectura: sin críticos.
  - ALTO: un retorno legítimo que confirmaba justo antes del vencimiento podía competir con la conciliación. Esta veía la transacción iniciada y cancelaba, y el pago autorizado se perdía sin rastro.
  - ALTO: cortar sin reserva dejaba el stock físico inflado y cerraba la alerta sola. El faltante pasaba en silencio a otros pedidos.
  - MEDIO: anular por completo una boleta de $10.500 con una nota de crédito daba $10.501 (pasa con cerca del 16 % de los totales).
  - MEDIO: una respuesta incompatible de Webpay dejaba el pedido con cupo y materiales tomados para siempre.
  - BAJOS:
    - no había dónde ver los encargos en revisión;
    - la tarea de alertas bloqueaba materiales en otro orden y durante toda la simulación;
    - la alerta por faltante perdía su punto de reorden;
    - el límite por IP se descontaba en un doble clic y en envíos fallidos;
    - `iniciar_pago` extendía un encargo que vencía entre fases;
    - una orden podía quedar sin estación de corte.
- [correcciones de la revisión] Aplicadas por dos agentes en paralelo y por mí (las notas de crédito sobre boleta):
  - Si Webpay autoriza un encargo ya cerrado, este pasa a revisión y queda `pago_autorizado_tras_cierre` en la bitácora. La conciliación espera 120 s después del vencimiento (`TIENDA_MARGEN_CONCILIACION_SEGUNDOS`).
  - Una respuesta incompatible recibe el mismo trato que los seis fallos.
  - La bandeja muestra "N pagos de Webpay por conciliar" con el filtro `?conciliar=1`.
  - El límite por IP solo descuenta los encargos creados. `iniciar_pago` revisa el vencimiento en la segunda fase.
  - Al cortar sin reserva, se consume primero el stock libre y solo el resto queda en `sin_cubrir`. El faltante sigue visible y con alerta hasta que una recepción de compra o un ajuste o conteo aprobado lo concilien (migración `inventario.0007`).
  - La tarea de alertas simula sin bloqueos, aplica en una transacción corta por pk y usa el máximo entre la proyección y el faltante.
  - `generar_orden` reintenta la estación de corte y avisa si hay estaciones pero ninguna activa.
  - La nota de crédito sobre una boleta se indica con IVA, y la que la completa cuadra al peso. La pantalla dice "Monto con IVA de la corrección".
- [verificación final]
  - PostgreSQL 17: 652 pruebas aprobadas, ninguna omitida (incluidas todas las de concurrencia). Cobertura total: 93 %. `consumo.py` 96 %, `reservas.py` 98 %, `movimientos.py` 97 %, `defectos.py` 98 %, `checkout.py` 95 %.
  - Playwright en Edge: 7 de 7. Vitest: 16.
  - Ruff, mypy, `makemigrations --check`, Bandit (media y alta) y pip-audit pasan.
- [instalación] La imagen de Docker se reconstruyó por la dependencia nueva. Sin eso, `web` no arrancaba (`No module named 'django_ratelimit'`). En la base local se aplicaron `inventario.0006`, `inventario.0007` y `tienda.0002`, y `/salud/` responde ok.
- [pendientes para decidir]
  - Conciliar un faltante solo hasta la cantidad recibida o contada (hoy una recepción concilia todo el faltante del material).
  - Que `Material.disponible` descuente `sin_cubrir`, para que la evaluación de pedidos lo vea.
  - Una marca de "conciliado" para los pagos de Webpay en revisión, con su acción en la bitácora; hoy un pedido reembolsado sigue en el aviso.
  - Si las correas descartadas se vuelven a cortar: hoy, un descarte sin reserva no suma faltante.
  - Una orden sin estación de corte cuando el taller no tiene ninguna estación registrada (se mantuvo por las pruebas existentes).
  - Bajo: dos envíos simultáneos desde la misma IP pueden pasar el límite por uno.
  - Confirmar con el contador el criterio de la boleta (D-38).


## 2026-11-10 — Revisión del estado actual

- El código posterior a la última entrada incorpora conciliación parcial, disponible que descuenta faltantes de corte y cierre manual de pagos Webpay en revisión. Las migraciones de Inventario 0008/0009 y Tienda 0003, junto con sus pruebas, respaldan el cambio.
- Verificación actual en entornos aislados: 679 pruebas aprobadas en PostgreSQL con 92,67 % de cobertura, 7 recorridos en Edge y 16 pruebas de frontend. El inventario y la revisión de dependencias quedaron registrados.
- Antes de producción quedan por resolver el efecto de las recepciones sobre el saldo de material ya cortado, la configuración obligatoria de correo externo y las pruebas de integraciones. El detalle y los límites están en [Validación de preproducción](VALIDACION_PREPRODUCCION.md).

## 2026-11-10 — Decisiones pendientes de los hallazgos de diseño (TERMINADA)

**Decisiones del usuario**
- Conciliar un faltante solo hasta lo recibido, con consumo diferido al recibir (D-42).
- Que el disponible descuente lo cortado sin reserva (D-42).
- Si un conteo deja el físico bajo lo reservado, el faltante pasa a la reserva del otro pedido (D-42).
- Agregar "Marcar conciliado" a los pagos de Webpay en revisión (D-37).
- Las correas descartadas se vuelven a cortar (D-43).

**Qué se hizo**
- Conciliación parcial:
  - `ConciliacionFaltante`, con origen único por recepción, ajuste o conteo.
  - Campos `conciliada_cantidad` y `repuesta` en `Reserva` (migraciones `inventario.0008` y `0009`) y `ConteoFisico.cortado_sin_existencia` (`0010`).
  - El consumo diferido se registra por reserva.
- Disponible real: `apps/inventario/disponible.py`, con una versión por lote de materiales en una sola consulta. Reemplaza a físico − reservado en todos los puntos operativos. `indicadores/comparaciones.py` sigue con físico − reservado porque es el stock inicial de la simulación (CU-27).
- Descartes: `calcular_saldos` devuelve las correas descartadas a "por cortar" en la primera estación, y el descarte ya no liquida la reserva. La PWA del taller recibe por estación las marcas `primera` y `corte` y exige la merma solo en el corte. Sin conexión, el recorte se refleja en la primera estación.
- "Marcar conciliado":
  - `tienda/conciliacion.marcar_conciliado()`, la vista `ventas:conciliar_webpay` y la migración `tienda.0003`.
  - Formulario con motivo en el detalle del pedido y bitácora `conciliar_pago_webpay`.
  - El pago sale del aviso de la bandeja.
- Costo real y rendimiento por piel: incluyen el consumo con stock libre y el diferido de las reservas del pedido.

**Revisión independiente**
- Sin críticos.
- ALTOS, corregidos:
  - `liquidar_corte` leía las reservas sin bloquearlas: una recepción concurrente dejaba reservado inmovilizado.
  - `liberar_materiales` tenía la misma carrera.

  Ahora ambos bloquean primero los materiales por pk y luego las reservas por pk. Hay 2 pruebas de concurrencia que pasan 3 de 3 veces en PostgreSQL.
- MEDIOS, corregidos:
  - un conteo exacto no se podía aprobar si otro pedido tenía la reserva; se resolvió con la decisión del usuario;
  - un conteo absorbía cortes posteriores a contarlo; ahora se rechaza si cambió;
  - el costo real no veía los consumos nuevos;
  - un descarte posterior al corte descontaba el cuero dos veces.
- BAJOS, corregidos:
  - las reservas canceladas aparecían con "faltan 0";
  - el disponible del pedido ocultaba material ya usado;
  - el recorte no se reflejaba sin conexión;
  - el formulario de conciliación aparecía a quien no podía usarlo;
  - la capacidad de bodega contaba material que ya no estaba.
- BAJO sin cambio (advertencia): `inventario.0008` pudo dejar mal reservas conciliadas con la regla anterior. La consulta de detección está en el informe del agente. En la base local devuelve 0 filas. Si aparece alguna en producción, se corrige con un conteo físico aprobado.

**Pruebas**
- PostgreSQL 17: 702 aprobadas, ninguna omitida, 93 % de cobertura.
  - `consumo.py` 97 %, `reservas.py` 96 %, `movimientos.py` 97 %, `defectos.py` 98 %, `avances.py` 94 %, `disponible.py` 100 %.
  - `indicadores/operacion.py` está en 88 %, pero no tiene meta del 90 %.
- Vitest: 17. Playwright en Edge: 7 de 7.
- Ruff, mypy, ESLint, tsc, `makemigrations --check`, Bandit (media y alta) y pip-audit pasan.
- En la base local se aplicaron `inventario.0008`, `0009` y `0010` y `tienda.0003`. Se recompiló el frontend, se reiniciaron `web`, `worker` y `beat`, y `/salud/` responde ok.

**Pendientes**
- Confirmar con el contador el criterio de la boleta (D-38).
- Un ajuste negativo directo, sin conteo, no concilia ni usa el disponible real: sigue limitado por físico ≥ reservado.
- Si un pedido tiene cortes en dos meses, su consumo diferido cuenta en cada mes del rendimiento por piel.
- Bajo: dos envíos simultáneos desde la misma IP pueden pasar por uno el límite del checkout.
- Validar el recorte y la merma por estación en la tablet Android real.


## 2026-11-10 — Calidad, islas React, seguridad, tienda y carga (TERMINADA)

Trabajo pausado a pedido del usuario para hibernar el equipo. Los cambios ya escritos quedaron en disco. Hay que retomar, verificar y cerrar.

**Terminado**
- Calidad:
  - 13 pruebas de propiedades con Hypothesis para proyección, reorden y comparación; sin defectos.
  - Prueba de etiqueta PDF con WeasyPrint real: pasa en Docker.
  - Filtro `clp` (`-$12.345`) en alternativas.
  - `CSRF_FAILURE_VIEW` en JSON para `/api/` (`apps/cuentas/csrf.py`).
  - CA-04 queda como `xfail(strict=True)` en `tests/planificacion/test_ca04_simulacion.py`: la simulación de urgencia no acepta pedidos programados (defecto real, contra CU-08).
- Auditoría de seguridad (solo lectura): sin críticos; 2 altos, 4 medios y 10 bajos.
- Simulacro de respaldo y restauración: `pg_dump` 0,56 s y `pg_restore` 1,26 s. Coinciden los conteos, las 102 migraciones y las restricciones.

**Interrumpido a mitad (revisar el estado de los archivos al retomar)**
- Islas React del simulador de urgencias y del Gantt (`frontend/src/simulador`, `frontend/src/gantt`, `apps/ventas/api_simulacion.py`, `apps/planificacion/api_programacion.py`, `config/urls.py`). Quedó escribiendo las pruebas del Gantt. Además le toca:
  - corregir CA-04, para que la simulación acepte pedidos programados, y quitar el `xfail`;
  - corregir el error de ruff I001 en `config/urls.py`.
- Protecciones de la tienda (decisión del usuario):
  - tope de 20 correas por encargo, editable y siempre menor que 50 (RN-08);
  - tope global de pendientes del 30 % del cupo semanal;
  - reservar materiales al autorizar el pago, con revisión y alerta si no alcanza.
- Corrección de los demás hallazgos de seguridad:
  - límite de ingreso por `X-Real-IP` en allauth;
  - trigger de bitácora inmutable en PostgreSQL;
  - registro de eventos de autenticación;
  - CSP de la PWA en Nginx;
  - tokens fuera de los logs;
  - sello de tiempo en el webhook del courier;
  - `url_fetcher` de WeasyPrint;
  - cookies `__Host-` e inactividad;
  - endurecimiento de Nginx;
  - `ACCOUNT_EMAIL_UNKNOWN_ACCOUNTS`;
  - imágenes fijas y healthchecks;
  - `/salud/` con Celery y `clearsessions`;
  - texto del 403.

**Pendiente después**
- Prueba de carga con 20 usuarios y 30 órdenes activas, y revisión de N+1. Necesita decidir la herramienta en `03_LIBRERIAS.md`.
- Verificación completa en PostgreSQL y Edge, reconstruir la imagen de Docker si cambian dependencias o el Dockerfile, y documentar las decisiones nuevas.

**Retomado tras la hibernación**
- Docker siguió sano. Los tres agentes detenidos revisaron sus archivos (no habían quedado cambios a medias) y terminaron.
- Islas (D-36):
  - simulador en el detalle del pedido, con `POST /api/v1/simulaciones/`;
  - Gantt con frappe-gantt y `GET /api/v1/programacion/`; la lógica pasó a `seguimiento.programacion_taller()`.
  - Las islas comparten un trozo `islas-comun-*` excluido del precache de la PWA (11 entradas).
  - 25 pruebas de la API del simulador y 13 de la del Gantt.
- CA-04: la simulación de urgencia acepta pedidos programados; `evaluar_pedido` sigue solo para pendientes o evaluados. La prueba pasa con los números del caso: CL-02 −8 días, y CL-01, CL-04 y CL-09 +2, sin quedar fuera de fecha.
- Tienda (D-44): tope de 20 correas por encargo, tope de pendientes del 30 % del cupo y reserva al autorizar el pago. Se agregaron el modelo `ParametrosTienda` y la migración `tienda.0004`.
- Seguridad (D-45): los dos hallazgos ALTOS, los cuatro MEDIOS y los BAJOS, salvo `report-to`, quedaron corregidos. Agregué `z.config({ jitless: true })` al evaluador para que no genere reportes de CSP.
- Docker:
  - Se reconstruyó la imagen (Python 3.13.18 fijado) y se recrearon `web`, `worker` y `beat` para que tomen las tareas de latido y de limpieza de sesiones.
  - PostgreSQL y Redis ahora se publican solo en `127.0.0.1`. Por eso `.env`, `.env.example` y CLAUDE.md usan `127.0.0.1`: en Windows, `localhost` se resuelve primero como IPv6 y la conexión queda colgada.
  - El primer `up` falló por una carrera al liberar el puerto 6379; el segundo intento funcionó.
- El recorrido de Edge de evaluación usa ahora la isla del simulador y revisa aparte la página de respaldo. CLAUDE.md quedó con el comando correcto de Playwright (`-m e2e --browser-channel msedge`).

**Verificación**
- PostgreSQL 17: 838 aprobadas y 5 omitidas, las de WeasyPrint, que en Docker pasan 6 de 6. Cobertura total: 93 %.
- Playwright en Edge: 7 de 7. Vitest: 34.
- Ruff, mypy, ESLint, tsc, `makemigrations --check`, Bandit, pip-audit y npm audit pasan.
- `/salud/` responde ok con base de datos, Redis y Celery.

**Roles de base de datos para producción (D-45, pendiente de aplicar)**

Hay que ejecutarlo como administrador del clúster gestionado. `correas_app` no es dueño de las tablas, así que no puede borrar el trigger de la bitácora ni modificarla:

```sql
CREATE ROLE correas_migraciones LOGIN PASSWORD '<secreto>';
CREATE ROLE correas_app LOGIN PASSWORD '<secreto>';
GRANT CONNECT ON DATABASE correas TO correas_migraciones, correas_app;
GRANT USAGE, CREATE ON SCHEMA public TO correas_migraciones;
GRANT USAGE ON SCHEMA public TO correas_app;
-- si las tablas ya existen con otro dueño: REASSIGN OWNED BY <dueño_actual> TO correas_migraciones;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO correas_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO correas_app;
ALTER DEFAULT PRIVILEGES FOR ROLE correas_migraciones IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO correas_app;
ALTER DEFAULT PRIVILEGES FOR ROLE correas_migraciones IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO correas_app;
REVOKE UPDATE, DELETE, TRUNCATE ON cuentas_bitacora FROM correas_app;
```

- `.env.prod` usa la `DATABASE_URL` de `correas_app`.
- Las migraciones se corren con la URL de `correas_migraciones`:

  ```
  docker compose -f infra/compose.prod.yml run --rm -e DATABASE_URL=<url> web python manage.py migrate
  ```
- Si una migración vuelve a crear `cuentas_bitacora`, hay que repetir el REVOKE.

**Simulacro de respaldo y restauración**
- Se hizo `pg_dump -Fc` (0,56 s, 283 KB) y luego `pg_restore` (1,26 s) en una base aparte.
- Coinciden los conteos de filas, las 102 migraciones y las restricciones: 84 CHECK, 112 UNIQUE, 103 FK y 273 índices.
- Las dos definiciones que difieren son equivalentes: PostgreSQL reescribe los casts al restaurar.
- Falta para producción:
  - un script de respaldo cifrado con copia externa (otro bucket con versionado);
  - programación y alerta;
  - retención;
  - un runbook de restauración con RPO y RTO;
  - confirmar el PITR del plan contratado;
  - repetir el simulacro con datos de I3 a I5.

**Prueba de carga (RNF-02 y RNF-03)**
- Entorno:
  - base aparte `correas_carga`, poblada con los servicios del dominio: 52 pedidos, de ellos 42 activos, 30 órdenes de trabajo con 83 lotes, 20 usuarios internos y 5 cuentas de portal;
  - Gunicorn con 3 workers y `config.settings.carga` (DEBUG=False);
  - Locust 2.47 en el mismo notebook, por red local.
- RNF-02, 20 usuarios durante 5 minutos: 2.635 peticiones, 0 errores. El p95 global fue 34 ms y el máximo 110 ms: el 100 % de las peticiones tardó 2 s o menos. Se cumple.
- RNF-03, con 30 órdenes activas: evaluar tuvo p95 de 32 ms (máximo 41 ms) y simular p95 de 33 ms (máximo 95 ms), frente a los 3 s y 5 s exigidos. Se cumple.
- N+1: no se encontró ninguno. Las consultas son constantes con pocos y con muchos registros en la bandeja de pedidos, producción, el detalle de OT, inventario, compras, el portal, el Gantt y los lotes del taller. Hay 3 pruebas nuevas de tope de consultas (`tests/produccion/test_consultas_listados.py`).
- Los scripts quedaron en `backend/tests/carga/`, con un README para repetir la prueba. La base y el contenedor de carga se eliminaron.
- Límites de la medición:
  - todo corrió en un solo equipo potente, sin Nginx, TLS ni latencia de internet;
  - el volumen de datos es el del caso, no de meses;
  - no se probó el checkout.

**Pendientes**
- ~~Que el usuario confirme dos valores que eligieron los agentes~~. Confirmados el 10-11-2026: la excepción del tope de pendientes de la tienda (D-44) y los 120 minutos de inactividad del operario (D-45).
- Aplicar la urgencia (`POST /simulaciones/{id}/aplicacion`), que exige motivo y cambia prioridades.
- Barras del Gantt por estación, lo que requiere cambiar el motor de promesa.
- Roles de base separados en producción, CSP con `report-to`, y el script y runbook de respaldo con copia externa.
- Avisar al proveedor de courier del nuevo formato de firma con sello de tiempo.
- Validar en la tablet Android real: la PWA con la nueva CSP, el recorte y la merma por estación.
- Confirmar con el contador el criterio de la boleta (D-38).
- Repositorio git y etiquetas `vI1` a `vI5`.

## 2026-11-10 — Nombre del sitio y dominio (D-46) (TERMINADA)

**Qué se hizo**
- El usuario registró `talabarteriachillan.cl`. El sitio se muestra como **Talabartería Chillán**, y la razón social Correas del Itata SpA se mantiene en los documentos tributarios.
- Nuevos `NOMBRE_SITIO`, `RAZON_SOCIAL` y `DOMINIO_SITIO` en settings, configurables por variable de entorno y documentados en `.env.example`. Las plantillas los reciben con el procesador de contexto `apps.cuentas.context_processors.marca`.
- Cambios:
  - título, encabezado y pie de `base.html`;
  - inicio e ingreso;
  - emisor del TOTP y título de la API;
  - remitente `Talabartería Chillán <no-responder@talabarteriachillan.cl>`;
  - manifiesto y título de la PWA del taller;
  - Nginx: `server_name`, certificados y redirección de `www` y HTTP al dominio principal.
- Los correos de demostración y de pruebas pasan a `@talabarteriachillan.test` (`.test` no se entrega). En la base de desarrollo de Docker se movieron los 5 usuarios del caso al dominio nuevo.
- Documentación: README, CLAUDE.md, 01_DISENO (sección de dominio) y el manual de usuario.

**Pruebas**
- 820 pruebas en SQLite, 34 en Vitest. Ruff, mypy, ESLint y tsc pasan.
- En Docker, la pantalla de ingreso y la tienda muestran "… | Talabartería Chillán", y el pie dice "Talabartería Chillán · Correas del Itata SpA, Chillán · talabarteriachillan.cl".

**Pendientes**
- Emitir el certificado de Let's Encrypt para `talabarteriachillan.cl` y `www`, y apuntar los DNS al Droplet al desplegar.
- Las cuentas que ya tienen TOTP verán el nombre anterior en su app autenticadora hasta volver a enrolarse.
- La configuración de Webpay y OpenFactura en producción debe usar la razón social y el dominio nuevos (URL de retorno https://talabarteriachillan.cl/tienda/pago/retorno).

- Informe 2 (`Informe2_Correas_del_Itata_INACAP_Marcelo_Moyano_Jose_Ravanal.docx`), 6 cambios. Ninguno toca las menciones a la empresa, que sigue siendo Correas del Itata SpA:
  - el nombre del servicio en el acuerdo de nivel de servicio;
  - una oración en la topología con https://talabarteriachillan.cl y la razón social;
  - el paso de preparación del plan de implementación;
  - el monitoreo del sitio web;
  - la configuración del servidor;
  - la renovación anual del dominio en NIC Chile.
- El informe se validó (2.455 párrafos, sin errores) y se exportó a PDF con Word: los 6 textos quedaron en las páginas 31, 37, 46, 47, 49 y 50. El original quedó respaldado como `Informe2_respaldo_antes_dominio.docx`. Se aplicaron los mismos cambios a `docs/fuentes/informe2_desarrollo.md`.

## 2026-11-10 — Revisión del sitio publicado en talabarteriachillan.cl

- El sitio ya está publicado:
  - responde por HTTPS con certificado de Let's Encrypt, vigente hasta el 08-02-2027, y con la configuración de producción (cookies `__Host-`, HSTS y CSP estricta);
  - `/salud/` responde ok con base de datos, Redis y Celery.
- Infraestructura:
  - Cloudflare queda delante del servidor y `cloudflared` entrega el dominio en `127.0.0.1:8443`.
  - Es un servidor compartido con otros sitios. La app corre con systemd: `correas-itata-web` (Gunicorn en `127.0.0.1:8003`), `-worker` y `-beat`.
- Duda revisada: con Cloudflare delante, ¿los límites por IP ven la IP real del visitante? Sí:
  - Nginx tiene `set_real_ip_from 127.0.0.1` y `real_ip_header CF-Connecting-IP`, y el puerto no está expuesto a internet, así que la cabecera no se puede falsificar desde afuera;
  - el registro de accesos muestra las IP públicas de los visitantes;
  - las peticiones que llegan desde `::1` son de los otros sitios del servidor.
- La configuración desplegada quedó en el repositorio como `infra/nginx/produccion-tunel-cloudflare.conf`. En el servidor no se cambió nada.
- `Cross-Origin-Opener-Policy` salía dos veces en las respuestas que pasan por Django, porque la enviaban Django y el `add_header` del bloque `server`. Corregido en el servidor a pedido del usuario:
  - respaldo en `/root/correas-itata.conf.respaldo-20261110-205128`;
  - se quitó solo la línea del `server`, y los 4 `location` de estáticos conservan la suya;
  - `nginx -t` pasó y se recargó Nginx.
- Verificado en el sitio publicado: ingreso, tienda, `taller.html` y el manifiesto responden 200 con una sola cabecera COOP. `/salud/` responde ok, y los otros sitios del servidor siguen respondiendo.
- El mismo cambio quedó en `infra/nginx/produccion-tunel-cloudflare.conf` y `infra/nginx/default.conf`.

## 2026-11-11 — Historias de la ampliación: sitio público, cuentas de clientes y paneles (D-47)

**Qué se pidió**
- El dueño revisó el diseño de ejemplo (`DEV---Talabarteria-Chillan-main.zip`): portada con video, catálogo con filtros, nosotros, contacto, pie con horario y botón de WhatsApp. Pidió:
  - una portada que presente la empresa y el catálogo, con el ingreso en el encabezado;
  - un catálogo configurable desde la propia página, con datos de prueba;
  - los datos de contacto, la dirección y el horario editables;
  - dos ingresos separados, uno para clientes y otro para trabajadores;
  - creación de cuenta con el formulario o con Google, normal o mayorista, donde la mayorista pide los datos de la empresa y queda pendiente hasta que el dueño la aprueba;
  - ver la portada y el catálogo sin cuenta; para comprar, iniciar sesión;
  - que cada rol llegue a su pantalla de trabajo.

**Qué se hizo (solo documentación; el código va en el incremento I6)**
- 20 historias nuevas, HU-60 a HU-79, con 63 puntos (Must 53, Should 8 y Could 2), en el módulo "Sitio público, cuentas de clientes y paneles" de `docs/requisitos/historias.md`. El backlog queda en 79 historias y 311 puntos: Must 227, Should 69 y Could 15.
- Tres requisitos funcionales nuevos en `docs/requisitos/requisitos.md`:
  - RF-18: sitio y catálogo administrables;
  - RF-19: cuentas de clientes con aprobación de mayoristas, Google y acceso separado;
  - RF-20: paneles por rol.
- Incremento I6 en `docs/04_HOJA_DE_RUTA.md`, con sus historias Must y las condiciones externas. Las historias también quedaron en `backlog-jira.csv`.
- Decisión D-47 en `06_DECISIONES.md`. Reemplaza el registro cerrado de la fase 0 (ahora vale solo para trabajadores) y la compra como invitado de HU-43 y HU-44.
- **Informe 2**: nueva sección **4.2.4, "Ampliación del alcance: sitio público, cuentas de clientes y paneles"**.
  - Incluye una introducción, la Tabla 26 con las 20 historias y su nota, y un párrafo de análisis con las reglas, los totales, el esfuerzo estimado (unas 90 h para los 53 puntos Must, con 1,7 h por punto) y las condiciones externas.
  - Las tablas 26 a 57 pasaron a ser 27 a 58, con 64 menciones renumeradas en el texto.
  - Word actualizó el índice y los números de página: 59 páginas. La sección está en la página 26 y la tabla en las páginas 27 y 28.
  - Verificación: 58 títulos consecutivos, todas las tablas mencionadas con su número nuevo, el documento valida sin errores y se revisaron las páginas renderizadas.
  - Respaldo: `Informe2_respaldo_antes_historias.docx`.
- `docs/fuentes/informe2_desarrollo.md` quedó igual que el informe: la sección nueva, las tablas renumeradas y las páginas del índice.

**Pendientes**
- Construir el incremento I6. Orden propuesto:
  1. configuración del sitio y catálogo;
  2. portada pública;
  3. los dos ingresos, las cuentas y la compra con sesión;
  4. paneles por rol;
  5. catálogo de prueba;
  6. revisión.
- Condiciones del usuario: credenciales OAuth de Google Cloud y un proveedor de correo.
- Confirmar los datos reales de contacto y los derechos de uso de las fotos y el video del ejemplo.

## 2026-11-11 — I6: sitio público, cuentas de clientes y paneles (EN CURSO)

**Fase A, terminada (dos agentes en paralelo e integración)**
- HU-60 a HU-64 y HU-79: configuración del sitio (`apps.sitio.ConfiguracionSitio`, `/sitio/configurar/`, con bitácora) y catálogo web (`Categoria`; `Producto` con categoría, descripción, publicación, orden, modo `en_linea` o `cotizar` y rango de precio; `FotoProducto`; `ColorCuero`).
  - La regla de venta en línea (HU-62) se revisa al guardar, al publicar y al leer.
  - Subida segura de imágenes.
  - Comando `cargar_catalogo_demo` con las fotos del ejemplo, todo marcado como prueba y con `--retirar`.
  - Migraciones `catalogo.0007` y `0008`, y `sitio.0001`.
- HU-69 a HU-74: accesos separados (`/ingresar/` y `/equipo/ingresar/`), registro al por menor con verificación por código o con Google, y solicitud mayorista con la bandeja del dueño (`/cuentas-mayoristas/`).
  - La compra exige sesión y el carro se conserva.
  - "Mi cuenta" muestra los encargos y los datos de entrega.
  - Migraciones `cuentas.0005`, `tienda.0005` y `ventas.0010`.
- Integración:
  - rutas de `sitio` y `catalogo-web`, y `/media/` en desarrollo;
  - procesador de contexto `sitio`;
  - la tienda y la cotización solo ofrecen `variantes_en_linea`;
  - `cargar_caso` deja las correas en la categoría "Correas" y no toca productos de prueba ni colores sin cuero;
  - Pillow declarado (D-48).
  - Las pruebas de la tienda usan un fixture que deja el catálogo de prueba a la venta en línea.
- Pruebas: 1.001 en SQLite (26 omitidas, de PostgreSQL). Ruff y mypy pasan.

**Fase B, en curso:** portada pública con el diseño del ejemplo, encabezado y pie comunes, menú agrupado, páginas legales y SEO (HU-65 a 68 y 78), más los paneles por rol (HU-75 a 77).


## 2026-11-11 — I6: inicio de la continuación de Fase B (HU-65 a HU-68)

**Revisión y cambios locales**
- Se revisaron las historias nuevas, la bitácora, las rutas públicas, la configuración y el servicio de catálogo. Fase A ya estaba implementada; las vistas públicas existían pero apuntaban a plantillas ausentes.
- Se agregaron las plantillas de portada, catálogo con filtro por categoría, Nosotros, contacto, privacidad, términos y sitemap XML. Comparten navegación pública, contacto y horario desde ConfiguracionSitio.
- Las tarjetas usan el servicio de catálogo existente: solo muestran productos publicados, precios públicos y acceso a tienda o consulta según la regla de venta en línea.
- La portada admite imagen o video con controles, sin reproducción automática. Los textos configurados se escapan; los legales usan el formateador seguro existente.
- Se añadieron metadatos básicos de descripción, Open Graph y canonical. No se redactaron ni cambiaron condiciones legales.

**Verificación ejecutada**
- `python -m pytest tests/sitio -q --basetemp=.pytest-publico-2`: 77 pruebas pasan, incluidas 9 nuevas para páginas anónimas, métodos permitidos, filtros, productos ocultos, escape de textos, contacto, robots y sitemap.
- Ruff check y format del archivo nuevo: pasan.
- `npm run build`: pasa y genera las utilidades de las nuevas plantillas.
- Se usó el Python de .venv directamente y una carpeta temporal del proyecto por restricciones de escritura del entorno.

**Pendientes para cerrar las historias y el incremento**
- Revisión visual en navegador y tablet, y comparación con el diseño de referencia; estas plantillas son una primera implementación funcional.
- Integrar encabezado y pie públicos con el resto de las pantallas (tienda y cuentas), navegación agrupada HU-78 y paneles HU-75 a HU-77.
- Completar SEO por página (títulos Open Graph específicos y comprobación de noindex interno), pruebas generales y comprobaciones restantes de la definición de terminado.
- No se desplegó ni se modificaron datos de producción. I6 permanece EN CURSO.

## 2026-11-11 — I6: paneles por rol y menú por áreas (HU-75 a HU-78)

**Implementación local y pruebas funcionales**
- HU-75: al ingresar, el operario llega directamente a `/produccion/taller/`. La raíz con sesión de operario también muestra el taller. Incluye el lector QR y los lotes que aún tienen trabajo pendiente en sus estaciones activas; excluye lotes terminados, pedidos sin avance permitido y estaciones de otros responsables. La plantilla no expone clientes, precios ni costos.
- El listado del operario reutiliza `calcular_saldos`, incluye los descartes para determinar lo pendiente y usa cuatro consultas independientemente del número de lotes (probado con once lotes).
- HU-76: panel del día con pedidos por revisar, despachos, entregas por confirmar, documentos por resolver, cobranza vencida, recepciones, alertas, pagos por conciliar y pedidos pagados sin material.
- HU-77: panel del dueño con propuestas, solicitudes mayoristas, ajustes, compras y conflictos recientes; indicadores de OTIF, carga, atrasos, ventas netas y faltantes. Incluye el panel del día para acceder a las tareas operativas.
- Se conectaron las consultas ya existentes de `apps/cuentas/paneles.py` a la vista de inicio y a una plantilla compartida de tarjetas, con enlaces al recurso correspondiente y estado expresado en texto.
- HU-78: navegación de trabajadores agrupada en Ventas, Producción, Abastecimiento, Indicadores y Configuración mediante controles `details/summary` utilizables sin JavaScript. Cada enlace conserva su permiso; visitantes y clientes no reciben grupos internos.
- Los paneles y el lector se sirven con `never_cache`. Los roles de clientes no ejecutan las consultas de paneles internos.
- Se corrigió una colisión de contexto entre los grupos del menú y los grupos del plan de corte, detectada por la batería completa.
- Las pruebas de expiración y revocación ahora comprueban una ruta protegida del taller: la raíz es pública desde HU-65 y puede responder 200 después de cerrar la sesión. Se mantiene la comprobación de sesión cerrada y redirección desde recursos protegidos.

**Verificación ejecutada**
- Backend completo en SQLite: **1.025 pruebas pasan, 26 omitidas y 10 E2E excluidas**. Las omitidas requieren PostgreSQL o Pango/WeasyPrint.
- 15 pruebas específicas de paneles: roles, permisos negativos, conteos de pedidos, enlaces, aislamiento de información comercial, consultas constantes, OTIF completo y a tiempo, ventas netas que descuentan notas de crédito y excluyen guías, rechazos y otros períodos.
- Ruff: `check apps tests` sin errores; formato de los archivos nuevos y modificados revisado. Mypy: 196 archivos sin errores.
- Frontend: ESLint, TypeScript, 34 pruebas Vitest y build pasan.
- Edge/Playwright: **5 recorridos pasan**: tres nuevos (dueño a 390×844, administración y operario a 800×1280), inventario/conteo/bitácora/tablero, y planificación/evaluación/simulación.
- Se adaptaron los recorridos existentes al menú agrupado. El de evaluación ahora usa el build local en vez de depender del servidor de desarrollo de Vite.
- Las pruebas de navegador se ejecutaron fuera del aislamiento, ya que el inicio del driver de Playwright quedaba bloqueado dentro de él. Las capturas están en `backend/evidencia/i6/panel-dueno.png`, `panel-administracion.png` y `panel-operario.png`; se revisaron visualmente y no hay desbordamiento horizontal.

**Estado y límites**
- HU-75 a HU-78 quedan implementadas y verificadas localmente; I6 continúa EN CURSO. Esta ejecución no mide cobertura ni cierra toda la definición de terminado del incremento.
- Falta completar la integración del encabezado y pie públicos en tienda/cuentas y el SEO por página, revisar el sitio público contra la referencia y validar en una tablet física.
- Permanecen las condiciones externas de Google, correo y confirmación de contenido real. Los conflictos muestran los últimos siete días porque todavía no tienen estado de resolución; las compras por aprobar se representan mediante alertas abiertas sin orden en trámite, como en las consultas existentes.
- Sin migraciones nuevas, commits ni despliegue; no se modificaron datos de producción.


## 2026-11-11 — Revisión de lo pendiente para desplegar I6

- Revisión independiente y acotada, sin correcciones funcionales ni despliegue. Detalle y huellas de archivos en `docs/VALIDACION_PREPRODUCCION.md`, sección de revisión I6.
- El estado local cambió desde la validación previa. Hallazgos: layout público faltante, entrada Vite pública inexistente, configuración/servicio de media incompleto, parámetros de correo sin conectar y límite Nginx de 10 MB incompatible con video de 20 MiB.
- Pruebas focalizadas actuales: 13 fallos / 11 aprobadas. Parte de los fallos de panel corresponde a expectativas previas ante las nuevas redirecciones y títulos; no se clasifica toda redirección como regresión.
- Settings productivos sintéticos pasan check --deploy (dos comprobaciones silenciadas), pero se reproducen bucket/endpoint S3 nulos, SMTP por defecto y entrada Vite ausente. Modelos sin migraciones por generar; migraciones aplicadas en producción desconocidas.
- Conclusión: CON BLOQUEADORES. No publicar esta copia hasta cerrar los hallazgos y validar la versión estabilizada. Sin acceso ni cambios al servidor; condiciones reales de producción no verificadas.


## 2026-11-11 — Contraste del informe y cierre local de pendientes técnicos de I6

**Autorización y alcance**
- El usuario pidió continuar la construcción local después de comprobar lo pendiente y dejar sus confirmaciones para el final. No se desplegó ni se modificaron datos reales.
- Se contrastó Informe 2 (fuente Markdown §4.2.4), backlog, bitácora y código. Las 20 historias coinciden en ID/historia/criterio: 63 puntos, Must 53, Should 8, Could 2. La validación anterior correspondía a otro estado de las plantillas.

**Qué se completó**
- Se comprobó que las páginas públicas actuales heredan el layout común y que existe la entrada pública de Vite; ya no aplican los dos bloqueos de archivos faltantes.
- SMTP configurable mediante variables de entorno; producción rechaza consola, memoria, archivo y descarte. Se deja al usuario elegir proveedor y aportar credenciales; la app local y sus pruebas no necesitan ese dato.
- MEDIA_ROOT configurable, con ruta productiva coherente con Nginx. Volumen persistente `archivos` de Compose: web con escritura y Nginx con lectura.
- Spaces con OPTIONS explícitas (bucket, endpoint HTTPS, región y credenciales), URL path-style y CSP que admite solo el origen configurado para imagen/video. Pruebas sin contactar el bucket.
- Nginx: 32 MiB solo en el formulario de configuración para video y las dos imágenes, sin ampliar el resto de rutas.
- `.env.example`, exclusiones de Docker, inventario de dependencias y decisión técnica D-49 actualizados.
- Guía `docs/DESPLIEGUE_I6.md`: configuración y secuencia de respaldo/migraciones/build/estáticos/reinicio/verificación/reversión, sin ejecutarla en producción.
- Pruebas de navegador adaptadas a los nuevos títulos, menú móvil y catálogo publicable HU-62. Todas usan build compilado, sin depender del servidor Vite de desarrollo.

**Verificación final ejecutada**
- Backend: **1.075 pasan, 26 omitidas, 12 E2E excluidas**, cobertura **93,67 %**. Motores y servicios críticos comprobados superan 90 %; detalle en VALIDACION_PREPRODUCCION.md y JSON en backend/evidencia/i6/cobertura.json.
- Frontend: **42 pruebas**, build, ESLint y TypeScript pasan. Ruff, mypy (196 archivos), Bandit alto, modelos sin migraciones pendientes y estructura Compose pasan. check --deploy sintético pasa con dos comprobaciones silenciadas.
- Navegador Edge: **12 recorridos comprobados** en ejecuciones de regresión y repetición de tres casos corregidos, incluidos pago simulado y 50 cortes sin duplicados. Las cinco verificaciones de sitio/paneles pasan; capturas revisadas sin desbordamiento en teléfono/tablet/escritorio comprobados.

**Pendiente al volver el usuario**
- Proveedor/remitente y credenciales de correo; probar entrega real. OAuth de Google si se habilita ese ingreso.
- Datos de contacto y contenido reales, textos legales y derechos de fotos/video.
- Aclarar la redacción de MFA: sección de seguridad del informe y código exigen dueño/administración; §4.2.4 habla de trabajadores en general. Se mantiene la política vigente y no se cambia el Word sin esa decisión.
- Tablet física y verificaciones del servidor (rutas/permisos/medios, PostgreSQL, PDF, respaldo/restauración y plan de migraciones real). Auditoría actual de vulnerabilidades no repetida.
- Estado: correcciones técnicas locales implementadas; I6 pendiente de condiciones externas y aceptación. Sin commits ni despliegue.


## 2026-11-11 — Base separada con artículos del ejemplo (HU-79)

- A petición del usuario se revisó DEV---Talabarteria-Chillan-main.zip (la carpeta interna coincide con ese nombre), el HTML y el cargador existente de artículos/fotos.
- Se creó y pobló `backend/datos_demo/catalogo.sqlite3`: 15 artículos publicados y marcados de prueba, ocho categorías y 15 fotos con miniaturas. Cuatro correas admiten compra simulada; once artículos del ejemplo se cotizan. Portada y Nosotros tienen imágenes y video de demostración. Incluye las 48 variantes y datos sintéticos del caso para probar la operación.
- Settings `config.settings.demo` aislados: no leen .env; SQLite y media separados, sin Redis ni servicios reales, cookies diferenciadas y simulaciones de pagos/documentos. No se asignan contraseñas compartidas ni se desactiva MFA.
- Comando `preparar_demo` limitado a esa base; ejecuta migraciones y cargadores idempotentes. Script `iniciar-demo.ps1` para volver a preparar/abrir la demo en 127.0.0.1:8010. Datos y medios excluidos de Git/Docker. Aviso visible de demostración local.
- Se repitió la preparación sin duplicados: 15 productos, 15 fotos y ocho categorías. Portada/catálogo/Nosotros/contacto respondieron 200 y las 15 fotos se sirvieron correctamente. Edge verificó carga de las imágenes; captura en backend/evidencia/i6/catalogo-demo-cargado.png.
- Pruebas negativas de protección de otras bases y pruebas existentes del catálogo demo verificadas; Ruff y mypy pasan. Guía: docs/DEMO_LOCAL.md. No se modificó la base habitual ni producción.


## 2026-11-11 — Preparación de Gmail y acceso Google

- El usuario confirmó talabarteria.chillan87@gmail.com como correo de empresa y pidió agregar Gmail/Google. Se agregó CUENTA_GOOGLE_EMPRESA y CORREO_CONTACTO configurables; valores iniciales y contacto de la demo actualizados por servicio con bitácora.
- Perfil CORREO_PROVEEDOR=gmail: defaults SMTP Gmail/587/STARTTLS y remitente asociado. Producción exige la credencial de aplicación cuando se selecciona Gmail. Se conserva correo simulado en la demo aislada.
- Plantilla sin secretos en docs/plantillas/google.env.example y guía docs/GOOGLE_GMAIL.md con referencias oficiales y callbacks de producción/desarrollo.
- Comando comprobar_google para informar configuración sin mostrar claves, conectarse ni enviar mensajes. OAuth de clientes conserva scopes de identidad y separación de trabajadores.
- 108 pruebas focalizadas pasan (configuración productiva, sitio, registro y accesos separados); Ruff y mypy pasan (198 archivos). Configuración probada con credenciales ficticias; no hay entrega real ni OAuth real verificados.
- Se comprobó la cuenta correcta en Gmail del navegador de ChatGPT y se abrió Google Cloud allí. La aceptación de condiciones, creación de proyecto/credenciales y prueba de envío permanecen pendientes del usuario. Sin contraseñas guardadas en el código ni cambios en producción.


## 2026-11-11 — Proyecto de Google Cloud creado con autorización

- Creación autorizada expresamente por el usuario y verificada en la consola: Talabarteria Chillan, ID academic-timing-514415-d3, número 604621564403, cuenta talabarteria.chillan87@gmail.com. Sin activar facturación ni servicios de pago.
- Se prepararon los campos de Google Auth Platform (nombre, soporte/contacto y audiencia externa de prueba). Falta aceptar la política de datos y crear el cliente OAuth web; se pidió confirmación específica antes de esa acción y la generación de credenciales persistentes.
- No se generaron ni copiaron secretos ni se habilitó envío real de Gmail. La ventana de ChatGPT queda en el paso de política; evidencia visual oauth-politica-pendiente.jpg.

### 2026-11-11 — OAuth Google configurado y probado localmente
Con autorización del usuario se creó el cliente OAuth web, se aceptó la política de APIs y se registraron ambos callbacks. Audiencia en prueba, cuenta empresarial como usuario de prueba y permisos de identidad únicamente. Credenciales en archivo local excluido del repositorio. El flujo real regresó al formulario de registro; se integró su diseño y se conservó la aceptación manual de privacidad. Perfil local aislado con datos demo y pagos simulados. Se prepararon configurar-gmail.ps1 y el perfil gmail_local para ingreso privado de contraseña de aplicación. Pendientes del usuario: verificar identidad en Google, generar esa contraseña y aceptar privacidad si desea completar el registro. Ningún correo real enviado ni despliegue realizado. Validación: 28 pruebas aprobadas y Ruff sin errores en los archivos comprobados.

### 2026-11-11 — Credencial Gmail local incorporada
Por instrucción explícita del usuario se guardó la contraseña de aplicación en .env.gmail.local, excluido del repositorio. Django check del perfil gmail_local sin incidencias. La verificación SMTP no pudo confirmar autenticación: la conexión terminó con SMTPServerDisconnected. No se enviaron correos. Sigue pendiente comprobar entrega y autenticación desde una red que permita SMTP.

### 2026-11-11 — Pruebas Gmail y Google: diagnóstico SMTP confirmado
52 pruebas aprobadas de configuración de producción, registro de clientes y configuración del sitio. Ruff sin errores y Django check del perfil gmail_local sin incidencias. SMTP 587 y 465 alcanzan la autenticación pero smtplib.login termina desconectado. Diagnóstico explícito AUTH LOGIN sobre STARTTLS 587: TLSv1.3 negociado, desafío inicial 334, identificador 334 y contraseña rechazada con código SMTP 535. Por tanto la conectividad segura funciona; la credencial suministrada no fue aceptada para la cuenta configurada. No se enviaron mensajes ni se modificó producción. Pendiente reemplazar la contraseña por una contraseña de aplicación válida y repetir autenticación/entrega.

### 2026-11-11 — Clientes pueden regresar al inicio con sesión
Corregida la portada: consumidores y clientes empresa pueden abrir el inicio público sin perder su sesión. El equipo conserva sus pantallas de trabajo. Se añadieron regresiones para ambos roles de cliente y se verificaron las páginas públicas, menú de trabajadores y registro: 58 pruebas aprobadas. Ruff sin errores en los archivos modificados. Reiniciar el servidor local iniciado con --noreload para aplicar el cambio.

### 2026-11-11 — Retorno del cliente tras iniciar sesión
El enlace Ingresar del encabezado público conserva la ruta actual y sus filtros mediante next. Correo/clave y Google mantienen ese destino usando la validación de allauth; URLs externas son rechazadas. Sin destino previo, consumidores y clientes empresa vuelven a la portada al ingresar. Se conserva el registro mayorista y los destinos del equipo. Regresiones de acceso con clave, Google, filtros, encabezado y rechazo de redirección externa.
# HU-80 — Plan de implementación de protección de datos y Google

Fecha: 11-11-2026. Solicitud: crear la historia y registrar los pasos para cubrir las brechas detectadas. **Estado: planificación registrada; no implementado por esta entrada.** Historia: `docs/requisitos/historias.md`, HU-80, CA-80.1 a CA-80.8. Extiende HU-59, HU-67 y HU-69. Los puntos y la fecha de entrega quedan pendientes de estimación.

Base existente: registro con aceptación de privacidad y fecha; política pública editable todavía con texto inicial de borrador; OAuth de identidad sin almacenamiento de tokens; roles separados; acceso y rectificación parciales en ventas. Estas piezas se reutilizarán sin atribuirles cobertura completa.

## Secuencia de trabajo pendiente

1. [ ] **Inventario y reglas aplicables (CA-80.1, 7, 8).** Mapear datos de Usuario, SocialAccount y su extra_data, clientes empresa/consumidores, pedidos, correo, bitácoras, archivos y respaldos. Registrar finalidad, fundamento, destinatarios, ubicación, conservación y responsable. Verificar en fuentes oficiales la normativa vigente y las políticas Google al comenzar y antes de publicar; separar la Ley 19.628 del régimen previsto por la Ley 21.719 y comprobar cualquier cambio de vigencia publicado. Entregable: inventario y matriz inicial de brechas.
2. [ ] **Política versionada (CA-80.1).** Preparar texto específico para Google Sign-In y Gmail, derechos y transferencias; identificar datos empresariales que falten. Construir borrador/publicación, versión, fecha e historial inmutable de textos publicados. No sobrescribir textos aprobados ni publicar el borrador automáticamente. Entregable: modelo, migración y página pública con versiones.
3. [ ] **Evidencia de aceptación (CA-80.2).** Vincular cada aceptación a una versión publicada, fecha, usuario y método. Adaptar registro por correo y Google; prever usuarios antiguos con versión desconocida y cambios que requieran nueva información o consentimiento. Separar opciones voluntarias de los tratamientos necesarios. Entregable: migración no destructiva, formularios y pruebas de aceptación, rechazo y transición de cuentas existentes.
4. [ ] **Solicitudes de derechos (CA-80.3, 4).** Ampliar la funcionalidad de ventas a los titulares de cuentas y consumidores. Crear recepción, comprobante, estados, asignación, vencimientos según regla vigente, verificación proporcional de identidad y respuesta fundada. Habilitar seguimiento en Mi cuenta y canal alternativo. Preparar exportación protegida y caducidad de descargas; evitar datos de terceros. Entregable: servicio, formularios, bandeja de atención y pruebas de permisos, plazos y aislamiento.
5. [ ] **Cierre de cuenta y desvinculación Google (CA-80.5, 6).** Diseñar confirmación y reautenticación, impedimentos justificados, tratamiento de pedidos pendientes, revocación de sesiones, anonimización y conservación legal. Asegurar un acceso alternativo verificado antes de desvincular cuando se conserve la cuenta. Probar que un OAuth posterior no reabra una cuenta cerrada de manera indebida. No ejecutar cierres o eliminaciones reales durante el desarrollo. Entregable: flujos y pruebas de sus excepciones.
6. [ ] **Conservación y limpieza (CA-80.5, 7).** Definir tabla de plazos por categoría, fundamento, inicio del cómputo y excepciones. Implementar simulación previa de limpieza, ejecución idempotente y registro mínimo de resultados sin copiar datos eliminados. Diseñar expiración de respaldos y reaplicación de supresiones al restaurar. Entregable: procedimiento y tarea probada con datos sintéticos; ejecución productiva pendiente de reglas aprobadas.
7. [ ] **Google y proveedores (CA-80.1, 6, 7).** Revisar minimización de extra_data, secretos y permisos; documentar datos enviados en correos y evitar información innecesaria. Inventariar Google, hosting, pago, documentos y despacho, sus contratos y transferencias. Preparar la URL de privacidad, dominio y requisitos de publicación OAuth que correspondan. Mantener el modo de prueba hasta cerrar estos puntos; no cambiar contratos o permisos externos por esta planificación.
8. [ ] **Incidentes y operación segura (CA-80.7).** Definir responsable, canal, detección, contención, evaluación, evidencias y notificación cuando corresponda. Revisar HTTPS, cookies, permisos, registros sin secretos y protección de datos en reposo. Realizar ejercicio simulado y documentar recuperación. Entregable: procedimiento y evidencia del ejercicio; el protocolo de notificación no se sustituye por una bitácora técnica.
9. [ ] **Pruebas y documentación (CA-80.8).** Ejecutar pruebas de cuenta propia/ajena, roles internos, correo/Google, versiones, derechos, descargas caducadas, cierre, desvinculación y limpieza/restauración. Actualizar el Informe 2 y anexos pertinentes con matriz obligación → criterio → código o procedimiento → prueba → evidencia → estado. Incorporar fuentes oficiales y fecha de revisión; actualizar historias, requisitos y decisiones afectadas. No afirmar cumplimiento total por tener una casilla o por pasar pruebas.
10. [ ] **Cierre empresarial y publicación (CA-80.8).** Resolver las decisiones pendientes que se indican abajo; obtener revisión jurídica del texto y procedimientos, cerrar hallazgos y comprobar configuración pública. Separar la entrega local de cualquier despliegue. La publicación y los cambios externos que requieran autorización se dejan para el final.

## Decisiones pendientes de la empresa, para el final

- Confirmar identificación y contacto del responsable, persona que atenderá derechos e incidentes y canal de atención.
- Validar finalidades, fundamentos, plazos de conservación, excepciones y proveedores realmente contratados, con revisión jurídica.
- Aprobar el texto definitivo, procedimientos y condiciones de transferencias; completar las aceptaciones contractuales o cambios de Google que requieran intervención del titular de la cuenta.
- Autorizar la publicación una vez que el resultado local y las evidencias sean revisables. La aprobación de esta historia no equivale a aprobar esos actos.

Dependencia funcional separada: Gmail rechazó la credencial disponible con SMTP 535. Para probar entrega real hará falta una contraseña de aplicación válida y un envío de prueba expresamente autorizado; esto no bloquea construir ni probar localmente los controles anteriores con correo simulado.

Fuentes a verificar durante la implementación: Ley 19.628 (https://www.bcn.cl/leychile/navegar?idNorma=141599), Ley 21.719 (https://www.bcn.cl/leychile/navegar?i=1209272), política de datos de APIs Google (https://developers.google.com/terms/api-services-user-data-policy) y políticas OAuth (https://developers.google.com/identity/protocols/oauth2/policies).


### 2026-11-11 — HU-80 incorporada al Informe 2
Se agregó la sección 4.2.5 a la fuente Markdown y al Informe2_Correas_del_Itata_INACAP_Marcelo_Moyano_Jose_Ravanal.docx. Incluye historia, CA-80.1 a CA-80.8, alcance, brechas y secuencia de implementación. Backlog de 80 historias; HU-80 sin estimar, los 311 puntos previos no la incluyen. Se añadieron referencias Google y se conservó Informe2_respaldo_antes_HU80.docx. Verificación estructural aprobada. La renderización no pudo ejecutarse porque falta LibreOffice; queda pendiente revisión visual y actualización del índice/paginación en Word. No se declara maquetación final validada.

### 2026-11-11 — Nueva credencial Gmail verificada
Tras el ingreso privado de una nueva contraseña por el usuario, autenticación SMTP Gmail con STARTTLS y AUTH LOGIN correcta: código 235. No se enviaron correos. Queda superado el rechazo 535 anterior. Se corrigió el aviso fijo de preparar_demo para distinguir correo simulado de SMTP real; pagos y documentos siguen simulados. Ruff sin errores en el comando modificado.
# 2026-11-11 — HU-80 controles técnicos locales

Se construyó `apps.privacidad`, con seis migraciones aplicadas exclusivamente a la base demo después de guardar un respaldo SQLite consistente. El avance reemplaza el estado de «solo planificación» de la entrada anterior; la historia no se declara cerrada jurídicamente.

Implementado:

- Política versionada publicada por el dueño, huella del texto, historial público y evidencia inmutable; prueba de ejemplo marcada como demostración y excluida de entornos no demo.
- Registro por correo y Google con token firmado de la versión informada, rechazo de versión cambiada y evidencia de método/fecha. Las cuentas anteriores no reciben una versión inventada; ven aviso para revisar.
- Centro de derechos por titular, comprobante e idempotencia, vencimiento explícito y señal de atraso, bandeja del dueño, identidad verificada, respuesta fundamentada, historial y control de edición concurrente. Recepción externa por el dueño sin vinculación automática por correo.
- Exportación JSON de cuenta por lista positiva, sesión autenticada, diez minutos, un uso, sin archivo persistente y sin caché. Los datos adicionales sujetos a revisión se tramitan mediante solicitudes.
- Cierre confirmado que bloquea con pedidos pendientes, desactiva y seudonimiza la cuenta, invalida sesiones y retira acceso Google; conserva documentos y evidencia. Huella HMAC impide reapertura automática. No se permite reactivar desde la administración habitual.
- Desvinculación de Google con acceso alternativo verificado; minimización de perfil. Guardia adicional de identidad reciente para Google sin contraseña, pues allauth no cubre ese caso con la misma exigencia que cuentas con contraseña.
- Inventario de proveedores/tratamientos y registro de incidentes/simulacros con validaciones y bitácora, disponibles al dueño en administración. Comandos de diagnóstico y limpieza simulable de enlaces vencidos. Procedimientos, matriz de trazabilidad y pendientes en `docs/PRIVACIDAD_HU80.md`.
- Fuente Markdown del Informe 2 actualizada con el avance técnico; el Word no se volvió a generar en esta implementación y sigue pendiente de sincronización/maquetación.

Verificación: suite completa con **1105 aprobadas, 26 omitidas y 12 E2E excluidas**, cobertura **92,63 %**. Después se ampliaron los recorridos web y se ejecutaron **22 pruebas específicas aprobadas**; cobertura acumulada **93,50 %**, módulo privacidad **96 %**, servicios de privacidad **96 %**. Ruff sin errores, mypy sin incidencias en 66 archivos, Bandit sin hallazgos en el módulo, Django check correcto y sin migraciones pendientes de generar. La prueba visual confirmó política, versión y canal de contacto; evidencia en `backend/evidencia/hu80/politica-local.png`. El servidor temporal de comprobación fue detenido; el servidor del usuario no se reinició.

Límites y pendientes: PostgreSQL y sus triggers requieren verificación en ese motor; las pruebas omitidas incluyen concurrencia real y bibliotecas PDF ausentes. No se verificó infraestructura productiva ni se ejecutaron envíos de correo. La eliminación general de datos comerciales y expiración/reaplicación de supresiones en respaldos no se automatizan sin reglas aprobadas: se documentó el procedimiento y se conserva como pendiente operativo. Falta completar política definitiva, responsables, fundamento por tratamiento, plazos, proveedores, contratos, transferencias y revisión jurídica; registrar el ejercicio operativo y configurar la política pública en Google. No se activaron servicios externos ni se desplegó.


### 2026-11-11 — Documento de definiciones empresariales HU-80
Creado docs/DEFINICIONES_EMPRESA_HU80.md, documento para completar con contexto del sistema, Google Sign-In y Gmail, diferencia entre demo y producción, controles construidos y pendientes, decisiones de empresa, conservación, derechos, proveedores, seguridad, revisión jurídica y publicación. Incluye campos de respuesta y hoja de seguimiento. No se registraron aprobaciones ni se cambiaron reglas o configuraciones por crear el documento.

### 2026-11-11 — Copias actualizadas de informes 1 y 2
Se generaron copias independientes en C:/proyectos/Nueva Empresa/Informes_actualizados_2026-11-11, en Word, PDF y fuentes Markdown. Informe 1 incorpora ampliación I6 y HU-80 con trazabilidad y separación de la línea base inicial. Informe 2 sincroniza privacidad implementada, estado OAuth/Gmail, tabla HU-80 y evidencia local de pruebas. Se preservaron los originales, las 10 y 16 figuras y las 66 y 58 tablas respectivas; comprobados los recursos gráficos por huella. Índices actualizados y PDF exportados con Microsoft Word: 71 y 61 páginas. Renderizados los PDF para revisión visual de láminas y páginas nuevas. Se mantienen pendientes empresariales, jurídicos y productivos sin presentarlos como cumplimiento concluido.


## 2026-11-11 — HU-80, complemento de decisiones revisadas

Solicitud: mejorar código, informes y bitácora a partir de «Decisiones de la Empresa HU-80 (Revisadas)2.pdf». Se conserva como antecedente empresarial y no como acreditación jurídica o documental de RUT, domicilio, proveedores o infraestructura.

Construido:
- Declaración obligatoria de 18 años o más para correo/Google y nuevas solicitudes mayoristas; fecha persistida sin fecha de nacimiento, sin rellenar cuentas anteriores.
- Bloqueo del cierre por saldos pendientes calculados por cobranza, incluidos pedidos entregados; se mantienen pedidos, pagos y DTE.
- Aviso de cierre transaccional, envío después del commit, reintento con bloqueo de fila y eliminación del destinatario tras envío confirmado. Fallo SMTP no revierte el cierre; posible duplicado si se interrumpe después de aceptar SMTP y antes de guardar confirmación.
- Comando `reconciliar_privacidad`: exportación firmada sin identificadores originales; simulación predeterminada; entorno y compatibilidad HMAC obligatorios; aplicación explícita y transaccional por correo/Google; bloqueos de cuentas ausentes; repetición sin reactivar accesos; rechazo de cuentas internas.
- Comandos `reenviar_avisos_cierre` (sin envíos por defecto) y `comprobar_privacidad` con contador de avisos pendientes.
- Migraciones aditivas cuentas/0006 y privacidad/0007; fuentes de ambos informes, criterios de HU-80 y procedimiento operativo actualizados.

Validación: suite completa 1.119 aprobadas, 26 omitidas y 12 E2E excluidas en 68,44 s. Nueve pruebas específicas del complemento aprobadas, incluida comprobación de saldo de un pedido entregado con líneas reales. Pruebas de correo en memoria, sin servicios externos. Mypy aprobó 48 archivos del alcance cuentas/privacidad. Las omisiones requieren PostgreSQL o Pango. La cobertura no se volvió a medir. Los controles locales no acreditan cumplimiento integral.

Pendiente empresarial/operativo: política definitiva y respaldo de datos empresariales; contratos y transferencias; plazos y excepciones de conservación; revisión jurídica; custodia externa, programación y verificación de actualidad del registro de cierres; monitoreo y plazo máximo de avisos fallidos; simulacro real de restauración y concurrencia PostgreSQL. Un archivo firmado no garantiza que incluya el último cierre. No se ejecutaron correos reales, purgas comerciales, cambios en Google Cloud ni despliegues productivos.

Aplicación local: respaldo SQLite consistente creado antes de migrar; cuentas/0006 y privacidad/0007 aplicadas correctamente a `datos_demo/catalogo.sqlite3`. Django check y makemigrations --check sin incidencias; Ruff y Bandit del alcance aprobados. Los originales Word se conservan; las copias mantienen 66/58 tablas y 10/16 figuras respectivamente.

Verificación final del complemento: 53 pruebas de privacidad, registro y controles adicionales aprobadas después de incluir la declaración de edad en la exportación del titular. Por preferencia expresa del usuario, las siguientes actualizaciones de informes se realizan mediante código y sin automatizar Word.


## 2026-11-11 — Despliegue autorizado de la demo HTTPS

Se publicó la revisión local en el servidor existente de `talabarteriachillan.cl`, afectando únicamente los servicios `correas-itata-web`, `correas-itata-worker` y `correas-itata-beat` y la configuración Nginx del sitio. El usuario autorizó expresamente copiar las credenciales OAuth/Gmail y descargar a su equipo las credenciales sintéticas de prueba, que no se incorporan a la documentación ni al repositorio.

El perfil nuevo `config.settings.demo_servidor` hereda producción con DEBUG desactivado, redirección HTTPS y cookies Secure. Usa SQLite aislado en `backend/datos_demo/catalogo.sqlite3`, medios separados y Redis independiente. La base PostgreSQL anterior se respaldó y no recibió las migraciones ni los datos de demostración. La clave Django y las contraseñas demo se generaron directamente en el servidor.

Respaldos privados: `/var/backups/correas-itata/20261111-200037-demo` y `/var/backups/correas-itata/20261111-200443-demo`, con código/configuración, estáticos y volcado PostgreSQL. El primer intento revirtió automáticamente la configuración al detectar que el cargador exigía DEBUG. Se corrigió `preparar_demo` para pasar `--forzar` a los cargadores únicamente después de comprobar motor y ruta de la base aislada; siete pruebas de demo aprobaron. El segundo despliegue completó la preparación, compilación y publicación de estáticos y arranque de los servicios. Se corrigieron permisos de lectura de los directorios públicos y etiquetas SELinux, sin cambiar los permisos de secretos ni bases de datos.

Datos cargados: 10 clientes sintéticos, 48 variantes, 8 estaciones, 48 listas de materiales, 34 meses de demanda y 6 pedidos; 15 artículos publicados, 4 con compra simulada y 15 fotografías. Cuenta cliente sintética adicional para pruebas; las cuentas internas mantienen MFA. Google y Gmail reales; Webpay y documentos tributarios simulados, con aviso visible de demostración.

Verificado: build Vite/PWA, Django check --deploy, servicios web/worker/beat activos, `/salud/` público con base/Redis/Celery correctos, portada/catálogo/ingreso/política HTTP 200, presencia Google, ingreso del cliente y retorno a la portada, y SMTP 235 sin enviar mensajes. Ruff del código de despliegue y cargador aprobado. La autorización OAuth interactiva y la recepción efectiva de correos deben probarse por el usuario; no se afirman como realizadas. Detalles operativos en `docs/DEMO_SERVIDOR.md`.

Comprobación final: el inicio OAuth redirige a Google con el callback HTTPS correcto. Fotografía demo, CSS y JavaScript devolvieron HTTP 200 mediante curl; la imagen también respondió 200 en el origen. La petición automatizada con urllib recibió un rechazo del borde y se contrastó con esas comprobaciones sin modificar las protecciones de Cloudflare. El archivo privado de acceso fue descargado al equipo con autorización explícita, sin mostrar contraseñas.

### 2026-11-11 — Segundo paso por correo en la demo del servidor
- A petición del usuario, dueño y administración sustituyen TOTP por contraseña y código de correo en la demo del servidor. Destinatarios privados configurados en su entorno; distribución a ambas bandejas autorizadas.
- Se reutiliza LoginByCodeStage de allauth: seis dígitos, cinco minutos y tres intentos; las sesiones anteriores requieren volver a ingresar. Producción mantiene su flujo.
- Verificación: 83 pruebas de acceso y seguridad aprobadas; prueba temporal en servidor con correo en memoria y rollback; ingreso real del dueño desde navegador integrado llegó a confirmación de código tras envío SMTP. Recepción en bandejas y confirmación del usuario pendientes.
- Respaldo servidor: /var/backups/correas-itata/correo-demo-20261111-214102. Documentación: docs/ACCESO_CORREO_DEMO.md.

### 2026-11-11 — D-51 acceso por correo también en local y documentación
- Configuración local privada .env.acceso.local; reutilización de Gmail ya configurado. Desarrollo y demo local usan el mismo segundo paso que la demo del servidor. No se copian claves SMTP a fuentes ni informes.
- Se actualizan diseño, decisiones, requisitos, HU-54/HU-72 y exportación del backlog, fuentes de los dos informes y copias vigentes Word/Markdown; tablas y medios originales conservados y respaldados.
- Verificación: 88 pruebas de seguridad, acceso y aislamiento aprobadas; manage.py check y configuración de demo local válidos con dos destinatarios y SMTP. Los tests no envían correos reales. Producción conserva TOTP.

- Verificación final ampliada: 126 pruebas aprobadas, incluyendo administración de usuarios. La interfaz local identifica el método como Código por correo en vez de mostrar Sin segundo factor.
- Word y Markdown actualizados; PDF reexportados con Word y revisados mediante PDFium (Informe 1: 72 páginas; Informe 2: 63 páginas). Se corrigió la ubicación inicial de la nota D-51 y el tamaño de letra de HU-72. LibreOffice no está instalado; se usó Word para renderizar. Evidencia en docs/informes/qa_correo/resumen.json.


### 2026-11-12 — HU-81 centro de notificaciones por perfil: especificación e informes

Solicitud: crear la historia y agregarla a la bitácora y a los informes; no se solicita implementar todavía.

Se incorpora HU-81 (Must, por estimar), RF-21 e I7 antes del nuevo motor. La especificación define CA-81.1 a CA-81.12: bandeja/campana e historial, permisos por cuenta/rol/objeto, eventos por área, prioridades accesibles, lectura personal separada de resolución, responsables, agrupación, deduplicación, registro transaccional/recuperación, acciones seguras, conectividad y privacidad. Correo, WhatsApp, SMS y push externos quedan fuera del alcance inicial.

Se actualizan historias, requisitos, hoja de ruta y D-52. El backlog queda en 81 historias; las 79 estimadas conservan 311 puntos, HU-80 y HU-81 sin estimación. Se sincroniza backlog-jira.csv incluyendo HU-80, ausente de la exportación anterior, y HU-81; no se inventan puntos.

Informe 1: nuevo apartado 3.4.5. Informe 2: nuevo apartado 4.2.6 con los doce criterios y secuencia de construcción. Fuentes Markdown actualizadas; nuevas copias Word/Markdown en Informes_actualizados_2026-11-12. Se preservan las copias del 11-11-2026 y los originales de la raíz. Tablas y recursos gráficos conservados por comparación estructural y SHA-256. La revisión de exportación y maquetación se registra al finalizar.

Estado: solo especificación documental; no existen implementación nueva, migraciones, pruebas funcionales ejecutadas para HU-81 ni despliegue. Pendientes: descomposición/estimación, calendario, responsables, umbrales, conservación y política de atención.

Verificación documental final de HU-81: Word actualizó los índices y exportó PDF; Informe 1, 73 páginas, apartado 3.4.5 en pp. 34–35; Informe 2, 65 páginas, apartado 4.2.6 en pp. 30–32. Índices incorporan los nuevos títulos. Conservadas las 66/58 tablas y todos los medios por SHA-256. Backlog CSV comprobado: 81 identificadores únicos, 311 puntos en las 79 historias estimadas y dos sin estimación. Renderizador empaquetado intentado: falta LibreOffice; alternativa Word/PDFium utilizada. Revisadas láminas de todas las páginas y a tamaño legible las nuevas; no se declara corregida ni auditada exhaustivamente toda la maquetación previa. Evidencia: Informes_actualizados_2026-11-12/qa/verificacion.json. No se ejecutaron pruebas de la aplicación porque el cambio es documental.


### 2026-11-12 — HU-81 implementada y verificada en local

Se construye I7/RF-21 con eventos transaccionales durables, distribución idempotente recuperable, agrupación por episodio, permisos por rol/cuenta/objeto y rechazo de acciones con versión antigua. Campana y contador privado, filtros, prioridades accesibles, historial, lectura/archivo personales y seguimiento con responsable y motivo. Leer no resuelve; aprobar una compra no resuelve un faltante. Integración explícita de pedidos, pagos, inventario, compras, abastecimiento, producción, mermas, despachos, mayoristas y conflictos de sincronización; no se replica texto libre de bitácora ni secretos.

Configuración del dueño: intervalo de actualización y valores opcionales de merma/escalamiento/conservación. Sin umbral se evita inventar criticidad; conservación no ejecuta borrados. Celery/Beat o comando manual recuperan pendientes. Se agregan tres migraciones, aplicadas solo a la demo local tras respaldo SQLite consistente `backend/datos_demo/respaldo_antes_hu81_20261112_123109.sqlite3`. La demo local se sirve en `http://127.0.0.1:8010/notificaciones/`, con las cuentas existentes. Manual: `docs/CENTRO_NOTIFICACIONES_HU81.md`.

Verificación final: 1.163 pruebas backend aprobadas, 27 omitidas por PostgreSQL/Pango y 16 E2E separados; cobertura general 93,10 %. PostgreSQL 17 temporal: 185 pruebas aprobadas, incluyendo concurrencia, inventario, merma y checkout; contenedor propio retirado al finalizar. Se corrigió un bloqueo previo del checkout sobre un JOIN nullable de PostgreSQL limitando el bloqueo a la fila de usuario. Navegador Edge: 16 pruebas aprobadas, cuatro perfiles y anchos de 390/800/1280 px, sin desbordamiento horizontal. Frontend: 46 pruebas, typecheck, ESLint y build aprobados. Ruff, mypy (233 archivos), Bandit del módulo y comprobación de migraciones sin cambios pendientes aprobados. Evidencia en `backend/evidencia/hu81/`.

No se instalaron dependencias, no se enviaron correos reales ni se modificó el servidor remoto. Pendientes: aceptación empresarial y tablet física, configuración operativa de atención y verificación separada antes de desplegar. El centro funciona en línea; no guarda avisos en la PWA sin conexión. Las copias Word/PDF del informe generadas antes de esta implementación conservan su fecha documental; esta entrada registra el avance posterior. Se mantienen 81 historias y 311 puntos de las 79 estimadas, sin inventar estimaciones para HU-80/HU-81.


## 12-11-2026 — Histórico sintético de presentación

Por solicitud del usuario, se incorporan 24 meses de ventas entregadas (noviembre 2024 a octubre 2026): 1.187 ventas, 27.035 correas y 24 cancelaciones. Calendario comercial chileno y temporada huasa, con totales mensuales del caso conservados. Pedidos, despachos, lotes históricos terminados, documentos falsos y pagos coherentes; sin movimientos de stock, avisos ni integraciones externas. Carga transaccional e idempotente restringida a la base aislada. Integrada en preparar_demo. Supuestos y limitaciones en HISTORICO_DEMO.md. Validación: 14 pruebas del histórico/demo/catálogo y Ruff correctos. Respaldo local antes de cargar: backend/datos_demo/respaldo_antes_historico_20261112_161322.sqlite3. Sin despliegue al servidor ni cambios visuales.


### 2026-11-12 — HU-82 diseño autorizado y actualización de alcance

Por solicitud del usuario se diseña HU-82, RF-22 e I8 antes del nuevo motor. Criterios CA-82.1 a CA-82.12 en docs/requisitos/HU82_DISPONIBILIDAD_ABASTECIMIENTO.md. Se actualizan historias, requisitos, modelo técnico, algoritmos, hoja de ruta, D-54, backlog CSV y fuentes de los informes. El alcance queda en 82 historias con 311 puntos de las 79 estimadas y HU-80/HU-81/HU-82 sin estimación. No se modifica la línea base inicial ni se inventan cifras empresariales. El usuario autoriza también su implementación local; los resultados de cierre se registran en una entrada posterior.


### 2026-11-12 — HU-82 implementación local y cierre técnico

Se entrega la evaluación de materiales y propuesta de abastecimiento (RF-22/I8) en `/compras/disponibilidad/`, con accesos desde pedidos y compras. Consolida demanda activa, utiliza cantidades congeladas cuando existen reservas, aplica listas activas/holgura en las solicitudes sin reserva, separa físico/reservado/hueco sin conciliar y distribuye saldo libre una sola vez. El neteo distingue órdenes aprobadas sin emitir, emitidas/parciales y llegadas vencidas; ninguna compra pendiente cuenta como existencia presente. Alternativas por proveedor con múltiplos, plazo normal/peak y costo neto; no se automatiza elegir proveedor ni prometer fechas de fabricación.

EvaluacionAbastecimiento conserva fecha, autor, JSON y huella; AplicacionAbastecimiento liga la decisión y motivo a una orden existente. Dueño/administración consultan y guardan; solo dueño aprueba. La conversión recalcula bajo bloqueo, exige vigencia, motivo y controles del servicio aprobar_orden (cupo, deuda, capacidad y tope). Reintentos no duplican compras. No hay emisión/recepción automática ni cambios de stock por evaluar/aprobar; la bitácora y HU-81 conservan el seguimiento. El detalle por lote es teórico proporcional con redondeo a centésimas y reserva compartida por pedido. Se enlaza la trazabilidad del lote y, para el dueño, el detalle existente de consumos/mermas, incluidos stock libre y consumo diferido; no se presenta el consumo liquidado de reserva como todo el consumo real.

Verificación final: 1.212 pruebas backend aprobadas, 29 omitidas por PostgreSQL/Pango y 19 E2E separados; cobertura general 93,25 %. Motor nuevo 100 %, servicio de disponibilidad 98,84 % y vistas 100 %. PostgreSQL 17 temporal: 231 pruebas aprobadas, incluyendo dos aprobaciones concurrentes de una misma evaluación y de fotografías distintas; contenedor propio retirado al finalizar. Regresión de navegador Edge: 19 aprobadas; después de ajustar formato CLP y enlace de consumos, las tres de HU-82 nuevamente aprobadas a 390/800/1280 px, sin desbordamiento horizontal. Frontend: 46 aprobadas, typecheck/ESLint/build correctos. Ruff, mypy (238 archivos), Bandit sin hallazgos medios/altos, Django check y makemigrations --check aprobados; pip-audit no encontró vulnerabilidades conocidas en las dependencias instaladas. La consulta de 30 pedidos se verificó con máximo 16 consultas, sin N+1 por pedido. Un chequeo de velocidad de generación de Hypothesis falló transitoriamente en una ejecución con cobertura; la repetición y la suite completa pasaron, sin desactivar controles.

Activación local: respaldo SQLite consistente `backend/datos_demo/respaldo_antes_hu82_20261112_162953.sqlite3`; aplicada compras.0006. Los datos actuales de la demo permiten evaluar 6 pedidos/7 materiales sin listas faltantes; no se crearon compras de prueba en esa base. Demo en http://127.0.0.1:8010/compras/disponibilidad/; sin sesión devuelve 302 al ingreso. Los ensayos de compra usan bases sintéticas desechables. No se instalaron dependencias, no se enviaron correos reales ni se modificó el servidor remoto.

Informes: copias Word/Markdown/PDF en `Informes_actualizados_2026-11-12_HU82`, Informe 1 §3.4.6 e Informe 2 §4.2.7, con doce criterios y estado actualizado de HU-81. Índices actualizados por Word; 73 y 67 páginas respectivamente. Conservadas 66/58 tablas y todos los medios por SHA-256. Renderizador empaquetado falla porque falta LibreOffice; se exportó con Word y se renderizó con PDFium. Revisadas láminas generales y páginas nuevas a tamaño legible; no se declara una corrección exhaustiva de la maquetación previa. Originales y copias anteriores conservados. Backlog validado: 82 IDs únicos, 311 puntos en 79 historias; HU-80/HU-81/HU-82 sin estimar. Evidencia en backend/evidencia/hu82/resumen.json y en la carpeta QA de informes.

Pendientes para aceptación: comprobar en tablet física, validar con el dueño el reparto orientativo y las condiciones de proveedores, estimar/calendarizar y verificar el entorno antes de un despliegue separado. HU-82 es una base determinista; el motor de aprendizaje/estacionalidad/proyección ampliada sigue fuera de este cambio. Manual: docs/ABASTECIMIENTO_HU82.md.


### 2026-11-12 — HU-83/HU-84 diseño, alcance e informes

Por solicitud del usuario se diseñan e implementan calidad de históricos y tablero visual antes del nuevo motor. Se incorporan RF-23/RF-24, I9 y CA-83.1 a CA-83.8/CA-84.1 a CA-84.8. Actualizadas historias, requisitos, decisiones D-55/D-56, diseño, mediciones, modelo técnico, hoja de ruta y backlog. Se conservan 311 puntos de 79 historias estimadas; el alcance vigente tiene 84 historias y HU-80 a HU-84 sin estimar. No se inventan calendario, umbrales, resultados económicos ni evidencia empresarial. Se preparan copias nuevas de ambos informes preservando originales, tablas e imágenes; el cierre de pruebas y maquetación se registra por separado.


### 2026-11-12 — HU-85 y HU-86 unificación visual, armonización cromática, informes y capturas

A partir del recorrido completo del sistema en demo local (`config.settings.demo`) y la inspección de las 75 capturas de pantalla por rol (público, tienda, portal mayorista, dueño, administración y operario de taller), se diseñan, especifican e implementan dos historias complementarias previas al nuevo motor:

- **HU-85 (`RF-25`, `I10`, `D-57`) — Unificación visual de componentes, formularios y jerarquía operativa (`docs/requisitos/HU85_UNIFICACION_INTERFAZ_OPERATIVA.md`, `CA-85.1` a `CA-85.8`):**
  - Homologación de formularios y botones primarios/secundarios con altura mínima táctil de 44 px (`.formulario`, `.boton-primario`, `.boton-secundario`) en `/privacidad/gestion/`, `/notificaciones/`, `/notificaciones/configurar/`, `/notificaciones/<id>/`, `/compras/disponibilidad/`, `/analisis/calidad/` y `/analisis/`.
  - Eliminación del parcial duplicado `_mensajes.html` en `templates/privacidad/gestion.html` (ya incluido en `base.html`), agrupación de sus bloques en contenedores `.panel` y alerta `.aviso.estado-alerta` para plazos legales sin configurar.
  - Barras de filtro horizontales responsivas y pestañas con `aria-current="page"` y destaque visual activo en el centro de notificaciones (`notificaciones.css`, `centro.html`).
  - Jerarquía de la acción operativa principal (`Preparar orden de trabajo` / `Ver orden de trabajo`) con `.boton-primario` en `templates/ventas/detalle.html`.
  - Equilibrio de altura descriptiva en tarjetas del catálogo público (`publico.css`) y contenedor con emblema de respaldo en `templates/sitio/parciales/_nosotros.html`.
  - Sincronización de `tests/sitio/test_menu_trabajador.py` con los enlaces `analisis` y `calidad_historicos` del grupo Indicadores del dueño.

- **HU-86 (`RF-26`, `I10`, `D-58`) — Armonización cromática de talabartería y semántica de estados (`docs/requisitos/HU86_ARMONIZACION_CROMATICA_ESTADOS.md`, `CA-86.1` a `CA-86.8`):**
  - Sustitución de la superficie gris verdosa fría (`--mesa-ceniza: #ecede8`) por piedra/pergamino cálido (`#f3efea`) y bordes cálidos (`--borde: #d8cfc2`) en `frontend/src/comun/tokens.css`.
  - Sustitución del dorado mostaza verdoso del sitio público por bronce de talabartería (`--publico-oro: #c8963e`, `--publico-oro-oscuro: #a87624`, `--publico-oro-texto: #7d5314`, `--publico-oro-claro: #dfb464`) y refuerzo del borde de tarjetas públicas con `--publico-taupe-claro` (`#cfc0ad`), cumpliendo contraste WCAG AA (`>= 4,5:1` en texto normal y `>= 3:1` en bordes de control y foco).
  - Jerarquía semántica en `templates/paneles/_tarjetas.html`: las tarjetas de tareas y decisiones en cero («Nada pendiente») utilizan estilo visual neutro (`estado-neutro`) en la plantilla, reservando verde, ámbar y rojo para indicadores activos y pendientes reales sin alterar el atributo `Tarjeta.estado` en Python.
  - Incorporación de `.estado-pendiente_pago` en ámbar de alerta junto a `.estado-pendiente_revision` en `frontend/src/comun/estilos.css`, e insignias semánticas en `templates/compras/disponibilidad.html` y `templates/indicadores/calidad.html`.
  - Alineación cromática de las series de Chart.js (`frontend/src/analitica/series.ts`: `#7b4321`, `#b4893a`, `#24613a`, `#23507a`, `#9b2318`) y del mapa de calor estacional (`.intensidad-0` a `.intensidad-4` en `frontend/src/comun/analisis.css`) con la paleta de cuero, bronce y estados del sistema.

- **Base local, pruebas, informes y capturas:**
  - Aplicada migración `indicadores.0003_revisionhistorico_ventanasinstock` sobre `backend/datos_demo/catalogo.sqlite3` tras respaldo `backend/datos_demo/respaldo_antes_hu84_20261112.sqlite3`.
  - Verificación local: frontend con 51 pruebas Vitest aprobadas, `tsc --noEmit`, ESLint y `vite build` sin errores; backend con Ruff limpio y 184 pruebas unitarias/integración de los módulos intervenidos aprobadas (incluyendo `tests/sitio/test_diseno_hu85_hu86.py` y `tests/sitio/test_menu_trabajador.py`).
  - Trazabilidad y documentación actualizadas (`historias.md`, `requisitos.md`, `backlog-jira.csv` con 86 historias y 311 puntos en las 79 estimadas, `04_HOJA_DE_RUTA.md`, `06_DECISIONES.md`, `01_DISENO.md`, `informe1_formulacion.md` §3.4.9–3.4.10 e `informe2_desarrollo.md` §4.2.10–4.2.11). Copias generadas en `Informes_actualizados_2026-11-12_HU86` conservando las 66 y 58 tablas y el 100 % de los recursos gráficos por SHA-256.
  - Regeneradas las 75 capturas de referencia en `capturas_paginas/` y `correas-itata/capturas_paginas/`.


### 2026-11-13 — Cierre técnico HU-83/HU-84 y revisión del estado actual

Implementadas calidad de históricos y análisis visual: /analisis/ y /analisis/calidad/, solo dueño. Revisiones por mes/área con fuente, motivo y huella, intervalos declarados de falta de material, exportación mensual con calidad/origen y exclusión de entrenamiento sintético. Gráficos de entregas/devoluciones, comparación entre años, mapa de intensidad, materiales, producción por cohorte, consumo/merma y plazos de proveedores; tablas accesibles y filtros con alcances explícitos. No se agregaron dependencias ni se implementó el motor avanzado. Se conservan las mejoras posteriores HU-85/HU-86, su menú, paleta, pruebas y documentos; el backlog actual contiene 86 historias y 311 puntos en 79 estimadas. Las copias HU-84 mantienen su corte histórico de 84 historias, sin reemplazar las posteriores HU-86.

Regresión final del código actual: 1.245 aprobadas, 30 omitidas por PostgreSQL/Pango y 22 E2E separados; cobertura general 93,38 %. PostgreSQL 17 temporal: 262 aprobadas, incluida concurrencia de revisión con una sola bitácora; contenedor propio retirado. Edge: 22 aprobadas, con gráficos reales y formularios de revisión a 390/800/1280 px. Frontend: 51 aprobadas, typecheck/ESLint/build correctos. Ruff, mypy (241 archivos), Bandit, Django check y revisión de migraciones correctos; pip-audit sin vulnerabilidades conocidas. El fallo inicial de regresión correspondía a la expectativa anterior del menú; el menú actualizado y el conjunto de 38 pruebas de menú/análisis pasaron, seguido por la suite completa.

Demo local comprobada con 24 meses y 27.035 correas entregadas sintéticas, cero meses aptos para entrenamiento real; no se crearon revisiones reales ni se modificaron ventas/stock al comprobar. Se respaldó el estado actual en datos_demo/respaldo_antes_hu84_20261113_100744.sqlite3; indicadores.0003 ya estaba aplicada al revisar, sin migraciones adicionales. Demo iniciada en http://127.0.0.1:8010/analisis/ con manifest compilado vigente, PID 22592; sin sesión devuelve 302. Evidencia: backend/evidencia/hu84/resumen.json.

Informes HU-83/HU-84: copias Word/Markdown/PDF en Informes_actualizados_2026-11-12_HU84, secciones 3.4.7/3.4.8 y 4.2.8/4.2.9. Word actualizó índices; 75 y 70 páginas, 66/58 tablas y medios conservados por SHA-256. Renderizador empaquetado sin LibreOffice; exportación Word y render PDFium. Revisadas láminas generales y secciones nuevas a tamaño legible, sin declarar corregida toda la maquetación anterior. Se preservan originales y copias posteriores HU-86. No se modificó el servidor remoto ni se enviaron correos reales. Pendientes: aceptación del dueño, fuentes reales, tablet física, estimación/calendarización y verificación separada de despliegue.


## 2026-11-13 — Publicación de la demo ampliada

Publicadas notificaciones, disponibilidad de materiales y compras, calidad histórica, gráficos y mejoras visuales en https://talabarteriachillan.cl. Se conservan las ocho cuentas, contraseñas y configuración privada; se incorporan idempotentemente 24 meses de historia sintética. Servicios activos, HTTPS y estáticos verificados; pantallas del dueño comprobadas en copia aislada. Respaldo y evidencias en `DESPLIEGUE_2026-11-13.md`. No se modificó PostgreSQL ni se enviaron correos de prueba.


## 13-11-2026 — Clave común de presentación y acceso preparado

Por instrucción del usuario se fija la clave de presentación en siete cuentas de la demo local y ocho de la demo HTTPS. Comando configurar_accesos_demo limitado por marca, motor y ruta de la base aislada; verifica los correos existentes y audita sin registrar la clave. Repetir conserva hashes si ya coinciden. Respaldos: local datos_demo/respaldo_antes_acceso_directo_20261113_224623.sqlite3 y servidor /var/backups/correas-itata/clave-demo-1794621004392477380.

Se prepara localmente el acceso directo sin correo ni TOTP, con 85 pruebas de acceso, correo, roles y MFA correctas y Ruff correcto. La revisión automática rechazó publicar la omisión de TOTP por faltar autorización explícita; se pidió al usuario elegir entre acceso solo con clave o conservar TOTP. Esa actualización de autenticación NO se publicó al servidor; solo se publicó y ejecutó el comando de claves. El servidor mantiene su flujo de correo vigente hasta la decisión. No se reiniciaron servicios ni se alteraron sus permisos o roles. El SQLite antiguo de desarrollo no se modificó: una comprobación detectó esquema obsoleto y la transacción se revirtió; la base PostgreSQL habitual tampoco se modificó.


## 13-11-2026 — Acceso directo autorizado y publicado

Resuelta la consulta pendiente: el usuario autorizó también omitir TOTP. Se publicaron nueve Python del cambio de acceso y se reiniciaron exclusivamente web, worker y beat. Respaldo final /var/backups/correas-itata/acceso-directo-1794621634967233510. Ocho usuarios remotos y siete locales verificaron clave e ingreso sin correo/TOTP; no se enviaron correos de prueba. HTTPS público del dueño y panel privado 200. Django check --deploy correcto, servicios activos y 1.218 pedidos remotos conservados. El intento anterior se revirtió automáticamente por un error del verificador (mail.outbox no inicializado); se corrigió inicializando el backend de memoria y la publicación final terminó correctamente. Documentación actualizada y política de producción habitual conservada.


## 2026-11-14 — HU-87 Motor predictivo y escenarios

Diseño, historia HU87, RF27, CU29, I11 y decisión D59 documentados antes de cerrar la implementación. Se aceptan datos del caso como base suficiente; no se exige información real ni exactitud futura. Núcleo Python puro compara referencia estacional, ponderado vigente y nivel suavizado con ajuste aditivo; evaluación temporal común sin observaciones futuras. Ejecuciones con clave, huella, auditoría y versión, escenario comercial por mes/motivo, conciliación de pedidos, materiales HU82 y capacidad agregada. Pantalla privada del dueño con gráfico y tablas en /analisis/motor/. No aplica decisiones operativas.

Verificación: 1.289 pruebas backend aprobadas, 30 omitidas por PostgreSQL/Pango y 25 E2E separadas; cobertura global 93,47 %. Pruebas dirigidas HU87: 35 aprobadas, cobertura conjunta 97,30 %. PostgreSQL temporal: 22 aprobadas, incluido reintento simultáneo sin duplicar ejecución ni bitácora; contenedor retirado. Regresión completa de navegador: 25 aprobadas en Edge, incluidos motor a 390/800/1280 px. Frontend: 51 pruebas, tipos, ESLint y build aprobados. Ruff y mypy: sin incidencias en 245 archivos revisados. Bandit: sin hallazgos medios/altos; cuatro advertencias bajas preexistentes por assert fuera del código nuevo. Django check y migraciones sin pendientes.

Experimento de 34 meses, cinco cortes y seis pasos: el ponderado vigente obtiene MAE 208,28 frente a 403,83 de la referencia estacional y 354,59 del candidato suavizado; se selecciona el vigente por el criterio declarado. No se afirma mejora del candidato nuevo. Núcleo medido en 1,18–1,34 ms y servicio 0,27 s en este equipo. Evidencia: backend/evidencia/hu87/experimento_caso.json, cobertura y XML de pruebas.

Demo SQLite respaldada antes de la migración 0004 y comprobada íntegra. Ejecución de presentación guardada; demo local iniciada en puerto 8010. No se publicaron cambios remotos ni se modificaron credenciales. Informes 1/2 actualizados en Markdown, Word y PDF en Informes_actualizados_2026-11-14_HU87; tablas e imágenes anteriores conservadas. Renderización mediante Word tras comprobar ausencia de LibreOffice; páginas HU87 revisadas visualmente. Pendientes: optimización detallada de producción, política de compras conjuntas y aceptación física, fuera de HU87. La auditoría académica transversal previa continúa abierta.


## 2026-11-14 — Acceso de trabajadores desde Intranet

Por solicitud del usuario se retira del formulario de clientes el enlace al acceso del equipo. El enlace del pie público se denomina Intranet y conduce al ingreso separado de trabajadores. Se conservan las rutas y los controles de autenticación y roles. Cambio local de navegación y texto; no se publica al servidor por esta modificación.


### Formalización HU-88 del acceso Intranet

Se subsana la omisión de la historia del cambio anterior: HU88_ACCESO_INTRANET.md, CA-88.1 a CA-88.4, vinculada a HU72/RF19 y RF18. Backlog e importación Jira actualizados a 88 historias, con 311 puntos en las 79 estimadas; HU80 a HU88 por estimar. Se conservan las 88 pruebas aprobadas y la comprobación del HTML del login. Historia registrada después de implementar, sin atribuir una secuencia documental previa inexistente. Incorporación en la siguiente edición de los informes pendiente.


## 2026-11-16 — Publicación de HU-87 y HU-88 en la demo HTTPS

Por autorización del usuario se publican el motor predictivo (HU-87) y el enlace Intranet (HU-88) en https://talabarteriachillan.cl. Antes: 1.289 pruebas backend y 51 Vitest aprobadas; compilado frontend vigente. Paquete de 769 archivos sin cambios de dependencias. Respaldo `/var/backups/correas-itata/version-completa-20261116-01`; migración `indicadores.0004` aplicada; cuentas, configuración y 1.218 pedidos conservados; servicios activos. HTTPS: rutas públicas 200, motor 302 sin sesión y 200 para el dueño; Intranet visible. Sin ejecuciones del motor guardadas en el servidor. Detalle en `DESPLIEGUE_2026-11-16.md`. Sigue sin repositorio git, por decisión del usuario.


### 2026-11-16 — HU-88 incorporada a los informes

Se agregan Informe 1 §3.4.12 e Informe 2 §4.2.13 (historia, relación con HU-72/RF-19/RF-18, criterios CA-88.1 a CA-88.4, verificación y publicación del 16-11-2026) en las fuentes Markdown y en copias nuevas en `Informes_actualizados_2026-11-16_HU88`, generadas desde las copias HU87 con `docs/informes/incorporar_hu88.py`. Se conservan 66/58 tablas y todos los medios por SHA-256; índices actualizados y PDF exportados con Word: 78 y 74 páginas; la sección nueva figura en el índice. Páginas nuevas renderizadas y revisadas (qa/). La nota de publicación reemplaza la indicación de que HU-87 era solo local. Se actualizó el estado en `historias.md` y `HU88_ACCESO_INTRANET.md`. Copias anteriores sin cambios.

## 2026-11-20 — Contacto del sitio actualizado (WhatsApp, teléfono e Instagram)

Por solicitud del usuario el contacto pasa a WhatsApp y teléfono +56 9 8957 4974 e Instagram @talabarteria_chillan (https://www.instagram.com/talabarteria_chillan). Cambios: valores iniciales (`apps/sitio/valores_iniciales.py`), ejemplos del formulario y del validador, y migración `sitio.0002_contacto_actualizado`, que reemplaza el contacto anterior (+56 9 6402 0658 y talabarteriachillan) solo donde siga guardado, respeta lo que el dueño haya cambiado y es reversible. Pruebas: 138 del sitio aprobadas más 2 nuevas de la migración (`tests/sitio/test_contacto_actualizado.py`); ruff sin incidencias en los archivos tocados; sin migraciones pendientes. Demo local migrada (respaldo `datos_demo/respaldo_antes_contacto_20261120.sqlite3`). Servidor: se comprobó que los archivos coincidían con la versión publicada, respaldo íntegro en `/var/backups/correas-itata/contacto-20261120-175645`, 8 archivos copiados, migración aplicada y servicios reiniciados y activos; portada y Contacto en HTTPS responden 200 y muestran solo el contacto nuevo. Script en `despliegue_2026-11-20_contacto/`. Los informes no se modificaron.

## 2026-11-20 — Portada sin botón de pausa y botón de preguntas frecuentes

Por solicitud del usuario se quita el botón «Pausar video» de la portada (plantilla, script, estilos y prueba Vitest). El video sigue sin reproducirse con `prefers-reduced-motion: reduce` y se detiene si la persona lo activa después. Se agrega un botón flotante de preguntas frecuentes sobre el de WhatsApp en todas las páginas públicas (`sitio/parciales/_preguntas_frecuentes.html`, ícono `pregunta.svg`): carbón con signo en bronce, panel con cabecera café, seis preguntas en acordeón y acceso final a WhatsApp (o a Contacto si no hay WhatsApp). Usa el atributo `popover` del navegador, sin JavaScript; se cierra con Esc o al tocar fuera. Las respuestas no fijan plazos ni precios: remiten a la tienda, el catálogo, Mis pedidos, el portal de empresas y Contacto. La prueba de datos internos ahora busca `href="/pedidos/"` exacto, porque `/portal/pedidos/` lo contenía como texto. Pruebas: 138 del sitio y 8 Vitest de `publico` aprobadas; ESLint, tsc y compilado sin errores. Revisado en el navegador en escritorio y en 375 px con una base SQLite temporal.

### 2026-11-20 — Publicación del botón de preguntas frecuentes

Autorizada por el usuario. Primer intento (respaldo `/var/backups/correas-itata/preguntas-20261120-181416`): plantillas, manifest y compilados copiados y `collectstatic` ejecutado, pero nginx sirve `/static/` desde `/var/www/correas-itata-static/`, no desde `staticfiles`. Al copiar ahí los compilados quedaron con la etiqueta SELinux `usr_t` y nginx respondió 404, y Cloudflare guardó ese 404 en caché (`max-age=14400`). Las páginas públicas estuvieron sin estilos unos 4 minutos y se revirtió desde el respaldo. Para no depender de la caché se recompiló con nombres nuevos (`publico-BaCA1VeK.css`, `publico-DPa_EFmj.js`), con dos ajustes menores: el video se reanuda si se desactiva «reducir movimiento» (prueba Vitest nueva, 9 aprobadas) y la lista del panel usa `scrollbar-gutter: stable`. Segundo intento (respaldo `preguntas-20261120-181842`): compilados copiados al código, a `staticfiles` y a la carpeta de nginx, `restorecon` y comprobación de 200 en nginx antes de cambiar manifest y plantillas. Servicios activos. HTTPS: portada, Catálogo, Contacto y Nosotros responden 200 con el botón y sin «Pausar video»; CSS y JS en 200; panel revisado en el navegador. Quedan en las carpetas de estáticos los compilados del primer intento, que no se usan. Scripts y salidas en `despliegue_2026-11-20_preguntas/`. **Para próximas publicaciones:** copiar los estáticos también a `/var/www/correas-itata-static/` y aplicar `restorecon` antes de cambiar el manifest.

## 2026-11-20 — Registro de HU-89 a HU-103 (perfiles, facturación por período, sitio comercial y BI)

Por instrucción del usuario se contrastó con el código su lista de requerimientos y las observaciones del académico guía. Resultado:

- **Existen:** el acceso mayorista con aprobación del dueño (HU-70 y HU-71).
- **Parciales:** el chatbot (acordeón fijo de 6 preguntas), la historia (`/nosotros/` vacío), la validación comercial (faltan el tipo de negocio, la web o redes y la verificación tributaria), los perfiles (5 roles y un solo rol por usuario) y el BI (5 pantallas separadas).
- **Faltan:** la pantalla inicial, la ficha pública con el botón «Mayorista» y la facturación por período.
- **Confirmado:** el menú del dueño tiene 22 enlaces.

El usuario aprobó el borrador y pidió agregar un color por rol.

Registrado:

- `requisitos/HU89_103_PERFILES_FACTURACION_SITIO_BI.md`, con los criterios CA-89.1 a CA-103.5;
- `historias.md`, `requisitos.md` (RF-28 a RF-33) y `backlog-jira.csv` (103 historias, 397 puntos en 94 estimadas);
- I12 a I15 en la hoja de ruta;
- D-60 a D-65;
- el diseño en `docs/especificaciones/I12_I15/` (`spec.md`, `plan.md` y `task.md`).

Los informes se actualizan en copias nuevas. Todavía no se escribe código ni se publica al servidor.

## 2026-11-20 — Inicio de HU-89, asignación de roles (T12.1)

Se incorporan Finanzas, Jefe de producción, Jefe de bodega y Jefe comercial al catálogo de roles. `AsignacionRol` guarda el historial y admite una sola asignación vigente por cuenta y rol. La migración `cuentas.0007` copia el rol de cada cuenta existente y conserva esos roles al revertir. `notificaciones.0004` sincroniza las opciones del campo de recepción de avisos.

Se comprobó en SQLite de pruebas la migración de ida y vuelta y la unicidad de asignaciones vigentes. La administración habitual sigue ofreciendo los perfiles anteriores mientras se construyen los servicios y permisos. Pendientes de HU-89: administrar y revocar asignaciones, sincronizar el alta de cuentas, cambiar el rol activo, exigir TOTP según las asignaciones vigentes y agregar el selector de rol. Las migraciones se ejecutaron en pruebas aisladas.

La regresión general detectó que una prueba de pedidos reutilizaba la fecha del día y que las preguntas frecuentes enlazaban a crear un pedido en vez de solicitar una cuenta mayorista. Se corrigieron ambos puntos y se repitieron las suites de cuentas, portal y sitio: 552 aprobadas y 5 omitidas. Ruff y la comprobación de migraciones pasaron.

## 2026-11-20 — HU-89, HU-90, HU-91 y HU-103 en desarrollo local

- HU-89: selección de rol al ingresar y desde el encabezado, asignación y retiro con motivo, y segundo factor según los roles asignados. El cambio de rol rota la sesión que lo solicita y cierra las demás sesiones de esa cuenta. Los roles quedan asociados también al crear una cuenta.
- HU-90: se delegan operaciones a Finanzas y a las jefaturas. Administración gestiona usuarios, sitio, privacidad y carga de datos. Se protegen las cuentas con rol Dueño, aunque tengan activo otro perfil. Menús y paneles respetan los permisos, con matriz parametrizada y pruebas de sus enlaces. Queda ampliar la cobertura de la matriz.
- HU-91: menú del dueño con Panel, Decisiones, BI, Bitácora y Usuarios. Seis indicadores comparan el mes en curso con el tramo equivalente del anterior. BI lleva a Análisis visual hasta HU-102. Pendiente acordar qué urgencia se eleva al dueño, porque el simulador actual no guarda solicitudes ni tiene un cupo configurado.
- HU-103: franja, insignia, enlace activo y título de panel por rol. Los siete pares de color pasan contraste AA. La preparación de la demo genera los nueve perfiles y una cuenta con dos roles. Se probó en una base aislada.

La regresión backend reportó 1.538 aprobadas y 31 omitidas antes de las pruebas adicionales de presentación. Vitest reportó 59 aprobadas, con tipos, lint y compilación correctos. Playwright agotó el tiempo al iniciar el navegador y la vista integrada no pudo acceder a la vista previa local. Quedan las capturas, E2E y revisión final de I12.

## 2026-11-20 — Registro de HU-104 a HU-111 (flujo integrado entre áreas)

Por instrucción del usuario se registran historias nuevas según la observación del académico guía: los módulos no deben trabajar aislados, cada área entrega información validada a la siguiente (Finanzas factura solo lo que Bodega confirmó) y el flujo de un pedido tiene que verse completo. Se contrastó con el código:

- **Existen:** registro y evaluación del pedido, reserva al aprobar, órdenes y avances, despacho y factura por despacho entregado, bitácora inmutable y avisos por rol.
- **Faltan:** el visto bueno de Bodega sobre los materiales, la generación de órdenes por el jefe de producción (hoy solo el dueño), la recepción del producto terminado en Bodega antes del despacho, la regla de facturable con esas validaciones, la bandeja de traspasos por sección y la línea de tiempo del pedido.

Registrado: `requisitos/HU104_111_FLUJO_INTEGRADO.md` (CA-104.1 a CA-111.5), `historias.md`, `requisitos.md` (RF-34), `backlog-jira.csv` (111 historias, 434 puntos en 102 estimadas), I16 en la hoja de ruta (secuencia I12 → I16 → I13 → I15) y D-66. No se modificaron las historias de I12 en desarrollo ni su código. Todavía no se escribe código de I16.

## 2026-11-20 — Diseño de I16 en spec, plan y tareas

Por instrucción del usuario se incorporó I16 al diseño de `docs/especificaciones/I12_I15/` y se ajustó I13:

- `spec.md`: problema 6, dos objetivos medibles, el flujo de 8 etapas con sus reglas (§3.1), el alcance de I16, lo que queda fuera (stock de terminados, motor de flujos configurable y cambios en la PWA) y cuatro escenarios nuevos.
- `plan.md` §2.1: `Bitacora.rol`, la app `flujo` (etapas, responsables, bandejas, trazabilidad y tablero), `RevisionMateriales`, `RecepcionLote`, `Despacho.validacion` con migración `MIGRACION` y la regla única `facturacion/facturable.py`. El orden queda I12 → I16 → I13 → I15.
- `task.md`: tareas T16.1 a T16.14. T13.1 depende ahora de T16.11, y T13.2 y T13.3 reutilizan la regla de HU-107.
- CA-92.1 incluye la condición de HU-107. CA-104.0 deja fuera de HU-104 los encargos de la tienda (D-44). CA-106.5 se corrigió: la recepción se registra por lote, porque el inventario es solo de materiales y las correas se fabrican por pedido.
- `01_DISENO.md` §2: cambios previstos de la matriz de permisos.

No se modificaron las tareas ni el código de I12 en desarrollo. Todavía no se escribe código de I16.

### 2026-11-20 — HU-89 a HU-103 incorporadas a los informes

Copias nuevas en `Informes_actualizados_2026-11-20_HU103/`, generadas con `docs/informes/incorporar_hu103.py` desde las copias HU88 y desde `Informe_Final_2026-11-20/`; originales y `docs/fuentes/` sin cambios. Secciones nuevas: Informe 1 §3.4.13 (Tablas 32 a 36), Informe 2 §4.2.14 (Tablas 27 a 31, más el impacto en el modelo de datos) e Informe final Cap. I §3.4.13 (Tablas 32 a 36, con su entrada en el índice de tablas) y Cap. II §4.2.14 breve, sin tablas. Contenido: diagnóstico del 20-11-2026, RF-28 a RF-33, historias con puntos e incremento (86 puntos: 68 Must y 18 Should, unas 146 h; backlog de 103 historias y 397 puntos en 94 estimadas), I12 a I15 y D-60 a D-65; se indica que están planificadas y no construidas. Tablas siguientes y sus referencias renumeradas (+5): 66→71, 58→63 y 127→132 tablas. Medios iguales por SHA-256 (11, 17 y 27). Índices actualizados y PDF exportados con Word: 81, 78 y 164 páginas; secciones en págs. 40-43, 41-44, 49-53 y 121. Páginas renderizadas y revisadas en `qa/`. Word no terminaba al exportar en la misma sesión en que guardaba: se exporta con una sesión por informe (`exportar_word.ps1`). Como I12 ya está en desarrollo local, los informes no afirman que no exista código: dicen que ninguna historia cumple su definición de terminado ni está publicada. HU-104 a HU-111 (I16) no se incorporan en esta edición.


## 2026-11-20 — Sitio comercial, registro del rol y facturación por período

- **HU-94 a HU-100.** Ficha pública con URL estable, acceso mayorista según el estado de la cuenta, datos ampliados de postulación, filtro tributario automático, pantalla inicial, historia editable y búsqueda en preguntas frecuentes. El adaptador tributario se probó con proveedores simulados. La búsqueda usa POST con CSRF y conserva un conteo diario de consultas sin respuesta.
- **HU-109 / T16.1.** La bitácora guarda el rol activo al crear cada registro. La migración deja en blanco los registros históricos y las acciones automáticas siguen sin rol. La prueba local verifica que las acciones previas conservan el rol original.
- **HU-92.** La base local permite previsualizar y consolidar despachos de una empresa por mes, vincula las guías y evita duplicar un despacho al repetir la solicitud. La prueba recorre la vista de Finanzas y el emisor falso. Quedan pendientes la regla de validación de Bodega de HU-107, la concurrencia en PostgreSQL y el cierre del incremento.
- **Cierres pendientes.** La prueba integral en navegador y las capturas siguen pendientes. HU-91 requiere definir qué urgencia debe escalar al dueño. No hubo publicación.

## 2026-11-20 — Cierre de T12.5 (HU-90): matriz ampliada de permisos y correcciones

- **Matriz ampliada (`tests/cuentas/matriz_roles.py` y `tests/cuentas/test_matriz_roles.py`):** se amplía la prueba parametrizada de los 9 perfiles a 657 casos, cubriendo 52 rutas GET sin parámetros, 10 GET y 3 POST con pedido, 5 endpoints API autenticados (`api_programacion`, `api_evaluacion`, `api_simulacion`, `taller_lotes_api`, `taller_sincronizar_api`), 41 recursos/acciones parametrizados (GET y POST de todas las apps), `solicitud_mayorista`, permisos por objeto (protección de cuentas Dueño y rechazo de aprobación mayorista al Jefe comercial), aislamiento del rol activo al alternar entre Finanzas y Jefe comercial en una cuenta multi-rol y accesibilidad de enlaces del menú y notificaciones.
- **Hallazgos corregidos durante la verificación:**
  - `apps/cuentas/views_usuarios.py`: `gestionar_rol` y `_accion_de_acceso` (`desactivar`, `activar`, `revocar`) ahora ejecutan `_exigir_gestor_usuarios(actor, usuario)` antes de validar el formulario, devolviendo 403 inmediato cuando Administración intenta operar sobre una cuenta con rol Dueño.
  - `apps/notificaciones/views.py`: `enlace()` ahora alinea `mayorista` con `cuentas.decidir_solicitud_mayorista` o `cuentas.revisar_solicitud_mayorista` (para que Jefe comercial vaya a `solicitudes_mayoristas` y no a `mi_cuenta` con 403) y `conflicto` con `produccion.generar_orden` (para que Jefe de producción no reciba un enlace 403 a `produccion:conflictos`).
- **Verificación:** 726 pruebas aprobadas y 1 omitida de PostgreSQL (`tests/cuentas/test_matriz_roles.py`, `tests/cuentas/test_usuarios.py` y `tests/notificaciones`), Ruff check/format, mypy en los archivos tocados, `manage.py check` y `makemigrations --check` sin incidencias. `task.md` (`T12.5`) y `01_DISENO.md` §2 actualizados. Próxima tarea abierta: `T12.8` (HU-91, definir criterio de urgencias por sobre el cupo y medir p95 < 1 s).

## 2026-11-20 — Cierre de T12.8 (HU-91): tarjeta de urgentes o fuera de cupo y medición p95

- **Criterio acordado (D-67):** sin migraciones ni reglas nuevas, se agrega la tarjeta «Urgentes o fuera de cupo» (`urgentes_cupo`) en «Por decidir» del panel del dueño (`apps/cuentas/paneles.py`), mostrando los pedidos `EVALUADO` cuya `fecha_solicitada < fecha_sugerida` o cuyo cliente excede su `cupo_credito` (CA-10), con enlace directo al detalle de cada pedido en un clic.
- **Sin N+1 (`apps/ventas/credito.py`):** se extrae `_saldo_pedido` y se agrega `exceden_cupo(pedidos)`, que reutiliza la misma regla de `revisar_credito` cargando de forma agrupada los pedidos comprometidos (`ESTADOS_CON_CREDITO`) en consultas constantes.
- **Pruebas y rendimiento (CA-91.1 a CA-91.5):** nuevas pruebas en `tests/cuentas/test_paneles.py` (`test_urgentes_o_fuera_de_cupo_en_panel_dueno` y `test_urgentes_o_fuera_de_cupo_sin_n_mas_uno`). Suite completa de `tests/cuentas` y `tests/ventas/test_evaluacion.py`: **1.010 aprobadas y 4 omitidas** (trigger PostgreSQL). Medición sobre copia temporal migrada de la demo de 24 meses (`datos_demo/catalogo.sqlite3`, 1.217 pedidos, 30 solicitudes GET `/`): **p50 = 41,0 ms, p95 = 43,8 ms, máx = 43,8 ms** (< 1.000 ms). Ruff check/format y mypy sin errores. `task.md` (`T12.8`) y `06_DECISIONES.md` (`D-67`) actualizados. Próxima tarea abierta: `T12.9` / `T12.11` (capturas de navegador y cierre E2E de I12).

## 2026-11-20 — Cierre local de I12 (T12.9 y T12.11: HU-89, HU-90, HU-91 y HU-103)

- **E2E y capturas por perfil (`tests/e2e/test_roles.py`, Edge/Playwright):** se adapta el arranque a `sync_playwright()` (evitando `SynchronousOnlyOperation` con `pytest-django`) y se amplía con `test_revision_por_perfil_y_capturas_i12`. Verificado en Edge (4/4 aprobadas en 17,95 s):
  - Cambio de rol activo a 390, 800 y 1280 px comprobando cambio de color `--rol`, menú, 403 en ruta sin permiso y registro `cambiar_rol_activo` en `Bitacora`.
  - 27 capturas revisadas visualmente en `backend/evidencia/i12/` (9 perfiles × 390, 800 y 1280 px), 7 colores `--rol` distintos para los perfiles de trabajador, tema público intacto en clientes, 0 desbordamiento horizontal y 0 errores de consola.
  - Hallazgo visual corregido durante la prueba: comentario multilínea `{# ... #}` en `templates/sitio/parciales/_preguntas_frecuentes.html` convertido a `{% comment %}...{% endcomment %}` para evitar texto filtrado en el pie público.
- **Revisión independiente de solo lectura (sin críticos ni altos) y correcciones aplicadas:**
  - M1 (`apps/cuentas/services.py` y `roles.py`): `_proteger_ultimo_dueno` evalúa `AsignacionRol` vigente mediante `Exists` (compatible con `select_for_update` en PostgreSQL) y `revocar_rol` lo ejecuta siempre que se intente retirar `Rol.DUENO`, sin depender del rol activo.
  - M2 (`apps/cuentas/roles.py`, `views_usuarios.py` y `templates/cuentas/usuario_detalle.html`): Administración ya no puede autoasignarse ni autoretirarse roles (`PermissionDenied` y formularios ocultos en la propia cuenta); nadie puede retirar su rol actualmente activo sin cambiar primero.
  - M3 (`apps/cuentas/views_usuarios.py` y `templates/cuentas/usuarios.html`): `/usuarios/` anota `requiere_segundo_factor` por asignaciones vigentes (incluyendo Finanzas y cuentas multi-rol) y el filtro por rol busca en `AsignacionRol` vigente.
  - M4 y mejoras menores: nuevas pruebas en `tests/cuentas/test_roles.py` y `test_matriz_roles.py` (redirección HTML a `mfa_activate_totp`, clientes 403 en selector de rol, protección de Dueño operando bajo otro rol y rechazo de asignación de Dueño por Administración), enlace directo `Gantt` en menú de Producción (`apps/sitio/menu.py`), acceso `Preguntas frecuentes` en `templates/paneles/administracion.html` e identidad `data-rol="operario"` en `frontend/taller.html` (recompilado con Vite).
- **Verificación final de I12:** `tests/cuentas` + `tests/sitio/test_menu_trabajador.py` (**1.016 aprobadas, 4 omitidas** de trigger PostgreSQL), `tests/e2e/test_roles.py` (**4/4 aprobadas** en Edge), frontend (**66/66 Vitest**, ESLint, `tsc --noEmit`, `vite build`), backend (`ruff check/format`, `mypy` 258 archivos, `bandit -ll` sin hallazgos medios/altos). `task.md` (`T12.9`, `T12.11`) y `spec.md` actualizados. I12 queda cerrado localmente; siguiente incremento en secuencia: **I16** (`T16.1`–`T16.14`).

## 2026-11-20 — I16 (T16.1, T16.2 y T16.3): base del flujo y bandeja «Por atender» (HU-108)

- **Cierre de T16.1 y T16.2:** tras cerrar T12.11, se verifican `Bitacora.rol` (`tests/cuentas/test_usuario_y_bitacora.py`) y `apps/flujo/etapas.py` + `responsables.py` (`tests/flujo/test_etapas.py`, 21/21 aprobadas).
- **Implementación de T16.3 (`apps/flujo`):**
  - `apps/flujo/rules.py`: permiso `flujo.ver_bandeja` para los 7 roles de trabajador (403 a clientes).
  - `apps/flujo/bandejas.py`: `por_atender(usuario)` y `roles_sin_responsable()`, con consultas constantes por sección (`select_related` + `Exists`, sin N+1): Bodega (materiales y recepción), Producción (confirmados con reserva completa sin orden), Comercial (por evaluar y por despachar/confirmar), Finanzas (despachos entregados sin documento base), Operario (lotes asignados vía `lotes_del_operario`) y Dueño (aprobaciones + derivación automática de secciones sin cuenta activa, CA-108.5).
  - Vista `/equipo/por-atender/` (`apps/flujo/views.py`, `urls.py`, `templates/flujo/por_atender.html`), enlazada desde `templates/paneles/dueno.html` (con aviso de secciones sin persona asignada), `finanzas.html` y `seccion.html`.
  - Cabecera de etapa actual en `apps/ventas/views.py` (`detalle`) y `templates/ventas/detalle.html` mostrando etapa, sección, derivación y fecha desde cuándo (CA-108.3).
  - `flujo:por_atender` incorporada a `tests/cuentas/matriz_roles.py`.
- **Verificación:** `tests/flujo`, `tests/cuentas/test_paneles.py`, `tests/cuentas/test_matriz_roles.py`, `tests/catalogo/test_listas_materiales.py` y `tests/ventas/test_vistas_pedido.py`: **781 aprobadas y 2 omitidas** (bloqueo PostgreSQL), incluyendo pruebas de CA-108.1, 108.3, 108.5, 108.6 (ningún enlace devuelve 403) y consultas constantes sin N+1 para todos los perfiles. Ruff check/format y mypy sin errores. Siguiente tarea: `T16.4` (avisos de traspaso en `notificaciones/eventos.py` con `responsable_de`).

## 2026-11-20 — I16 (T16.4): avisos de traspaso entre secciones y soporte multi-rol (HU-108)

- **Catálogo y eventos (`apps/notificaciones/catalogo.py`, `eventos.py`, `views.py`):** se agregan los 6 tipos de traspaso (`materiales_por_revisar`, `faltante_informado`, `orden_por_generar`, `lote_por_recibir`, `lote_recibido` y `despacho_por_facturar`) con `rol_destino`, conectados a las acciones de bitácora (`evaluar_pedido` excluyendo tienda, `dar_visto_bueno_materiales`, `informar_faltante_materiales`, `confirmar_propuesta`, `registrar_avance` al terminar el lote, `recibir_lote` y `resolver_despacho` al quedar entregado) y enlaces autorizados en `enlace()`.
- **Destinatarios y multi-rol (`apps/notificaciones/services.py`):** `_destinatarios()` resuelve cada rol receptor mediante `responsable_de()` para derivar al dueño cuando una sección no tiene cuenta activa (CA-108.5). `_distribuir()` crea recepciones para asignaciones vigentes aunque la persona esté operando bajo otro rol activo, habilitando traspasos en dos pasos dentro de una misma cuenta sin mezclar bandejas (CA-108.4).
- **Verificación:** `tests/flujo/test_avisos_traspaso.py` + `tests/flujo` + `tests/notificaciones`: **52 aprobadas, 1 omitida** (concurrencia PostgreSQL). Ruff check/format y mypy (22 archivos) sin errores. `task.md` (`T16.4`) actualizado. Siguiente tarea: `T16.5` (HU-109, `flujo/trazabilidad.py` y pestaña `/pedidos/<n>/trazabilidad/` con PDF).

## 2026-11-20 — I16 (T16.5): línea de tiempo del pedido y exportación PDF (HU-109)

- **Línea de tiempo (`apps/flujo/trazabilidad.py`):** `linea_de_tiempo(pedido, usuario)` construye en orden las 11 etapas de CA-109.1 (registro, evaluación, visto bueno de bodega, aprobación, confirmación, órdenes, avances resumidos por estación, recepción, despachos, entrega y documentos) leyendo directamente desde `Bitacora` (en una sola consulta combinada) y los registros operativos, sin copias aparte ni N+1. Las etapas sin hito aparecen como pendientes con su sección responsable (o «No aplica» en encargos de tienda).
- **Vista, permisos y PDF (`apps/flujo/rules.py`, `views.py`, `apps/ventas/urls.py`, `apps/produccion/etiquetas.py`):** permiso `flujo.ver_trazabilidad` para dueño, finanzas y las 3 jefaturas (403 a administración, operario y clientes). Ruta `/pedidos/<n>/trazabilidad/` (`ventas:trazabilidad`) con pestaña desde `templates/ventas/detalle.html` y acceso desde `templates/paneles/finanzas.html`. Los montos se muestran solo con `ventas.ver_importes` (ocultos en HTML y PDF para Bodega y Producción). `?formato=pdf` reutiliza `generar_pdf(html, estilos=None)` con respaldo imprimible y `Cache-Control: private, no-store`.
- **Verificación:** `tests/flujo/test_trazabilidad.py` + `tests/flujo` + `tests/cuentas/test_matriz_roles.py` + `tests/ventas/test_vistas_pedido.py`: **728 aprobadas** (incluyendo prueba con 50 eventos: ≤ 15 consultas y p95 < 1 s). Ruff check/format y mypy (10 archivos) sin errores. `task.md` (`T16.5`) actualizado. Siguiente tarea: `T16.6` y `T16.7` (HU-104, modelo `RevisionMateriales`, servicio `inventario/revisiones.py` y validación en `aprobar_pedido`).

## 2026-11-21 — I16 (T16.6 y T16.7): visto bueno de materiales de Bodega y exigencia al aprobar (HU-104)

- **Modelo y migración (`apps/inventario/models.py`, `0011_revisionmateriales.py`):** se agregan `ResultadoRevision` (`VISTO_BUENO`, `FALTANTE`) y `RevisionMateriales` con `UniqueConstraint` parcial (`invalidada_en__isnull=True` por pedido) y `CheckConstraint` que exige `fecha_reposicion` al informar faltante. No se borran registros: una revisión nueva marca `invalidada_en` en la anterior.
- **Servicio y permisos (`apps/inventario/rules.py`, `revisiones.py`, `views_movimientos.py`):**
  - Permiso `inventario.revisar_materiales` para `es_dueno | es_jefe_bodega` (incorporado en `MATRIZ_PEDIDO_POST` de `tests/cuentas/matriz_roles.py`).
  - `revisar_materiales()` bajo `transaction.atomic()` y `select_for_update()` del pedido, con idempotencia por `clave` (RN-06), desglose de materiales vía `materiales_de_pedido(pedido)` y registro en `Bitacora` (`dar_visto_bueno_materiales` o `informar_faltante_materiales` con `rol` activo). Si hay faltante real impide dar visto bueno; al informar faltante exige `fecha_reposicion >= hoy` y crea la evaluación de abastecimiento HU-82 (`guardar_evaluacion`).
  - `revision_vigente(pedido)` y `sigue_vigente(revision)` verifican que el disponible actual siga cubriendo lo necesario del detalle (CA-104.5).
  - `resumen_por_revisar_bodega(pedidos)` filtra y resume en lote (consultas constantes, 0 N+1) los pedidos `EVALUADO` sin visto bueno vigente para la bandeja de Bodega (`apps/flujo/bandejas.py`, CA-104.1), y `etapa_de(pedido)` avanza a `Etapa.APROBACION` cuando el pedido evaluado ya cuenta con visto bueno vigente.
  - Formularios de revisión en `/compras/disponibilidad/` y `/pedidos/<n>/` (`POST /inventario/pedidos/<n>/revisar/`).
- **Aprobación del dueño (`apps/ventas/aprobaciones.py`, `views.py`, `templates/ventas/detalle.html`):**
  - `aprobar_pedido()` exige visto bueno vigente para pedidos fuera de `Canal.TIENDA` (CA-104.0 y CA-104.3).
  - Si entre el visto bueno y la aprobación el disponible bajó del necesario (`not sigue_vigente(revision)`), invalida la revisión, emite el aviso `materiales_por_revisar` a Bodega y rechaza la aprobación pidiendo un nuevo visto bueno (CA-104.5).
  - Permite la excepción del dueño con `sin_visto_bueno=True` y motivo obligatorio, auditada como `aprobar_sin_visto_bueno` en `Bitacora` (CA-104.3). La reserva sigue ejecutándose únicamente al aprobar y liberándose al cerrar/vencer la propuesta (CA-104.4).
- **Verificación:** `tests/inventario/test_revisiones.py`, `test_reservas.py`, `tests/ventas/test_evaluacion.py`, `tests/flujo`, `tests/tienda`, `tests/catalogo/test_listas_materiales.py`, `tests/compras` y `tests/cuentas/test_matriz_roles.py`: **896 aprobadas** (incluyendo reversibilidad de `0011_revisionmateriales`). Ruff check, mypy (61 archivos) y bandit sin hallazgos medios/altos. `task.md` (`T16.6` y `T16.7`) actualizado. Siguiente tarea: `T16.8` (HU-105, órdenes de trabajo por Producción).

## 2026-11-21 — I16 (T16.8): órdenes de trabajo por Producción y verificación de reserva completa (HU-105)

- **Permisos y matriz (`apps/produccion/rules.py`, `01_DISENO.md` §2, `tests/cuentas/matriz_roles.py`):** `produccion.generar_orden` pasa a `es_dueno | es_jefe_produccion`. Se actualizan la matriz de diseño y las rutas parametrizadas (`produccion:preparar` GET y POST, `produccion:conflictos` GET) en `tests/cuentas/matriz_roles.py` (CA-105.2 y CA-105.5).
- **Verificación de reserva y excepción del dueño (`apps/produccion/services.py`, `views.py`, `templates/produccion/preparar.html`, `apps/flujo/trazabilidad.py`):**
  - `tiene_reserva_incompleta(pedido)` verifica tanto faltantes sin conciliar (`reservas_con_faltante(pedido)`) como ausencia de reserva vigente cuando existen listas de materiales activas para las variantes del pedido.
  - `generar_orden()` rechaza pedidos sin reserva completa salvo que el dueño autorice la excepción con `sin_reserva_completa=True` y motivo obligatorio (`PermissionDenied` si otro rol intenta activar la excepción), registrando `generar_orden_sin_reserva` en `Bitacora` y reflejándola en la trazabilidad del pedido (CA-105.3).
  - Al generar la orden y sus lotes con QR, el pedido pasa a `EstadoPedido.EN_PRODUCCION` y se emiten los avisos `lote_asignado` a los operarios de las estaciones activas (CA-105.4).
- **Verificación:** `tests/produccion`, `tests/planificacion`, `tests/flujo` y `tests/cuentas/test_matriz_roles.py`: **833 aprobadas** (incluyendo pruebas de CA-105.1 a CA-105.5 y prueba negativa del jefe comercial). Ruff check, mypy (40 archivos) y bandit (`-ll`) sin errores. `task.md` (`T16.8`) actualizado. Siguiente tarea: `T16.9` y `T16.10` (HU-106, recepción de producto terminado en Bodega).

## 2026-11-21 — I16 (T16.9 y T16.10): recepción de producto terminado en Bodega y saldo despachable (HU-106)

- **Modelo y migración (`apps/produccion/models.py`, `0008_recepcionlote.py`):** se agregan `MotivoDiferenciaRecepcion` (`FALTANTE`, `DEFECTO`) y `RecepcionLote` (`conformes` y `diferencia` con signo para correcciones en filas nuevas, `defecto` FK nula a `Defecto`, `corrige` FK nula a sí misma, `motivo`, `rol`, `clave` única y tres `CheckConstraint`). Nunca se borran ni editan filas existentes ni se modifica el inventario de materiales (CA-106.5).
- **Servicio y permisos (`apps/produccion/rules.py`, `recepciones.py`):**
  - Permiso `produccion.recibir_lote` para `es_dueno | es_jefe_bodega`.
  - `recibir_lote()` bajo `transaction.atomic()` y `select_for_update()` sobre `Lote`, con idempotencia por `clave` (CA-106.7), validación de que lo recibido acumulado (`conformes + diferencia`) no supere `terminadas_lote(lote)`, creación de `Defecto` cuando `motivo_diferencia == DEFECTO` (CA-106.2) y registro `recibir_lote` en `Bitacora`.
  - `recibidas_conformes(lote)`, `recibidas_por_lote(lotes)`, `terminadas_por_lote(lotes)` y fábrica `lote_recibido()` para las pruebas de despacho existentes.
- **Despacho y pantalla `/bodega/recepciones/` (`apps/ventas/despachos.py`, `rules.py`, `apps/produccion/views_recepciones.py`, `templates/produccion/recepciones.html`):**
  - `SaldoDespacho` suma `recibidas` y calcula `disponibles = max(0, recibidas - enviadas)` (CA-106.3).
  - `registrar_despacho()` bloquea los lotes del pedido con `select_for_update()` antes de validar el saldo disponible (CA-106.4).
  - `ventas.registrar_despacho` y `ventas.consultar_pedidos_internos` se extienden a `es_jefe_bodega` (CA-106.6; actualizados `01_DISENO.md` §2 y `tests/cuentas/matriz_roles.py`).
  - Nueva pantalla `/bodega/recepciones/` (`recepciones_bodega`) enlazada desde el menú de Bodega (`apps/sitio/menu.py`), la bandeja «Por atender» (`apps/flujo/bandejas.py`), los avisos `lote_por_recibir` (`apps/notificaciones/views.py`) y la línea de tiempo (`apps/flujo/trazabilidad.py`).
- **Verificación:** `tests/produccion/test_recepciones.py`, `tests/produccion`, `tests/flujo`, `tests/ventas`, `tests/cuentas/test_matriz_roles.py` y `tests/sitio/test_menu_trabajador.py`: **949 aprobadas** (incluyendo reversibilidad de `0008_recepcionlote` y pruebas de concurrencia para 2 recepciones y 2 despachos simultáneos). Ruff check, mypy (91 archivos) y bandit (`-ll`) sin errores. `task.md` (`T16.9` y `T16.10`) actualizado. Siguiente tarea: `T16.11` (HU-107, `Despacho.validacion` y `facturacion/facturable.py`).

## 2026-11-21 — I16 (T16.11): despacho facturable y factura con información validada (HU-107)

- **Modelo y migración (`apps/ventas/models.py`, `0011_despacho_validacion.py`, `despachos.py`):** se agregan `ValidacionDespacho` (`RECEPCION`, `MIGRACION`) y el campo `Despacho.validacion` (`null=True`). `registrar_despacho()` lo fija en `RECEPCION`, y la migración de datos reversible marca los despachos previos como `MIGRACION` para no bloquear su facturación (CA-107.4).
- **Regla única (`apps/facturacion/facturable.py`, `documentos.py`, `periodo.py`, `apps/flujo/bandejas.py`):**
  - `despachos_facturables(queryset)` filtra despachos con `estado=ENTREGADO`, `validacion__isnull=False` y sin documento base en `DocumentoDespacho`; `es_facturable(despacho)` reutiliza la misma consulta (CA-107.1 y CA-107.5).
  - `facturacion/periodo.py` (`despachos_facturables` y `emitir_factura_periodo`) y `flujo/bandejas.py` (`_tareas_finanzas`) reutilizan `facturable.py` sin duplicar la regla (CA-107.5).
  - `solicitar_documento()` exige `es_facturable(despacho)` antes de crear el documento o invocar al adaptador DTE (CA-107.3).
- **Vista de Finanzas (`apps/facturacion/views.py`, `views_periodo.py`, `templates/facturacion/documentos.html`, `periodo.html`):** `puede_facturar` usa `es_facturable(entrega)`, y cada despacho muestra el pedido, la validación de recepción en bodega y su responsable, la entrega y su responsable, y el enlace directo a la trazabilidad del pedido (CA-107.2).
- **Verificación:** `tests/facturacion/test_facturable.py`, `tests/facturacion`, `tests/flujo`, `tests/ventas` y `tests/test_historias_posteriores.py`: **179 aprobadas** (incluyendo reversibilidad de `0011_despacho_validacion` y prueba de que `openfactura.enviar` no recibe llamadas al rechazar un despacho sin validación). Ruff check, mypy (42 archivos) y bandit (`-ll`) sin errores. `task.md` (`T16.11`) actualizado. Siguiente tarea: `T16.12` (HU-110, `TiempoReferencia` con semilla `[S]`, `flujo/tablero.py` y tarjetas en los paneles).

## 2026-11-21 — I16 (T16.12): tablero del flujo y detección de pedidos detenidos (HU-110)

- **Modelo, migración y semilla (`apps/flujo/models.py`, `0001_initial.py`, `05_DATOS_SEMILLA.md`, `cargar_caso.py`):** se crea `TiempoReferencia(etapa, horas)` con `CheckConstraint(horas__gte=1)`, migración reversible con semilla inicial `[S]` de las 8 etapas (`evaluacion=8`, `materiales=8`, `aprobacion=24`, `orden=8`, `fabricacion=72`, `recepcion=8`, `entrega=24`, `facturacion=24`) y sincronización idempotente (`get_or_create`) en `cargar_caso`.
- **Servicio y permisos (`apps/flujo/tablero.py`, `rules.py`, `views.py`, `urls.py`, `templates/flujo/tablero.html`):**
  - Permisos `flujo.ver_tablero` (`es_dueno | es_jefe_comercial | es_jefe_bodega | es_jefe_produccion | es_finanzas`) y `flujo.configurar_tiempos` (`es_dueno`).
  - `_etapas_en_lote()`, `pedidos_por_etapa(usuario)` y `detenidos(usuario)` calculan la etapa actual y la permanencia de todos los pedidos activos en un número constante de consultas (0 N+1), filtrando para cada perfil únicamente las etapas de su área (o las 8 para el dueño, CA-110.1 y CA-110.4).
  - `actualizar_tiempo_referencia()` permite al dueño editar las horas de referencia por etapa bajo `transaction.atomic()` y `select_for_update()`, registrando `configurar_tiempo_referencia` en `Bitacora` (CA-110.2).
  - Vista `/equipo/flujo/` (`flujo:tablero`, agregada a `tests/cuentas/matriz_roles.py`) con conteo por etapa, tabla de pedidos detenidos con sección y antigüedad en horas (CA-110.3) y formulario de configuración exclusivo del dueño.
- **Integración en paneles (`apps/cuentas/paneles.py`):** se agrega la tarjeta `flujo` a `indicadores_del_mes` del dueño (7 indicadores dentro del rango 6–8 de CA-91.3 y CA-110.1) y a `tarjetas_del_dia` de los jefes de sección y Finanzas (CA-110.4).
- **Verificación:** `tests/flujo/test_tablero.py`, `tests/flujo`, `tests/cuentas/test_paneles.py` (incluyendo `test_tope_de_consultas_del_panel`) y `tests/cuentas/test_matriz_roles.py`: **772 aprobadas**. Ruff check, mypy (44 archivos) y bandit (`-ll`) sin errores. `task.md` (`T16.12`) actualizado. Siguiente tarea: `T16.13` (HU-111, pedido de demostración en `preparar_demo` y guion en `docs/DEMO_SERVIDOR.md`).

## 2026-11-21 — I16 (T16.13): pedido de demostración en `preparar_demo` y guion en `docs/DEMO_SERVIDOR.md` (HU-111)

- **Pedido de demostración (`apps/sitio/management/commands/preparar_demo.py`):** `_preparar_pedido_flujo()` asegura stock físico mínimo de materiales (`CUE-NEG`, `HEB-EST`, `REM-PAS`, `HIL-TIN`) y crea de forma idempotente (por `CLAVE_PEDIDO_DEMO_FLUJO`) el pedido de 100 correas `C4-L` color Negro del cliente empresa `CL-01` en estado `EVALUADO`, con sus 4 líneas por largo y registros de `Bitacora` (`solicitar_pedido` y `evaluar_pedido`, CA-111.1).
- **Guion de demostración (`docs/DEMO_SERVIDOR.md`):** se documenta la tabla de usuarios por sección y el recorrido paso a paso de las 8 etapas del flujo integrado, incluyendo la nota de uso del adaptador DTE falso en pruebas y del ambiente de prueba de OpenFactura en el servidor de demostración (CA-111.4 y CA-111.5).
- **Verificación:** `tests/cuentas/test_acceso_directo_demo.py` y `tests/sitio/test_demo_local.py`: **18 aprobadas** (incluyendo reintento idempotente sin duplicados sobre base aislada y verificación de que `materiales_de_pedido` no reporta faltantes). Ruff check, mypy y bandit (`-ll`) sin errores. `task.md` (`T16.13`) actualizado. Siguiente tarea: `T16.14` (cierre de I16: E2E `tests/e2e/test_flujo_integrado.py`, revisión por perfil con capturas, revisor independiente y bitácora).

## 2026-11-21 — Cierre de I16 (T16.14): E2E del flujo integrado, revisión visual y auditoría independiente (HU-104 a HU-111)

- **E2E en Playwright (`backend/tests/e2e/test_flujo_integrado.py`):** 2/2 pruebas aprobadas en Edge con adaptador DTE falso (`OPENFACTURA_MODO="falso"`, CA-111.5):
  1. `test_flujo_integrado_con_un_usuario_por_seccion`: recorre las 8 etapas del pedido de 100 correas (`CL-01`) desde evaluación comercial, visto bueno de bodega en `/compras/disponibilidad/`, aprobación y confirmación del dueño, generación de OT en Producción, avance en taller por el operario, recepción de 98 conformes y 2 con defecto en `/bodega/recepciones/`, rechazo del intento de despachar 99 y despacho/entrega de las 98 por Comercial, hasta la emisión de la factura simulada en Finanzas y la verificación de los 11 hitos en `/pedidos/<n>/trazabilidad/` (CA-111.2).
  2. `test_flujo_integrado_con_una_cuenta_multirrol_cambiando_rol_activo`: recorre las mismas 8 etapas con una sola cuenta multi-rol usando `/equipo/elegir-rol/` y el selector `POST /equipo/rol/` del encabezado, comprobando que cada hito en la línea de tiempo y en `Bitacora` conserva el rol activo con el que se ejecutó ese paso (CA-108.4 y CA-111.3).
- **Revisión visual por perfil (`backend/evidencia/i16/`):** 12 capturas generadas e inspeccionadas visualmente: bandejas «Por atender» de Comercial (evaluación y despacho), Bodega (materiales y recepción), Dueño (aprobación), Producción (orden), Operario (fabricación) y Finanzas (facturación), trazabilidad completa a 390, 800 y 1280 px sin desbordamiento horizontal y tablero del flujo a 1280 px.
- **Revisor independiente de solo lectura:** 0 hallazgos críticos, 0 altos, 3 medios y 3 bajos. Se corrigieron los 6 hallazgos antes de cerrar:
  - `M-01` (`apps/flujo/etapas.py`, `apps/flujo/tablero.py`): cuando la orden está `TERMINADO` y todos sus lotes tienen recepción completa en `RecepcionLote`, la etapa actual pasa a `Etapa.ENTREGA` (`Jefe comercial`) en vez de permanecer en `Etapa.RECEPCION`.
  - `M-02` (`apps/inventario/revisiones.py`, `apps/compras/views_disponibilidad.py`): `evaluados_para_bodega()` elimina el N+1 en `/compras/disponibilidad/` calculando los pedidos evaluados, sus materiales y revisión vigente en consultas constantes.
  - `M-03` (`apps/flujo/bandejas.py`, `tests/flujo/test_bandejas.py`): `_tareas_comercial()` filtra los pedidos `EN_PRODUCCION` por `Exists(RecepcionLote(..., conformes__gt=0))` para no mostrar despachos a Comercial antes de que Bodega confirme recepción.
  - `B-01` (`apps/produccion/recepciones.py`): `terminadas_por_lote()` lee los avances de término de la última estación activa (`order_by("-orden").first()`) en vez del mínimo de todas las estaciones activas.
  - `B-02` (`apps/notificaciones/services.py`): los 6 tipos de traspaso (`materiales_por_revisar`, `faltante_informado`, `orden_por_generar`, `lote_por_recibir`, `lote_recibido`, `despacho_por_facturar`) se agregan a `_puede_resolver()` y `reconciliar_resueltas()`.
  - `B-03` (`apps/flujo/views.py`): `trazabilidad_pedido` usa `Pedido.objects.for_user(usuario)` por defensa en profundidad.
- **Verificación final:** `166 passed, 5 skipped` (bloqueos concurrentes que requieren PostgreSQL real) en las suites unitarias/integrales de I16 + `2 passed` en `tests/e2e/test_flujo_integrado.py` (Edge). `ruff check`, `mypy` (142 archivos) y `bandit -ll` sin hallazgos. **Incremento I16 cerrado localmente** (`T16.1` a `T16.14` en `[x]`). Siguiente incremento según el orden acordado: **I13 — Facturación por período (`T13.1` a `T13.7`)**.

## 2026-11-21 — I13 (T13.1 a T13.6) y I14 (T14.10): facturación por período, resumen mensual con CSV y cobertura de coincidencia

- **Facturación por período (`T13.1` a `T13.5`, `tests/facturacion/test_periodo.py`):** se completan y verifican las pruebas de unicidad de `DocumentoDespacho` y reversibilidad de `0004_facturacion_periodo`, sincronización con `facturacion/facturable.py`, exclusión de despachos sin recepción de Bodega, selección parcial, aviso de plazo del día 10 del mes siguiente sin bloqueo, idempotencia por clave, bitácora y notificación `factura_periodo`, cuerpo JSON con `Referencia` tipo 52 enviado a OpenFactura verificado con `respx_mock`, prueba de concurrencia en 2 hilos (PostgreSQL) y matriz negativa por rol en `/facturacion/periodo/`.
- **Resumen mensual de facturación (`T13.6`, HU-93):** se implementan `apps/facturacion/resumen.py` (`resumen_mensual`), `apps/facturacion/views_resumen.py`, `templates/facturacion/resumen.html`, ruta `/facturacion/resumen/` (`resumen_facturacion`), enlace en el menú de Finanzas y entrada en `tests/cuentas/matriz_roles.py`. Cuadra facturado (con notas de crédito), pendiente de facturar (`facturable.py`), cobrado (`Pago`) y vencido (`cobranza_vencida`), con exportación CSV sanitizada (`?formato=csv`) y permiso exclusivo para Finanzas y Dueño (`tests/facturacion/test_resumen.py`).
- **E2E I13 (`tests/e2e/test_factura_periodo.py`):** escrito y listo para ejecutar en Edge fuera de sandbox al cierre.
- **Cobertura de `motores/coincidencia.py` (`T14.10`):** verificada en **100 %** (27/27 sentencias) con pruebas de propiedades en `tests/motores/test_coincidencia.py`.
- **Verificación:** `tests/facturacion` (`14 passed, 1 skipped` PostgreSQL) + `tests/motores/test_coincidencia.py` (`3 passed`, 100 % cobertura) + `ruff`, `mypy` (13 archivos) y `bandit -ll` sin errores. Siguiente incremento: **I15 — BI integrado (`T15.1` a `T15.9`)**.

## 2026-11-21 — I15 (T15.1 a T15.8): app `bi`, carga idempotente, conciliación, panel `/bi/` por área y rendimiento

- **Modelo analítico y migración (`apps/bi/models.py`, `0001_initial.py`):** se crea la app `apps.bi` con 6 dimensiones (`DimFecha`, `DimCliente`, `DimProducto`, `DimMaterial`, `DimEstacion`, `DimArea` con semilla reversible de las 5 áreas), 8 tablas de hechos (`HechoVenta`, `HechoDespacho`, `HechoDocumento`, `HechoPago`, `HechoInventario`, `HechoConsumo`, `HechoCompra`, `HechoProduccion`, incorporando recepciones de Bodega y horas de flujo/etapa de I16) y `CargaBI`.
- **Carga, conciliación y tarea nocturna (`apps/bi/carga.py`, `conciliacion.py`, `tasks.py`, `config/celery.py`):**
  - `cargar(desde, hasta, clave, usuario)` sincroniza dimensiones y regenera de forma atómica e idempotente los hechos de la ventana deslizante conservando `origen` (`real`/`sintetico`/`historico`), con `huella` SHA-256 y registro en `Bitacora`.
  - `conciliar(desde, hasta)` verifica diferencia $0 en ventas netas y pagos, y 0 unidades contra las tablas transaccionales (CA-101.3).
  - Tarea `bi.cargar_nocturna` registrada en `beat_schedule` a las 02:00 y botón «Actualizar ahora» (`POST /bi/actualizar/`) exclusivo del dueño.
- **Consultas, panel `/bi/` y permisos (`apps/bi/consultas.py`, `rules.py`, `views.py`, `urls.py`, `templates/bi/panel.html`, `apps/sitio/menu.py`):**
  - Pestañas por área con `aria-current`, filtros en URL (`area`, `desde`, `hasta`, `cliente`, `producto`), tablas accesibles, exportación CSV por tabla e isla `analitica`.
  - Permisos `bi.ver_panel`, `bi.ver_area` (dueño ve las 5 áreas; cada jefe solo la suya; 403 en áreas ajenas y para Administración/Operario) y `bi.ejecutar_carga`; redirecciones 301 desde `analisis_redirigir_bi` e `indicadores_redirigir_bi`; enlace BI del menú del dueño actualizado a `bi:panel`.
- **E2E preparados (pendientes de ejecución en Edge fuera de sandbox con aprobación del usuario):** `tests/e2e/test_factura_periodo.py` (T13.7), `tests/e2e/test_mayoristas_y_sitio.py` (T14.13) y `tests/e2e/test_bi.py` (T15.9).
- **Verificación:** `tests/bi` + `tests/indicadores` (`55 passed, 2 skipped` PostgreSQL, incluyendo p95 < 1,5 s con 24 meses y ≤ 12 consultas sin N+1) + `tests/cuentas/test_paneles.py` + `tests/cuentas/test_matriz_roles.py`. `ruff check`, `mypy` (10 archivos) y `bandit -ll` sin errores. `task.md` (`T15.1` a `T15.8`) actualizado.

## 2026-11-21 — Cierre E2E de I13 (T13.7), I14 (T14.13) e I15 (T15.9)

- **Ejecución E2E en Edge (`--browser-channel=msedge`):** `3 passed in 10.74s` sobre `tests/e2e/test_factura_periodo.py`, `tests/e2e/test_mayoristas_y_sitio.py` y `tests/e2e/test_bi.py`.
- **Evidencia visual inspeccionada:**
  - `backend/evidencia/i13/`: vista previa de factura por período (`$20.000 / $3.800 / $23.800`), emisión simulada y `/facturacion/resumen/` cuadrando `$23.800` bajo el color verde botella de Finanzas.
  - `backend/evidencia/i14/`: ficha pública `/catalogo/<slug>/` sin datos internos, botón «Mayorista», formulario de solicitud mayorista y bandeja del dueño.
  - `backend/evidencia/i15/`: panel `/bi/` para Dueño (dorado, enlace BI activo, 5 pestañas, aviso de conciliación con diferencia `$0` y `0` unidades, botón «Actualizar ahora» y CSV por tabla) y para Finanzas (verde botella, solo pestaña Finanzas y `403` en área ajena).
- **Estado del plan `I12_I15`:** todas las tareas de **I12, I16, I13, I14 e I15** quedaron cerradas localmente (`[x]` en `docs/especificaciones/I12_I15/task.md`). Quedan fuera del alcance de estas tareas la publicación en `talabarteriachillan.cl` y las operaciones `git`, sujetas a instrucción explícita del usuario.

## 2026-11-21 — Concurrencia en PostgreSQL 17

Se inició solo PostgreSQL con Docker Compose. La primera creación de la base de pruebas detectó que la migración de slug de Producto intentaba crear dos veces el índice de patrones de PostgreSQL. Se desactivó el índice temporal de la columna nullable en catalogo.0009 para crearlo al aplicar la unicidad definitiva. Con una nueva base de pruebas pasaron las tres verificaciones de concurrencia: factura por período, recepción de un mismo lote y despacho sobre un mismo saldo recibido (3 aprobadas en 9,73 s).

## 2026-11-21 — Consulta de facturas por período en el portal mayorista

Se agregó Facturas en el menú del cliente empresa. La vista lista solo las facturas por período emitidas de su empresa con folio, fecha, neto, IVA y total. La prueba de aislamiento valida que un parámetro de cliente no expone otra empresa ni documentos pendientes. Pasaron 139 pruebas en SQLite (2 omitidas por requerir PostgreSQL), 6 en PostgreSQL y el recorrido de Finanzas a cliente mayorista en Edge. Evidencia en backend/evidencia/i13/04-facturas-mayorista-1280.png.

## 2026-11-21 — Precio mayorista por defecto

Cuando una empresa no tiene un precio especial vigente ni existe un precio mayorista general vigente, el catálogo calcula su precio como el 90 % del neto minorista general vigente, redondeado a dos decimales. La ficha de precios internos indica cuándo está aplicando el descuento por defecto. El portal, el carro y el registro de pedidos comparten el cálculo. Se verificó la precedencia de precios, la elección por vigencia y el redondeo. Regresión de catálogo, portal, ventas y tienda con 411 aprobadas y 10 omitidas en SQLite, más la nueva prueba focalizada aprobada.

## 2026-11-21 — Publicación de I12 a I16 y precio mayorista en la demo HTTPS

Publicación autorizada en talabarteriachillan.cl. Se transfirieron 883 archivos y se aplicaron 15 migraciones, primero sobre una copia consistente de SQLite y luego sobre la base demo activa. El código de la publicación tiene SHA-256 d88ad341fa52e15e6a1793bde67cf35a766b1e215f4151213c3e522fbe598986. Se conservaron 9 cuentas, sus credenciales y los 1.219 pedidos. Respaldo de código, base y estáticos en /var/backups/correas-itata/version-completa-20261121-01.

Nginx verificó los recursos del manifest antes de arrancar los servicios. Web, worker y beat iniciaron correctamente. En HTTPS, salud confirmó SQLite, Redis y Celery, la portada y el catálogo devolvieron 200 con los nuevos archivos CSS y JS, y BI, bandeja, facturación por período, resumen y facturas del portal devolvieron 302 sin sesión. No se realizaron emisiones ni compras, ni se modificó la configuración privada. Los scripts quedaron en despliegue_2026-11-21.

## 2026-11-21 — Pedidos y trabajos listos para emitir

Finanzas muestra el estado del pedido, ofrece el filtro «Ver pedidos listos para emitir» y enlaza al detalle de documentos con la acción de boleta o factura según el tipo de cliente. La vista reutiliza la regla de HU-107 y deja de mostrar el despacho como pendiente cuando se registra un documento base. Una prueba recorre el filtro, el detalle y la emisión simulada de la boleta desde Finanzas. Regresión de facturación, paneles y permisos: 782 aprobadas y una omitida en SQLite por requerir PostgreSQL.

## 2026-11-21 — Planificación de I17

Se registran HU-112 a HU-114: lista y ficha común con acciones por rol y etapa, documentos operativos imprimibles y factura agrupada con neto, IVA y total. La boleta operativa corresponde a un pedido; la factura puede vincular varios pedidos del mismo cliente. La consulta Desde/Hasta puede cruzar meses. La emisión consolidada entre meses y el tratamiento de correcciones posteriores se validarán antes de implementar esas operaciones. Especificación, plan y tareas en docs/especificaciones/I17. Estado planificado.


## 2026-11-21 — Implementación de I17 (HU-112, HU-113 y HU-114)

- **Decisiones registradas (`docs/06_DECISIONES.md` D-68 y `docs/especificaciones/I17/`):** alcance de Operario en vista en línea de trabajos (cliente, productos y cantidades sin valores, costos ni envío), origen de datos de envío desde cuenta cliente/mayorista o retiro en taller + `Despacho`, y consulta `Desde/Hasta` con emisión agrupada por mes calendario conforme a D.L. 825 art. 55.
- **HU-112 — Lista y ficha de trabajos compartidas (`apps/flujo/rules.py`, `tablero.py`, `trabajos.py`, `views_trabajos.py`, `urls.py`, `templates/flujo/trabajos_lista.html`, `trabajo_ficha.html`, `templates/sitio/parciales/_encabezado_trabajador.html`):**
  - Entrada «Trabajos» (`/equipo/trabajos/`) y ficha común (`/equipo/trabajos/<numero>/`) con permisos separados de `ventas.consultar_pedidos_internos` (`flujo.ver_trabajos`, `flujo.ver_ficha_trabajo`).
  - `etapas_para_pedidos()` reutiliza `_etapas_en_lote()` en consultas constantes sin N+1; filtros inclusivos `Desde/Hasta` en zona `America/Santiago` para creación, finalización, entrega confirmada (`Exists`) y emisión (`Exists`, incluyendo `DocumentoDespacho`), sin duplicar filas al paginar.
  - Operario acotado a pedidos de sus estaciones responsables o con avances propios, mostrando nombre del cliente, productos y cantidades sin valores ni envío; Administración en solo lectura sin acciones operativas, importes ni envío; clientes reciben 403 y conservan su portal.
  - Matriz de roles actualizada en `tests/cuentas/matriz_roles.py`.
- **HU-113 — Documentos operativos imprimibles (`apps/flujo/documentos_operativos.py`, `views_documentos.py`, `static/flujo/documento_operativo.css`, `templates/flujo/doc_*.html`):**
  - Ficha de trabajo (disponible desde `CONFIRMADO`, siempre sin importes), boleta operativa única por pedido (disponible desde la primera entrega confirmada, con entregas parciales, saldo pendiente, rótulo «Documento operativo interno — Sin validez tributaria», importes condicionados a `ventas.ver_importes` y sin crear DTE ni llamar a OpenFactura) y datos de envío por despacho (destinatario/dirección desde cliente o punto de retiro en taller, restringido a Dueño, Comercial y Bodega).
  - Vista previa HTML con impresión compatible con CSP (sin handlers inline) y descarga PDF reutilizando `generar_pdf` (`URLFetcher` restringido a `data:`) con fallback controlado si falta Pango en Windows.
- **HU-114 — Factura agrupada y consulta por rango (`apps/facturacion/periodo.py`, `views_periodo.py`, `views.py`, `templates/facturacion/periodo.html`, `documentos.html`, `docs/especificaciones/I17/rectificacion_alcance.md`):**
  - Modo «Por rango Desde/Hasta» sobre fecha de entrega confirmada (conservando el modo mensual de HU-92), reutilizando `facturable.py` (HU-107).
  - Detección de cruces de mes en vista previa con aviso explícito del D.L. 825 art. 55 y emisión agrupada por mes calendario compatible con `DocumentoTributario.periodo`, `DocumentoDespacho`, resumen mensual, BI y portal mayorista.
  - `ventas:documentos` ahora incluye las facturas agrupadas vinculadas vía `DocumentoDespacho` (y muestra el folio sin separador de miles).
  - Alcance de rectificación posterior a la emisión documentado en `docs/especificaciones/I17/rectificacion_alcance.md` (T17.8).
- **Verificación:** `tests/facturacion/`, `tests/flujo/`, `tests/cuentas/test_matriz_roles.py`, `tests/sitio/test_menu_trabajador.py` y `tests/portal/`: **950 aprobadas, 2 omitidas** (bloqueo concurrente PostgreSQL), con **90,85 % de cobertura** en los módulos de I17 (`views_trabajos.py` 100 %, `views_documentos.py` 98 %, `documentos_operativos.py` 97 %, `views_periodo.py` 93 %, `periodo.py` 86 %, `trabajos.py` 83 %). `manage.py check`, `ruff check`, `ruff format --check`, `mypy` (27 archivos) y `bandit -ll` sin errores.
- **Pendientes explícitos:** ejecución de pruebas de concurrencia en PostgreSQL real (Docker), verificación de generación de bytes PDF con WeasyPrint en Linux/Docker, E2E en navegador (móvil/tablet `800 × 1280`/escritorio) y publicación autorizada por separado.

## 2026-11-21 — Cierre de verificación I17 (PostgreSQL 17, WeasyPrint en Docker y E2E en Edge)

- **PostgreSQL 17 (Docker `postgres:17`):** `tests/facturacion/test_periodo.py`, `test_rango_agrupado.py`, `tests/flujo/test_trabajos.py` y `test_documentos_operativos.py`: **16 aprobadas, 0 omitidas** en `11,13 s`, incluyendo la prueba de concurrencia real con bloqueo de filas en `emitir_factura_periodo`.
- **WeasyPrint real en contenedor Linux (`correas-itata-beat-1`):** `generar_pdf()` con `/app/static/flujo/documento_operativo.css` generó un PDF válido (`%PDF-`, **3.209 bytes**) sin errores.
- **E2E en Playwright (`backend/tests/e2e/test_i17_trabajos_y_facturacion.py`, Edge):** **1 aprobada en `7,84 s`**: recorre `/equipo/trabajos/` en tablet (`800 × 1280`, sin desbordamiento horizontal), abre la ficha común y los tres documentos operativos imprimibles, y ejecuta la consulta por rango `Desde/Hasta` cruzando meses en `/facturacion/periodo/?modo=rango` verificando el aviso del D.L. 825, los grupos mensuales y la emisión simulada del primer mes.
- **Estado de I17:** cerrado localmente (`T17.1` a `T17.9` en `[x]`). Queda fuera de alcance la publicación remota en `talabarteriachillan.cl` hasta autorización explícita.

## 2026-11-21 — Publicación de I17 en la demo HTTPS

Se publicaron 901 archivos (paquete SHA-256 3157c6f8de1073cecb7025ee7a17a0c5b25e5ec9398e04d1d94374f09a489dfb). En una copia de la base con sesión de dueño se verificaron la lista de trabajos, la ficha, facturación por rango y el PDF real de la boleta operativa. La base activa no tenía migraciones pendientes y conservó 13 cuentas y 1.219 pedidos. Salud HTTPS confirmó base, Redis y Celery; Trabajos y facturación por rango redirigieron al ingreso sin sesión; CSS nuevo y de impresión respondieron 200. Respaldo en /var/backups/correas-itata/version-completa-20261121-i17. Scripts en despliegue_2026-11-21_i17.

## 2026-11-21 — Corrección de las 3 pruebas E2E pendientes

- **Causa:** las pruebas no se actualizaron tras I12 e I16. `test_evaluacion` y `test_operacion_posterior` buscaban los grupos Producción e Indicadores en el menú, pero el menú del dueño quedó plano (D-60). `test_evaluacion` además aprobaba sin el visto bueno de Bodega que exige el flujo integrado (HU-104 a HU-111). `test_taller` llamaba al ORM dentro del bloque de Playwright síncrono (SynchronousOnlyOperation) y esperaba el texto de despachos anterior a la recepción en bodega.
- **Cambios (solo pruebas, sin cambios en la app):** navegación directa a `planificacion:configurar` y `tablero`; aprobación por la excepción documentada con motivo; `lote_recibido` ejecutado en otro hilo (`ThreadPoolExecutor`); textos esperados con "recibidas conformes en bodega".
- **Verificación:** `pytest tests/e2e -m e2e --browser-channel msedge`: **35 aprobadas de 35** en 140,27 s (SQLite). Ruff sin hallazgos.

## 2026-11-21 — Suite completa en PostgreSQL 17 y corrección del separador de miles en atributos

- **Suite completa en PostgreSQL 17 (Docker, 127.0.0.1):** la primera corrida dio 2.221 aprobadas y 1 fallida (`tests/sitio/test_sitio_publico.py::test_en_linea_lleva_a_la_tienda_y_cotizar_a_whatsapp`), que pasaba aislada y en SQLite.
- **Causa (defecto real de la app):** con `USE_THOUSAND_SEPARATOR = True`, `{{ objeto.pk }}` dentro de atributos HTML se imprime con punto desde el 1.000 (`?producto=1.135`). En PostgreSQL las secuencias superan 999 durante la suite y el enlace "Ver en la tienda" dejaba de apuntar al producto. El mismo riesgo existía en `value`, `id`, `for` y `href` de formularios y enlaces (portal mayorista, tienda, compras, facturación, despachos, reclamos, recepciones, taller y panel de finanzas), y en campos numéricos con cantidades de 1.000 o más.
- **Corrección:** `|unlocalize` (con `{% load l10n %}`) en identificadores dentro de etiquetas y en `value`, `min`, `max` y `step` de campos numéricos de 10 plantillas. Nueva prueba `tests/test_plantillas_localizacion.py` que revisa todas las plantillas y comprueba el filtro.
- **Verificación:** PostgreSQL 17: **2.224 aprobadas, 0 fallidas, 5 omitidas** (PDF de etiquetas por Pango), cobertura **93,61 %** (17.726 sentencias), en 339,85 s, incluidas las 25 de concurrencia y las 4 del trigger de la bitácora. E2E en Edge: **35 de 35** en 85,96 s. Ruff sin hallazgos.
- **Pendiente:** publicar la corrección de plantillas en la demo HTTPS (requiere autorización).

## 2026-11-21 — Publicación de la corrección del separador de miles en la demo HTTPS

Por autorización del usuario se publicaron en talabarteriachillan.cl las 10 plantillas con `|unlocalize` (script `despliegue_2026-11-21_plantillas/publicar.py`). Antes de copiar se comprobó que el servidor tenía la versión previa idéntica, salvo las líneas corregidas; las originales quedaron respaldadas en `/var/backups/correas-itata/plantillas-unlocalize-20261121/`. Se aplicó `restorecon` a las plantillas y se reinició `correas-itata-web` (activo). Verificación: catálogo, tienda e inicio responden 200 por HTTPS, los enlaces "Ver en la tienda" usan identificadores sin punto y el registro del servicio no muestra errores en los 5 minutos posteriores. Sin cambios de base de datos, estáticos ni dependencias.

## 2026-11-23 — Refactorización y modularización final (sin cambios funcionales)

- **Respaldo:** antes de tocar código se tomó una línea base en un repositorio git externo (`C:\proyectos\Nueva Empresa\respaldo_refactor_2026-11-23.git`, commit `588aa31`), fuera del proyecto: el repositorio de la app sigue sin git. Línea base: 2.214 pruebas aprobadas en SQLite, mypy y ruff limpios salvo 3 líneas largas y 24 archivos sin formato.
- **Auditoría:** tres revisiones de solo lectura (estructura y duplicación, seguridad y rendimiento, frontend y plantillas). Sin hallazgos críticos de seguridad: permisos por objeto, pagos, webhooks, CSP, subidas y límites de frecuencia ya estaban bien resueltos.
- **Módulos comunes:** nuevo `apps/comun/` (sin modelos): `montos.py` (`entero_clp`, `pesos`), `fechas.py` (`inicio_dia`, `limites_dias`), `textos.py`, `api.py` (`api_con_permiso`, `error_json`). Reemplazan 5 copias del recorte de motivo, 6 de redondeo y formato CLP, 3 de límites de día y el preámbulo 401/403/422 de 3 APIs. `apps/cuentas/permisos.py` (`exigir_permiso`) reemplaza 3 copias de `_exigir`.
- **Particiones con fachada (los imports existentes no cambian):** `catalogo/services.py` 620 → 67 líneas (`montos`, `precios`, `listas_materiales`); `catalogo_web.py` 528 → 364 (`en_linea`); `cuentas/paneles.py` 820 → paquete (`base`, `dia`, `dueno`, `indicadores`); `notificaciones/services.py` 512 → 208 (`resolucion` con tabla de resolutores, `destinatarios`, `atencion`, `mantenimiento`).
- **Dependencias:** `cobranza_vencida` pasa a `ventas/cobranza.py` (facturación ya no depende del panel de inicio); `indicadores/umbrales.py`, `indicadores/consultas.py` (OTIF que estaba copiado en paneles y tablero), `produccion/taller.py` (`lotes_del_operario` fuera de un módulo de vistas).
- **Lógica fuera de las vistas:** planificación (`guardar_tiempo`, `guardar_excepcion`, `quitar_excepcion`, `configurar_estacion`, con el bloqueo de configuración antes de validar) y compras (`configurar_mezcla`, `confirmar_deuda`) quedan en servicios con `atomic`, `select_for_update` y bitácora; las vistas ya no envuelven el render en una transacción.
- **Correcciones encontradas en la revisión:**
  - `reservar_pt` lanzaba `KeyError` (500) si el pedido tenía una línea ya entregada completa. Prueba de regresión que falla con el código anterior.
  - Tablero de flujo: se calculaba dos veces por petición y leía toda la bitácora; ahora una sola pasada filtrada por `(entidad, entidad_id)`, que usa el índice existente.
  - Historial de despachos sin precarga de variante y producto (N+1).
  - Filtros `__date` sobre `DateTimeField` en paneles e indicadores reemplazados por rangos con zona, que pueden usar índice en PostgreSQL (prueba de borde a las 23:30 del último día del mes).
  - Carga BI: candado `pg_advisory_xact_lock` para que dos cargas simultáneas no choquen por la versión.
  - Paginación unificada en `sitio/parciales/_paginacion.html` (15 plantillas) con `{% querystring %}`: conserva los filtros y el número de página ya no sale como `1.000`.
  - CSP: la vista de impresión de trazabilidad tenía un `<style>` en línea bloqueado (pasa a `static/flujo/trazabilidad.css`); los documentos operativos comparten `flujo/_doc_base.html` y `static/flujo/imprimir.js` en vez de tres scripts en línea.
- **Frontend:** `src/comun/api.ts` (`pedirJson`, `leerJsonScript`), `zod.ts` (configuración `jitless` en un solo lugar), `formato.ts` (formatos de Chile y hora en America/Santiago) y `useConsulta.ts` (máquina de estados de Evaluador y Simulador, descarta respuestas si la isla se desmonta). Analítica tolera un JSON roto y el taller arranca aunque el navegador bloquee `sessionStorage`.
- **Verificación:** SQLite 2.231 aprobadas y 34 omitidas; ruff, `ruff format`, mypy (312 archivos), `manage.py check`, `makemigrations --check` y bandit `-ll` sin hallazgos; frontend `tsc`, ESLint, 69 pruebas Vitest y `npm run build` correctos. Revisión final de solo lectura del diff completo: un defecto introducido (bloqueo de estación después de validar) corregido.
- **Pendiente:** publicar en talabarteriachillan.cl (requiere autorización).

## 2026-11-23 — Causa de las fallas de PostgreSQL y del E2E del taller

- **PostgreSQL (5 fallas y 7 errores de preparación en la suite completa, cada archivo pasaba solo):** seis pruebas de reversibilidad de migraciones (`bi`, `facturacion` ×2, `flujo`, `inventario`, `produccion`) revertían una app y luego avanzaban solo esa app. Revertir también deshace las migraciones de otras apps que dependen de ella (`ventas.0012`, que agrega `origen_atencion`, depende de `produccion`), y no se reaplicaban: las pruebas siguientes heredaban una base a medias. El 21-11 no aparecía porque `ventas.0012` es posterior. Se agregó el fixture `restaurar_migraciones` en `tests/conftest.py`, que al terminar (pase o falle) migra a las hojas del grafo y comprueba que no queden migraciones pendientes; lo usan las seis pruebas. Antes de esto también se aplicaron las 47 migraciones atrasadas de la base local `correas` de Docker.
- **E2E del taller:** defecto de accesibilidad real en `templates/ventas/despachos.html`: desde la venta desde stock de producto terminado, todos los campos de cantidad tenían la misma etiqueta («Cantidad a despachar») y un lector de pantalla no distinguía las filas. Ahora es «Cantidad del lote N» o «Cantidad de <variante>».
- **Verificación:** PostgreSQL 17, suite completa: **2.260 aprobadas, 0 fallidas, 5 omitidas** (PDF con Pango), cobertura 92 %. E2E en Edge: **35 de 35**.

## 2026-11-23 — Publicación de la refactorización en la demo HTTPS

Por autorización del usuario se publicó en talabarteriachillan.cl con `despliegue_2026-11-23_refactor/publicar.py`, que toma los archivos del diff del respaldo externo (línea base `588aa31`), solo código de la app y el build de Vite, sin pruebas ni evidencia.

- **Antes de publicar:** el servidor difería de la línea base en 27 archivos, pero solo en finales de línea (CRLF/LF), así que no había cambios hechos allá que se pisaran. Desde el 23-11 a las 00:24 los servicios usan `defensa-servidor.env` (ajustes `defensa_servidor`, PostgreSQL); `demo-servidor.env` y su SQLite quedaron sin uso, y la verificación se hizo con el entorno vigente.
- **Publicación:** 93 archivos de código y plantillas, 13 estáticos (verificados idénticos en nginx antes de cambiar código) y 2 borrados (`apps/cuentas/paneles.py`, reemplazado por el paquete, y `frontend/src/evaluador/formato.ts`). `manage.py check` y `migrate --check` sin problemas antes de reiniciar; no hubo migraciones. Web, worker y beat activos.
- **Manifest de Vite:** no viajó en el primer paso porque `backend/static/dist/` está fuera del respaldo git; el sitio siguió funcionando con el build anterior. Se activó con `manifest.py` después de comprobar en nginx los 28 recursos que referencia.
- **Verificación:** portada, catálogo, tienda y salud con 200 por HTTPS; los 6 recursos estáticos de las páginas públicas con 200 a través de Cloudflare; con sesión de dueño, 12 pantallas con 200 (tablero de flujo, trabajos, bandeja, indicadores, notificaciones, planificación, precios, BI, detalle, despachos, trazabilidad y su PDF); sin errores en los registros de web, worker y beat.
- **Respaldo y reversión:** `/var/backups/correas-itata/refactor-20261123` (81 copias, lista de 64 archivos creados y el manifest anterior). Revertir con `python publicar.py revertir` y `python manifest.py revertir`.

## 2026-11-23 — Pruebas continuas en el servidor (TERMINADA)

Por pedido del usuario se instaló en talabarteriachillan.cl un servicio de pruebas de varios días que corre sin interrupción (código y uso en `../monitoreo_2026-11-23/`, ver `LEEME.md`).

- **Servicio:** `/opt/correas-monitoreo/monitor.py` (solo biblioteca estándar) con `correas-monitor@.service` y cuatro timers habilitados: disponibilidad cada 5 min (por Cloudflare y por nginx local, `/salud/` y los 7 servicios), recursos cada 15 min (memoria, CPU, reinicios, disco, base, Valkey, registros), prueba diaria a las 04:30 y reporte cada hora. Datos en `/var/lib/correas-monitoreo/` (CSV, `alertas.log`, `reporte.html`, `resumen.md`).
- **Prueba diaria:** tareas de Celery beat a tiempo, errores del worker, HTTP de 24 h (5xx, 429, 403, 404, p95), excepciones en los registros, integridad (sesiones vencidas, encargos sin conciliar, reservas vencidas), certificado TLS, respaldo de `correas_defensa` y la media en `/mnt/datos/correas-itata-respaldos` (se conservan 14) y restauración de prueba en una base temporal comparada tabla por tabla.
- **Hallazgos:** el respaldo general del servidor (`server-backup`) no incluía la base ni la media de la app; ahora las respalda la prueba diaria. La tarea `alertas-abastecimiento-diarias` (07:00) no tiene ejecuciones registradas: se confirma después de las 07:00. La primera ventana de 24 h trae los errores de los despliegues del 22-11 (ModuleNotFoundError en worker y beat, AttributeError en `/tienda/checkout/` y `/sitio/configurar/`); desde las 00:25 del 23-11 no hay errores 500.
- **Verificación:** ejecuciones automáticas por systemd a las 04:25 (disponibilidad, 7/7 objetivos y 7/7 servicios), 04:30 (diaria: respaldo de 13 MB, restauración 129/129 tablas y 27.627/27.627 filas) y 04:32 (recursos).
- **Piloto con el dueño:** `Piloto_Correas_del_Itata.xlsx` con una guía de 5 días, el registro de observaciones y un resumen.

## 2026-11-23 — Registro de clientes bloqueado por falta de política vigente (TERMINADA)

- **Síntoma:** el registro con Google mostraba «Revisa la política vigente y vuelve a confirmar» y «Campo oculto politica_token: Este campo es requerido». También fallaban `/crear-cuenta/por-menor/` y `/crear-cuenta/mayorista/`.
- **Causa:** la base `correas_defensa` (en uso desde las 00:24 del 23-11) no tenía ninguna fila en `privacidad_politica`. La base demo anterior solo tenía la política de ejemplo `demo-hu80-v1`, que en el entorno de defensa no se admite. Sin política vigente el token sale vacío. No era un defecto del código.
- **Corrección:** por autorización del usuario se publicó la versión `2026-11-23-v1` (texto en `../monitoreo_2026-11-23/politica_privacidad_2026-11-23.txt`) con `apps.privacidad.services.publicar`, actor el dueño (id 1), así que queda en la bitácora de auditoría. `/privacidad/` responde 200 y los tres formularios traen el token.
- **Prevención:** el monitor revisa cada 5 min que `/crear-cuenta/por-menor/` traiga un token de política. Detectó la falla (3 rondas) y marcó RECUPERADO a las 04:40.

## 2026-11-25 — Reactivación de los sandbox de pago en la demo HTTPS (TERMINADA, falta el pago de aceptación)

Por pedido del usuario se reactivaron Webpay (integración) y Flow (sandbox) en talabarteriachillan.cl.

- **Causa:** el paso a PostgreSQL del 23-11 (`despliegue_defensa_remoto.py`) dejó `WEBPAY_MODO` y `FLOW_MODO` en `falso`, y `defensa_servidor.py` los fijaba en el código. Las credenciales seguían en `defensa-servidor.env`.
- **Cambio:** `defensa_servidor.py` respeta el modo del entorno si hay credenciales y fija los ambientes `integracion` y `sandbox`, así que nunca cobra en producción. Con `falso` o sin credenciales usa el simulador. Dos pruebas nuevas en `tests/sitio/test_entorno_produccion.py`.
- **Publicación:** `../despliegue_2026-11-25_pagos/publicar.py`, 15:35, después de que venciera el único encargo simulado pendiente (1.235, quedó rechazado y cancelado). Respaldo en `/var/backups/correas-itata/pagos-sandbox-20261125`.
- **Verificación:** 242 pruebas de tienda y sitio aprobadas (2 omitidas, exigen PostgreSQL); `check` y `migrate --check` sin problemas; servicios activos, portada, catálogo, tienda y retornos con 200. Webpay: `iniciar_pago` obtuvo token y Transbank informó `INITIALIZED` (transacción de base revertida).
- **Aceptación en navegador (15:40):** el usuario informó que ambas pasarelas funcionan. En el servidor consta el encargo 1.236 pagado con Flow sandbox ($20.000, autorizado y pedido confirmado) y el 1.237 ($7.500), autorizado a las 15:43. La consulta a Flow informa ambos como pagados (estado 2), y en nginx constan la confirmación servidor a servidor y el retorno. Sin errores en los registros.
- **Pendiente:** al 25-11 15:45 no consta ningún encargo con Webpay directo en `integracion` (los dos checkout fueron por Flow): falta una aprobación y un rechazo por "Ir a Webpay", y un rechazo en Flow. Flow rechaza (código 1620) correos de dominios sin buzón, como `.test`: las cuentas `@defensa.correas-itata.test` no pueden pagar con Flow ni Khipu.

## 2026-11-25 — Archivos de despliegue en AWS Lightsail (PREPARADO, sin desplegar)

Por pedido del usuario se preparó `infra/aws/` (guía en `infra/aws/GUIA.md`). No se creó ningún recurso ni se tocó talabarteriachillan.cl; `infra/compose.prod.yml` no cambió.

- **Contenido:** creación de recursos, preparación de Ubuntu 24.04, publicación con versión y reversa, humo, copias cifradas, prueba de restauración y programación.
- **Hallazgo:** en un servidor nuevo los volúmenes nacen de root y la imagen corre como uid 1000, así que `collectstatic` y las fotos fallaban. Lo corrige el servicio `permisos` de `compose.aws.yml`.
- **Probado en Docker local:** imagen de producción, `check --deploy`, migraciones y humo; PostgreSQL 16 con TLS 1.3 y `verify-full` (rechaza otra autoridad); reinicio automático de `web`; cambio y vuelta de versión; copia horaria y diaria cifradas; restauración con 129 tablas y 1.269 filas idénticas en 3 s; con la clave de la base mala no queda una copia falsa. Memoria total cercana a 740 MB sin carga.
- **Sin probar (exige la cuenta de AWS):** `01`, `02`, `07`, certificado, DNS, bucket y copia externa.
- **Seguridad:** `.dockerignore` excluía `.env*` solo en la raíz, así que `backend/.env.defensa.local` entraba en la imagen. Ahora usa `**/.env` y `**/.env.*`. Verificado reconstruyendo la imagen desde el paquete de la guía: no contiene archivos `.env`.
- **Igualado al Informe 2:** copia diaria 02:15 (reemplaza la horaria de las 02), reinicio por parches los domingos 22:30, mantenimiento de la base en la ventana del domingo, presupuesto USD 65, alarmas de conexiones y espacio, y creación opcional del bucket. Solo se comprobó la sintaxis de estos cambios.

## 2026-11-26 — Backlog consolidado en 40 historias (TERMINADA, solo documentación)

Por pedido del usuario, las 114 historias construidas se consolidaron en 40 historias de usuario por objetivo y actor; HU-68, HU-78, HU-85, HU-86 y HU-103 pasan a RNF-14 y HU-79 y HU-111 a las tareas de prueba TP-01 y TP-02. Los 495 puntos se mantienen y los criterios conservan su código original (CA-81.1, etc.). Fuente y conversión: `docs/requisitos/historias_consolidadas.py`, que genera `historias_consolidadas.md` y `backlog-jira-consolidado.csv` para rehacer el tablero Jira. `historias.md` se conserva como registro de las historias originales. El código no cambió.

## 2026-11-26 — HU-87: corrección Ridge del motor predictivo y rediseño de sus gráficos (TERMINADA, Ridge en evaluación)

Se agrega al motor predictivo una alternativa por regresión (CA-87.13 a CA-87.17). El detalle está en `docs/requisitos/HU87_MOTOR_PREDICTIVO.md`.

- **Motor:** `motores/regresion_predictiva.py`, en Python puro y con `Decimal`, versión `ridge-residual-1`. Hace una corrección Ridge del primer mes del pronóstico con penalización fija. Entradas: pronóstico base, demanda de 1, 2 y 12 meses atrás, y el mes del año expresado como seno y coseno. Las variables se estandarizan en cada corte y el intercepto queda libre. El objetivo es la diferencia entre lo observado y lo pronosticado. Cada ejemplo usa la estimación hecha solo con los meses anteriores a su objetivo, así que no se cuela información futura. Con menos de 8 ejemplos no corrige e informa cuántos encontró.
- **Comparación:** se calcula el MAE exploratorio del motor, de Ridge directa y del motor con Ridge sobre los mismos cortes.
- **Integración:** `apps/indicadores/predictivo.py` guarda el resultado en la ejecución (`regresion`). Calcula la carga, la capacidad y los faltantes de materiales con la misma fotografía operativa, en el escenario base y con Ridge. El pronóstico operativo sigue siendo el base.
- **Gráficos** (`/analisis/motor/`, `frontend/src/analitica/main.ts` con Chart.js):
  - Demanda: líneas del base, del escenario comercial, de Ridge y del escenario con Ridge.
  - Carga: barras de pedidos firmes y demanda adicional, más una barra aparte con la carga con Ridge.
  - Faltantes: un selector de material que compara ambos escenarios.
  - Cada gráfico tiene debajo una tabla con las cifras exactas.
- **Pruebas:**
  - SQLite: 50 pruebas de motor, integración, permisos y menú, incluida la ausencia de fuga del mes siguiente y el historial insuficiente. `tsc` correcto.
  - PostgreSQL 17: 51 pruebas, incluida la concurrencia.
  - Chrome: 3 recorridos, a 390, 800 y 1280 px.
- **Publicación:** se publicó en talabarteriachillan.cl el 26-11, con respaldo en `/var/backups/correas-itata/hu87-20261126`. El rediseño del tablero se publicó después, con respaldo en `hu87-tablero-20261126`. Se comprobaron `check`, migraciones, servicios, salud 200, los JS y CSS en destino y la redirección sin sesión.
- **Comprobación del 27-11:** después del cambio de lectura desde BI, las 38 pruebas de `tests/indicadores/test_predictivo.py` y `tests/bi/test_lectura_modelo_bi.py` aprobaron.
- **Pendiente:** validar Ridge con ventas reales verificadas de meses que todavía no se observan, y decidir con el dueño si se activa. El MAE exploratorio no reemplaza esa validación.

## 2026-11-27 — Cierre de las tarjetas pendientes de Jira (TERMINADA, sin publicar en el servidor)

Revisión del código contra el tablero KAN: 21 tarjetas en «Por hacer» ya estaban construidas y se pasaron a «Finalizado». Para las restantes:

- **HU-15 (cambios y cancelaciones):** nuevo cambio de cantidad de una línea sin orden de trabajo (`apps/ventas/cambios.py`): exige motivo, libera reservas, invalida el visto bueno de Bodega, reevalúa la fecha, registra bitácora y genera un aviso con destinatario y fecha, sin duplicarlo. Respeta el mínimo de 50 correas por empresa y el cupo semanal. Pruebas nuevas en `tests/ventas/test_cambios.py` (14), que verifican también que cancelar libera solo lo no consumido y que cambiar la fecha la recalcula.
- **HU-21 (historia del lote):** la página agrega cliente, OT, materiales consumidos en el corte, tiempos por estación, cantidad de defectos y medio y seguimiento del despacho. Pruebas de contenido en `tests/produccion/test_historial_lote.py` (3).
- **HU-18 (taller):** se mantiene que cualquier operario registra en cualquier estación (D-69); se corrigió la prueba de `tests/cuentas/test_paneles.py` que esperaba lo contrario.
- **HU-29 (roles):** la matriz de pruebas (`tests/cuentas/matriz_roles.py`) se alineó con CA-87.16 para el motor predictivo; el ingreso sin segundo factor de las cuentas de evaluación queda registrado como excepción de demostración (D-70).
- **HU-31 (panel del dueño):** el menú del dueño queda en las cinco entradas de CA-91.1 (Panel, Decisiones, BI, Bitácora y Usuarios); «Abrir BI» va a `bi:panel` y el panel enlaza al pronóstico. Pruebas contradictorias reconciliadas.
- **HU-33 (BI):** tablero, análisis y motor leen del modelo BI las métricas que contiene, con respaldo explícito y fuente visible; las redirecciones se limitan a las rutas con pestaña equivalente (D-71). Pruebas en `tests/bi/test_lectura_modelo_bi.py` (13).

Respaldo previo: `respaldo_correas_antes_tarjetas_2026-11-27.zip` en la carpeta del proyecto. Publicado en talabarteriachillan.cl el 27-11-2026 (13 archivos, sin migraciones; `despliegue_2026-11-27_tarjetas/publicar.py`, respaldo en `/var/backups/correas-itata/tarjetas-20261127`): `check` limpio, servicios activos, 15 rutas del dueño con 200, menú con cinco entradas y sin errores en el journal. Después: suite en PostgreSQL 16.16 con 2.302 aprobadas, 5 omitidas y 0 fallidas, y E2E 36 de 36. HU-24 se aceptó por decisión del equipo con Webpay integración y Flow sandbox activos; aún no consta un pago Webpay de integración en el servidor.

## 2026-11-27 — Página de Decisiones del dueño y acceso a los gráficos (TERMINADA, publicada)

Por pedido del usuario (D-72):

- **Gráficos:** desde el cambio de la mañana, «Abrir BI» llevaba a `/bi/`, que solo tiene tablas, y el dueño no tenía ningún enlace a `/analisis/`, la vista con los gráficos. El panel agrega el botón «Gráficos y análisis» y `/bi/` enlaza a `/analisis/`. Este segundo enlace solo lo ve quien tiene `cuentas.ver_bitacora`.
- **Decisiones:** antes era un ancla del mismo panel. Ahora abre `/decisiones/` (`cuentas.decisiones`, solo el dueño, 403 para los demás roles). La página muestra primero «Esperan tu decisión» y después «Al día», con las tarjetas completas. El panel conserva «Por decidir» como resumen: una fila por decisión que enlaza a su tarjeta y el botón «Ver y resolver decisiones». El menú se mantiene en cinco entradas y marca «Decisiones» como página actual.
- **Pruebas:**
  - Nuevas en `tests/cuentas/test_paneles.py` (página, sin pendientes, resumen, solo el dueño y sesión obligatoria) y `tests/sitio/test_menu_trabajador.py` (enlaces a gráficos y el caso negativo para el jefe comercial).
  - Ajustadas las que esperaban `inicio#decisiones`.
  - E2E: `tests/e2e/test_paneles_i6.py` abre Decisiones desde el menú.
  - SQLite: 2.283 aprobadas y 34 omitidas por PostgreSQL. E2E de paneles, análisis, motor y BI en Edge: 12 de 12. Ruff sin errores. No se usaron clases CSS nuevas, así que no hubo que compilar el frontend.
  - Capturas en `backend/evidencia/i6/panel-dueno.png` y `decisiones-dueno.png`.
- **Publicación:** se hizo con `../despliegue_2026-11-27_decisiones/publicar.py`: 5 archivos modificados y 1 nuevo, sin migraciones. Antes se comparó con el servidor y solo diferían en estos cambios. Respaldo en `/var/backups/correas-itata/decisiones-20261127`.
- **Verificación en el servidor:** `check` limpio y servicios activos. Con la cuenta de dueño de la defensa:
  - El panel muestra 7 filas de resumen y el enlace a los gráficos.
  - `/decisiones/` muestra 7 tarjetas.
  - `/bi/` enlaza a los gráficos.
  - `/analisis/` y `/analisis/motor/` cargan `analitica-D7y2vmJO.js` y `analitica-gbYixYH7.css`, y nginx responde 200.
  - El journal no tiene errores.
- **Observación:** la verificación del script de la mañana usaba el primer dueño activo, que exige segundo factor. Por eso sus «200» correspondían a la pantalla «Confirmar acceso» y no a las páginas reales. El script nuevo usa la cuenta de dueño de la defensa y comprueba el contenido.

## 2026-11-27 — Pestaña «Gráficos» en el menú del dueño (TERMINADA, publicada)

Por pedido del usuario (D-73), el menú del dueño suma «Gráficos» entre Bitácora y Usuarios. Abre `/analisis/` y se marca como actual también en la calidad de históricos y en el motor predictivo. Solo la ve quien tiene `cuentas.ver_bitacora`. CA-91.1 se actualizó a seis entradas.

- **Archivos:** `apps/sitio/menu.py` y pruebas en `tests/sitio/test_menu_trabajador.py` (orden de las entradas, marca de página actual en tres vistas y caso negativo para administración, comercial y finanzas), `tests/cuentas/test_paneles.py` y `tests/e2e/test_paneles_i6.py`. Este último ahora prueba al dueño a 390, 800 y 1280 px.
- **Verificación:** SQLite con 2.287 aprobadas y 34 omitidas por PostgreSQL. E2E de paneles, análisis y motor en Edge: 7 y 11 aprobadas. Ruff sin errores. A 1280 px las seis entradas caben en una línea; a 800 px y en el teléfono quedan en el menú desplegable, sin desborde horizontal. No hay clases CSS nuevas ni migraciones. Capturas en `backend/evidencia/i6/encabezado-dueno-1280.png` y `encabezado-dueno-800.png`.
- **Publicación:** se publicó el 27-11 con `../despliegue_2026-11-27_graficos/publicar.py` (solo `apps/sitio/menu.py`, que antes se comparó con el servidor). Respaldo en `/var/backups/correas-itata/graficos-20261127`. `check` limpio, servicios activos y 12 rutas del dueño con contenido real, usando la cuenta de la defensa. El menú en el servidor queda Panel, Decisiones, BI, Bitácora, Gráficos y Usuarios, y el journal no tiene errores.
- **Pendiente:** no se probó un ancho intermedio de 1024 px.

## 2026-11-27 — Dashboard al inicio de «Gráficos» (TERMINADA, publicada)

Por pedido del usuario, con una imagen de referencia (D-74), `/analisis/` parte con un dashboard:
- **Cuatro cifras:** ventas netas del mes en la tarjeta destacada, correas entregadas, OTIF de los últimos 3 meses y estimado del mes según el motor.
- **Gráficos:** barras de correas por mes, año anterior y actual; dona de pedidos a tiempo; área de ventas reales y estimadas; y lista de los próximos meses estimados.

El análisis detallado sigue debajo con sus filtros.

- **Archivos nuevos:** `apps/indicadores/dashboard.py`, `templates/indicadores/_dashboard.html`, `frontend/src/analitica/tablero.ts` (con `tablero.test.ts`), `tests/indicadores/test_dashboard.py` y `tests/e2e/test_dashboard.py`.
- **Archivos modificados:** `views_analitica.py`, `analisis.html`, `analitica/main.ts`, `comun/analisis.css` y `tests/e2e/test_analitica.py`. Este último espera 9 gráficos y espera a que termine la animación antes de capturar.
- **Datos:** en cada mes mandan las entregas registradas; si un mes no tiene registros se usa la demanda histórica del caso, y la fuente se indica. El estimado sale de la última ejecución del motor de ese dueño. Las consultas son fijas y no se llama a `tablero()`.
- **Verificación:**
  - SQLite: 2.298 aprobadas y 34 omitidas por PostgreSQL.
  - E2E en Edge: 16 de 16 (dashboard, análisis, motor, paneles y BI).
  - Vitest: 71 de 71; `tsc` y ESLint sin errores; Ruff sin errores.
  - mypy sin errores en `apps/indicadores`. Hay 9 errores previos en `produccion/avances.py`, `produccion/views_corte.py` y `motores/regresion_predictiva.py`, que no se tocaron.
  - Capturas en `backend/evidencia/d74/` y `backend/evidencia/hu84/dashboard-*.png`.
  - Un primer recorte mostraba las barras a la mitad: era la animación de Chart.js en curso. Ahora la animación dura 0,6 s y se desactiva con «reducir movimiento».
- **Publicación (27-11):** con `../despliegue_2026-11-27_dashboard/publicar.py`, en dos pasos. Antes se comparó con el servidor y solo diferían los cambios del dashboard.
  1. `estaticos`: los 3 compilados nuevos (`analitica-C3XHJ2nR.js`, `comun-C48w1neM.css` y `comun-Cf2ea_59.js`) se copiaron a `static`, `staticfiles` y `/var/www/correas-itata-static`. nginx los entregó con 200 e idénticos.
  2. `publicar`: 7 archivos de código y plantillas, y el manifest al final. Respaldo en `/var/backups/correas-itata/dashboard-20261127`.
- **Verificación en el servidor:** `check` limpio y servicios activos. Con la cuenta de dueño de la defensa:
  - Las 7 páginas del dueño cargan su contenido real.
  - El dashboard tiene 3 gráficos y queda antes de los filtros.
  - Cifras: ventas netas $500.000, 165 correas entregadas, OTIF 100 % y estimado de 1.240 correas (ejecución N° 2).
  - Los 7 compilados de la página responden 200 en nginx y por HTTPS público.
  - El journal no tiene errores.

## 2026-11-27 — Análisis detallado como índice desplegable (TERMINADA, publicada)

Por pedido del usuario (D-75), el análisis detallado de «Gráficos» queda bajo el dashboard como un índice de nueve secciones cerradas. Cada una tiene su título y una línea de descripción, y se abre con un clic. «Abrir todo» y «Cerrar todo» actúan sobre todas, y los filtros se muestran abiertos solo cuando se aplicaron.

- **Archivos:** `templates/indicadores/analisis.html` (secciones `<details>`, mismo contenido), `_dashboard.html` (el título pasa al índice), `frontend/src/analitica/secciones.ts` (nuevo, con su prueba), `main.ts` (el mapa abre también la sección de ventas) y `comun/analisis.css`. Pruebas en `tests/indicadores/test_dashboard.py`, `tests/e2e/test_analitica.py` y `tests/e2e/test_dashboard.py`.
- **Verificación:**
  - SQLite: 2.299 aprobadas y 34 omitidas por PostgreSQL.
  - Vitest: 73 de 73.
  - E2E en Edge: 16 de 16. Incluye el gráfico de ventas dibujado con más de 100 px al abrir su sección, y abrir y cerrar todo.
  - Ruff, `tsc` y ESLint sin errores.
  - Capturas en `backend/evidencia/d74/indice-*.png`.
  - Una prueba falló al principio por un carácter de control que se coló en una expresión regular al escribirla; se corrigió.
- **Publicación (27-11):** con `../despliegue_2026-11-27_indice/publicar.py`.
  1. Los 3 compilados nuevos respondieron 200 e idénticos en nginx, y 200 por HTTPS público.
  2. Después se subieron las plantillas, el código y el manifest. Respaldo en `/var/backups/correas-itata/indice-20261127`.
- **Verificación en el servidor:** `check` limpio y servicios activos. Las 7 páginas del dueño cargan su contenido real. El análisis muestra el dashboard con 3 gráficos y debajo el índice de 9 secciones, todas cerradas. Los 7 compilados responden 200 y el journal no tiene errores.

## 03-12-2026 · Código de verificación en el sitio de evaluación y ahorro de cuero en el plan de corte (TERMINADA)

- **Causa del fallo del 27-11 al crear cuenta:** `defensa_servidor.py` deja el correo en `locmem`, así que el código de verificación del registro por correo nunca salía. Con Google sí funcionaba.
- **Corrección:** `AdaptadorCuentas.send_mail` envía los correos de cuenta (`account/email/*`) por `EMAIL_BACKEND_PROPUESTAS` (SMTP) cuando existe. Las direcciones `.test` van a `DEFENSA_DESTINATARIOS_CORREO`. Si el SMTP falla, avisa y sugiere Google. El resto del correo sigue en memoria.
- **Plan de corte:** `ahorro_cuero` compara las pieles del plan con la línea base declarada por el dueño (28,6 correas de 4 cm por piel, Anexo A del Informe 2), usando el precio del proveedor principal. No hay ahorro para 3 cm porque no hay línea base. `dibujo_piel` dibuja en SVG la primera piel de cada grupo.
- **Pruebas:** `tests/cuentas/test_correo_cuenta_defensa.py` (4), `tests/produccion/test_ahorro_cuero.py` (4) y una aserción en `test_ordenes`. Cuentas, producción, sitio y taller: 1.379 aprobadas en SQLite. La suite completa y PostgreSQL no se ejecutaron.
- **Publicación:** `../despliegue_2026-12-03_demo/publicar.py` (4 archivos; respaldo en `/var/backups/correas-itata/demo-20261203`; revertir con `python publicar.py revertir`). `check` limpio y servicios activos.
- **Verificación en el servidor (con reversión):** el registro por correo llega a «Introduce el código» y el correo sale al destinatario real; el login SMTP funciona. Flujo del dueño con el pedido 7: evaluar, visto bueno de Bodega en /compras/disponibilidad/, aprobar, aceptación, OT y plan de corte (28,6 → 30,0; 4,7 %; $20.396).
- **Pendiente:** `operacion.py` aún usa 27,2/28,6 como línea base y meta del KPI de cuero; el Informe 2 dice 28,6/29,1.
- **03-12-2026 (noche), agregado:** se ensayó en el servidor (con reversión) la compra mayorista completa hasta la factura: portal, evaluación, visto bueno de Bodega, aprobación, aceptación, OT, 8 estaciones, recepción en Bodega, despacho, entrega y factura simulada (tipo 33, $1.190.000). Se corrigió `facturacion/views.py`: la hora de recepción de Bodega se mostraba en UTC (`timezone.localtime`), con aserción en `test_facturable.py`. Publicado con `../despliegue_2026-12-03_factura/publicar.py` (respaldo `/var/backups/correas-itata/factura-20261203`). Facturación: 27 aprobadas.

## 03-12-2026 · Barra lateral del dueño con las vistas por rol (D-76)

- **Qué se hizo:** barra «Vistas» a la izquierda para el dueño, con los 7 roles del equipo. Un clic cambia el rol activo y la barra queda visible en todas las vistas. El menú de arriba no cambia. Ver D-76.
- **Archivos:** `apps/cuentas/roles.py` (`ORDEN_VISTAS_DUENO`, `es_dueno_vigente`, `cambiar_vista_dueno`), `apps/cuentas/views_roles.py` (`cambiar_vista`), `config/urls.py` (`equipo/vista/`), `apps/cuentas/signals.py` (el dueño no pasa por «Elige tu rol»), `apps/sitio/templatetags/sitio.py` (`vistas_dueno`), `templates/base.html`, `templates/sitio/parciales/_barra_dueno.html` (nuevo), `_encabezado_trabajador.html` y `frontend/src/publico/publico.css`.
- **Pruebas:** `tests/cuentas/test_barra_dueno.py` (15 nuevas: orden, vista marcada, cambio y regreso, bitácora, 403 para otros roles, roles de cliente rechazados, dueño revocado sin barra, ingreso sin «Elige tu rol»). Se adaptó `tests/e2e/test_roles.py` a la barra (3 de 3 en Edge) y la revisión visual por perfil pasa. Suite completa en SQLite: 2.323 aprobadas y 34 omitidas. Al principio fallaron dos pruebas de cantidad de consultas, porque la barra volvía a leer los roles; ahora se leen una sola vez por página. Vitest 73 de 73, ESLint y build sin errores. PostgreSQL no se ejecutó.
- **Verificado en el navegador** con una copia de la base de demo: Dueño → Jefe de bodega → Operario → Dueño, y vista de celular (375 px).
- **Publicación (03-12, noche):** con `../despliegue_2026-12-03_barra_dueno/publicar.py`. Antes se comprobó que los 9 archivos del servidor eran iguales a la versión local previa al cambio (`comparar_base.py`). Los 5 compilados nuevos respondieron 200 e idénticos en nginx y por HTTPS público. Después se subieron el código, las plantillas y el manifest. Respaldo en `/var/backups/correas-itata/barra-dueno-20261203`; revertir con `python publicar.py revertir`.
- **Verificación en el servidor:** `check` limpio, servicios activos y journal sin errores. Las 5 páginas del dueño muestran la barra con los 7 roles en orden. El cambio a Jefe de bodega responde 302 y la barra sigue visible; se probó dentro de una transacción deshecha, así que el dueño quedó como `dueno`. Un jefe comercial recibe 403 y no ve la barra.

## 03-12-2026 (noche) · Factura imprimible (D-77)

- **Qué se hizo:** página para ver e imprimir cada factura, boleta, guía o nota emitida, con aspecto de factura chilena y botón «Imprimir o guardar en PDF». No dice «simulado». En el pie va una línea pequeña: «Sin validez tributaria: documento no enviado al SII». Ver D-77.
- **Archivos:** `apps/facturacion/impresion.py` y `views_impresion.py` (nuevos), `config/urls.py`, `templates/facturacion/imprimir.html` (nueva), enlaces en `documentos.html` y `periodo.html`, estilos y reglas de impresión en `frontend/src/publico/publico.css`, y `iniciarImprimir` en `sitio.ts` y `main.ts`.
- **Pruebas:** `tests/facturacion/test_impresion.py` (11) y una prueba Vitest. Suite completa en SQLite: 2.334 aprobadas y 34 omitidas. Vitest 74 de 74. ESLint, `tsc`, ruff y mypy sin errores en los archivos tocados.
- **Verificado en el navegador** con la copia de la base de demo: la factura 8001163 y la boleta 8001216 se ven bien y sin errores de consola. Con Edge, el PDF en tamaño carta (`evidencia/d77/factura_muestra.pdf`) sale sin el menú ni la barra.
- **Publicación (03-12, noche):** con `../despliegue_2026-12-03_factura_imprimible/publicar.py`. Antes se comprobó que los 9 archivos del servidor eran iguales a la versión local previa al cambio. Los 5 compilados nuevos respondieron 200 e idénticos en nginx y por HTTPS. Después se subieron el código, las plantillas y el manifest. Respaldo en `/var/backups/correas-itata/factura-imprimible-20261203`; revertir con `python publicar.py revertir`.
- **Verificación en el servidor:** `check` limpio, servicios activos y journal sin errores. La factura 1193 y la boleta 1188 responden 200 con su título y folio, sin la palabra «simul» y con el botón imprimir. El enlace aparece en los documentos del pedido. Un jefe comercial recibe 403 y sin sesión se redirige al ingreso. No hay notas de crédito emitidas en el servidor para probar. Primero falló el script de verificación (no la publicación), porque buscaba al dueño por su rol activo y la cuenta estaba en la vista Finanzas; se corrigió para buscarlo por su asignación.
- **Pendiente:** el R.U.T. del emisor no aparece porque no está configurado en `OPENFACTURA_EMISOR`.

## 04-12-2026 · Aplicar la urgencia simulada (D-78, HU-26) (TERMINADA)

- **Qué se hizo:** en la página de simulación (`/pedidos/<n>/simular/`) el dueño ve «Aplicar esta urgencia», con motivo obligatorio. Aplica la prioridad más alta al pedido, deja su fecha simulada (comprometida o sugerida), reprograma la fecha comprometida de los pedidos que quedan «Fuera de fecha», registra todo en la bitácora y prepara el aviso a sus clientes. En el detalle del pedido hay un enlace para abrir la simulación y aplicarla. Ver D-78.
- **Archivos:** `apps/planificacion/urgencias.py` (nuevo), `evaluacion.py` (`comparar_urgencia`, compartido por la simulación y la aplicación), `rules.py`, `apps/ventas/views.py` (`aplicar_simulacion`), `urls.py`, `templates/ventas/simulacion.html` y `detalle.html`.
- **Pruebas:** `tests/planificacion/test_aplicar_urgencia.py` (7, con los datos del caso: reprograma solo los fuera de fecha, pedido programado, cola cambiada, idempotencia, motivo, 403 al jefe de producción y flujo por la página). Pasan también en PostgreSQL junto a `test_ca04_simulacion.py`. Suite completa en SQLite: 2.343 aprobadas y 34 omitidas. Ruff sin errores en los archivos tocados; mypy solo marca errores previos en `produccion/avances.py`.
- **Verificado en el navegador** con la base de demo local (8021): urgencia del pedido 4 aplicada, 5 pedidos reprogramados, bitácora con el motivo y un aviso a una dirección `.test`.
- **Publicación (04-12):** con `../despliegue_2026-12-04_urgencia/publicar.py` (8 archivos, sin compilados). Antes se bajaron los archivos del servidor (`base_servidor/`) y el diff contra el local mostró solo este cambio. Respaldo en `/var/backups/correas-itata/urgencia-20261204`; revertir con `python publicar.py revertir`.
- **Verificación en el servidor (solo lecturas, rol del dueño cambiado en una transacción deshecha):** `check` limpio, servicios activos, journal sin errores. La simulación del pedido 1245 muestra el formulario y el botón; el detalle muestra el enlace; el jefe de producción recibe 403 al aplicar. No se aplicó ninguna urgencia en el servidor y el pedido 7 no se tocó.
- **Pendiente:** no hay forma de quitar una urgencia aplicada.

## 04-12-2026 · Enlace a la comparación anual (D-79) (TERMINADA)

- **Qué se hizo:** enlace «Comparación anual sin y con sistema» en Gráficos, visible solo para el dueño, y la entrada «Gráficos» marcada en la comparación. Ver D-79.
- **Archivos:** `templates/indicadores/analisis.html`, `apps/sitio/menu.py`.
- **Pruebas:** nueva `test_graficos_enlaza_la_comparacion_anual` en `tests/indicadores/test_comparacion.py`; pasan esa prueba, el menú, los paneles, la matriz de roles y BI (832). Ruff sin errores.
- **Verificado en el navegador** con la base de demo local (8021): desde Gráficos el enlace abre la comparación y la entrada «Gráficos» queda marcada.
- **Pendiente:** publicarlo en el servidor.

## 2026-12-04 · Documentos en pestaña nueva

- Pedido del usuario: la factura, la etiqueta QR y los documentos se abrían en la misma ventana. Ahora «Ver e imprimir» (documentos del pedido y facturación por período) y «Vista previa / Imprimir» (ficha de trabajo, boleta operativa, datos de envío) abren otra pestaña (`target="_blank" rel="noopener"` y aviso `sr-only`). La etiqueta QR ya lo hacía.
- En esa pestaña el enlace «Volver…» (`data-cerrar-pestana`) pasa a «Cerrar y volver» y cierra la pestaña; si el navegador no lo permite, navega como antes. Si se llega navegando (historial > 1) queda igual. Lógica en `frontend/src/publico/sitio.ts` y `backend/static/flujo/imprimir.js` (servido con `?v=20261204` por la caché de Cloudflare).
- Pruebas: Vitest 76/76 (dos nuevas), pytest facturación y flujo 80 ok (1 omitida, PostgreSQL). Publicado el 04-12 con `despliegue_2026-12-04_pestana_nueva/publicar.py` (respaldo `pestana-nueva-20261204`). No probado a mano en un navegador.

## 2026-12-04 · Factura por correo y facturas imprimibles en el portal

- Pedido del usuario: botón para enviar la factura por correo y que el cliente mayorista la vea e imprima desde su cuenta.
- «Enviar por correo» en la factura y en la lista de documentos del pedido (`enviar_documento_correo`, POST). `apps/facturacion/envio.py`: destino = comprador del portal, luego correo de contacto, luego la única cuenta del cliente; PDF con WeasyPrint (`templates/facturacion/imprimir_pdf.html` y `static/facturacion/factura_pdf.css`, copia de los estilos `.factura`); mismo transporte y redirección `.test` que las propuestas (`EMAIL_BACKEND_PROPUESTAS`, `DEFENSA_DESTINATARIOS_CORREO`); bitácora `enviar_documento_correo` sin el correo del cliente; la clave del formulario evita el doble envío.
- Portal: `/portal/facturas/` lista facturas, boletas y notas emitidas (por despacho y por período, sin guías) con «Ver e imprimir» en pestaña nueva (`portal:factura`, `no-store`, 404 para otra empresa). El cuerpo de la factura pasó a `templates/facturacion/_factura.html`.
- Pruebas: `tests/facturacion/test_envio_correo.py` (10); suite completa 2353 ok. Publicado el 04-12 (`despliegue_2026-12-04_factura_correo/publicar.py` y `publicar_texto.py`); en el servidor se generó un PDF real y un envío simulado en memoria. `config/urls.py` se publicó desde la versión del servidor más esta ruta: la copia local trae `buscar_facturas`, de otro chat, sin publicar.
- No visto en el navegador (puertos locales ocupados por otros chats); no se envió un correo real.

## 2026-12-04 · Escenarios del dueño visibles al cambiar de vista (HU-101)

- Falla: «Pronóstico y planificación» filtraba los escenarios por `usuario__rol=DUENO` (rol activo). Cuando el dueño pasaba a otra vista desde la barra lateral (D-76), sus escenarios desaparecían para él y para todo el equipo («Todavía no hay escenarios guardados»).
- Cambio: `apps/indicadores/views_predictivo.py` filtra por asignación vigente del rol Dueño (`asignaciones_rol`, sin revocar). Crear escenarios sigue reservado al rol activo Dueño.
- Prueba: `test_escenario_del_dueno_sigue_visible_al_cambiar_de_vista`; `tests/indicadores/test_predictivo.py` y `tests/cuentas/test_paneles.py` 63 ok, ruff ok.
- Publicado el 04-12 (`escenario_2026-12-04/publicar.py`, respaldo `antes_escenario_defensa_20261204.sql.gz`). En `correas_defensa` se creó el escenario 3 de «Dueño de evaluación» (caso 2024-01 a 2026-10, 6 meses, alfa 0,3, negro, sin ajuste) y se comprobó con `django.test.Client` en las vistas de dueño, bodega, producción y comercial.

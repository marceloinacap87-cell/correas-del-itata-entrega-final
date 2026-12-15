# Talabartería Chillán (Correas del Itata SpA): instrucciones de desarrollo

Este repositorio contiene el sistema de gestión de pedidos, producción y abastecimiento de **Correas del Itata SpA**, una empresa de correas de cuero de Chillán. El sitio se llama **Talabartería Chillán** y se publica en `talabarteriachillan.cl`; la razón social de boletas y facturas sigue siendo Correas del Itata SpA. El nombre visible, la razón social y el dominio se leen de `NOMBRE_SITIO`, `RAZON_SOCIAL` y `DOMINIO_SITIO` (D-46): no los escribas a mano en plantillas ni código. Es el proyecto de título de Marcelo Moyano y José Ravanal (INACAP). El diseño ya está aprobado en dos informes; tu trabajo es **construirlo** siguiendo la hoja de ruta.

## Lee primero (en este orden)

1. `docs/01_DISENO.md`: arquitectura, apps, roles, pantallas, API, sincronización, integraciones y seguridad.
2. `docs/02_ALGORITMOS.md`: especificación de los motores y sus pruebas de referencia.
3. `docs/04_HOJA_DE_RUTA.md`: incrementos I1 a I5, historias de cada uno y criterios de aceptación.
4. `docs/03_LIBRERIAS.md`: versiones verificadas. No agregues dependencias fuera de esta lista sin registrar una decisión.
5. `docs/05_DATOS_SEMILLA.md`: datos del caso para `cargar_caso`.
6. `docs/06_DECISIONES.md`: decisiones tomadas y abiertas.
7. Para consultar el detalle: `docs/requisitos/` (historias, casos de uso, modelo de datos, requisitos, reglas y escenarios) y `docs/fuentes/` (los informes completos en Markdown).

Si encuentras una contradicción, mandan los informes en `docs/fuentes/`. No la resuelvas en silencio: regístrala en `06_DECISIONES.md` y avisa al usuario.

## Reglas no negociables

- **El sistema es solo para esta empresa.** No construir multiempresa.
- **Las reglas viven en el servidor.** React y la PWA no deciden stock, fechas ni estados.
- **Los motores van en `backend/motores/`, en Python puro**, sin importar Django. Se prueban con Hypothesis.
- **Toda operación que cambia stock, estado o dinero** ocurre en un servicio con `transaction.atomic()`, `select_for_update()` donde corresponda, y una clave de idempotencia única (RN-06).
- **Nada se borra físicamente** en pedidos, movimientos, avances, documentos ni pagos: se usan estados y anulaciones.
- **Toda acción crítica se registra en `Bitacora`**, con usuario, fecha, motivo y referencia.
- **Permisos por objeto en cada vista y endpoint** (`rules` y querysets `for_user()`), con una prueba negativa por recurso.
- **Las pruebas nunca llaman servicios reales.** OpenFactura, Webpay y el correo usan adaptadores falsos o mocks (respx).
- **Sin secretos en el repositorio**: todo va por variables de entorno, con `.env.example` sin valores reales.
- **La tablet no guarda precios, costos ni datos de clientes.**
- Django se mantiene en **5.2 LTS** (no actualizar a 6.x) y TypeScript en **6.0.x** (ver D-03).
- Interfaz en **español de Chile**; código e identificadores en español, sin tildes en los nombres (`pedido`, `orden_trabajo`, `fecha_comprometida`), igual que el modelo de datos.
- Dinero en CLP como `Decimal` o entero: nunca `float`. Fechas con zona `America/Santiago` y `USE_TZ=True`.

## Comandos (a crear en la fase 0 y mantener aquí)

```bash
docker compose -f infra/docker-compose.yml up -d        # postgres, redis, web, worker, beat, vite
cd backend && uv sync                                    # dependencias
uv run python manage.py migrate && uv run python manage.py cargar_caso
uv run python manage.py cargar_historico_demo --simular --settings=config.settings.demo
uv run python manage.py configurar_accesos_demo --settings=config.settings.demo
uv run pytest --cov                                      # pruebas y cobertura
uv run ruff check . && uv run ruff format --check .
uv run mypy motores apps
cd frontend && npm ci && npm run lint && npm run typecheck && npm test && npm run build
uv run pytest tests/e2e -m e2e --browser-channel msedge   # Playwright (Edge o chrome), al cerrar cada incremento
```

Con `DJANGO_VITE_DEV_MODE=false`, django-vite lee el manifest solo al arrancar: después de `npm run build`, reinicia el servicio con `docker compose -f infra/docker-compose.yml restart web`, o las páginas pedirán archivos que ya no existen.

Pruebas contra PostgreSQL desde el equipo (con `postgres` levantado en Docker): `DATABASE_URL=postgres://correas:correas@127.0.0.1:5432/correas uv run pytest --cov`. Sin esa variable, las pruebas usan SQLite. Usa `127.0.0.1` y no `localhost`: PostgreSQL y Redis se publican solo en la IPv4 local, y en Windows `localhost` se resuelve primero como IPv6 y la conexión queda colgada.

Sin Docker (D-09): copiar `.env.example` a `.env` en la raíz, dejar `DATABASE_URL` vacío (usa SQLite) y `DJANGO_VITE_DEV_MODE=false`, ejecutar `npm run build` en `frontend/` y luego `uv run python manage.py runserver` en `backend/`. Las pruebas de concurrencia exigen PostgreSQL.

Si cambias un comando, actualiza esta sección.

## Forma de trabajo

1. Trabaja **un incremento a la vez**, en el orden de la hoja de ruta. Dentro de él, una historia a la vez: modelo → servicio o motor → pruebas → vista o API → plantilla o isla → prueba funcional.
2. Para cada motor y servicio crítico, **escribe primero las pruebas de referencia y de propiedades** de `02_ALGORITMOS.md`, y luego la implementación.
3. Usa una rama por historia o grupo pequeño (`hu-23-fecha-sugerida`) con commits claros. Haz commit o push solo cuando el usuario lo pida.
4. Al terminar una historia, marca su avance en `docs/BITACORA_DESARROLLO.md` (créalo si no existe): fecha, HU, qué se hizo, pruebas y pendientes.
5. Si una historia no cabe o un requisito es ambiguo, pregunta. No inventes reglas de negocio: los valores marcados [S] en `05_DATOS_SEMILLA.md` son parámetros editables, no constantes en el código.
6. No digas que algo funciona sin haber ejecutado sus pruebas. Si algo no se pudo verificar, por ejemplo en una tablet real, dilo explícitamente.

## Definición de terminado (por historia)

- Cumple su criterio de aceptación (`docs/requisitos/historias.md`) y el escenario CA que le corresponde pasa en una prueba automática.
- Pruebas unitarias o de propiedades para la lógica, y una prueba integral si toca la base de datos.
- Cobertura ≥ 80 % general y ≥ 90 % en `motores/` y en los servicios de inventario, planificación y sincronización (RNF-13).
- Ruff, mypy (motores y servicios), ESLint y `tsc` sin errores. Bandit y pip-audit sin hallazgos altos.
- Permisos probados, incluido el acceso denegado. Acciones críticas en la bitácora.
- Migraciones creadas y reversibles. Sin cambios destructivos sobre datos existentes.
- La interfaz usa textos en español, funciona en una pantalla de tablet (como mínimo 800 × 1280) y tiene etiquetas accesibles.

## Calidad y rendimiento esperados

- RNF-02: el 95 % de las operaciones comunes en ≤ 2 s con 20 usuarios. RNF-03: evaluar en ≤ 3 s y simular en ≤ 5 s con 30 órdenes activas.
- RNF-04: registrar un avance en ≤ 3 toques y ≤ 10 s. RNF-05: 50 cortes de red sin pérdidas ni duplicados. RNF-06: 20 reservas simultáneas sin stock negativo.
- Evita consultas N+1 (`select_related` y `prefetch_related`) y revisa las consultas con django-debug-toolbar en las vistas de listados.

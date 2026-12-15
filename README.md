# Talabartería Chillán: sistema de gestión de Correas del Itata SpA

Sistema web progresivo de gestión de pedidos, planificación con capacidad finita, abastecimiento, producción con trazabilidad por lote y venta para Correas del Itata SpA. El sitio se publica como **Talabartería Chillán** en https://talabarteriachillan.cl (D-46). Es el proyecto de título de Marcelo Moyano y José Ravanal (INACAP).

## Estado

El incremento I1 tiene implementación local de acceso, pedidos internos, portal de clientes, catálogo, precios, listas de materiales, usuarios y carga desde Excel. Incluye el lote semanal y el abono por transferencia de pedidos de consumidores.

I2 incluye movimientos de inventario, reservas, proyección, alertas y recepción parcial. En I3 ya se puede evaluar la fecha de un pedido desde su detalle y simular su urgencia. El estado del proyecto y las verificaciones quedan en [la bitácora de desarrollo](docs/BITACORA_DESARROLLO.md). La [hoja de ruta](docs/04_HOJA_DE_RUTA.md) detalla los incrementos siguientes.

I6 está en curso: configuración del sitio, catálogo web, cuentas de clientes, páginas públicas y paneles por rol tienen implementación local. El operario llega al lector QR y sus lotes; administración y dueño ven sus tareas e indicadores. La integración y validación pendientes se detallan en la bitácora.

I7 incorpora en local el [centro de notificaciones por perfil](docs/CENTRO_NOTIFICACIONES_HU81.md): campana, bandeja, prioridades, historial y seguimiento de atención. Verificación y límites registrados en la bitácora; sin despliegue remoto.

## Documentación

I9 añade [análisis visual y calidad de históricos](docs/ANALISIS_HISTORICOS.md): gráficos por período, comparación entre años, materiales, producción y proveedores; revisiones mensuales con fuente y exportación controlada para preparar el nuevo motor (HU-83/HU-84).

I8 incorpora la [evaluación de materiales y propuestas de abastecimiento](docs/ABASTECIMIENTO_HU82.md), con saldos reales, reservas congeladas, compras pendientes y aprobación del dueño. La especificación HU-82 y la evidencia local se mantienen en la bitácora; la aceptación en terreno queda pendiente.

Por instrucción del usuario del 13-11-2026, las demos local y HTTPS ingresan solo
con correo y clave la clave compartida de demostración (entregada al docente; variable CLAVE_DEMO), sin validación de correo ni TOTP. Dueño, administración
y operarios usan `/equipo/ingresar/`; los clientes, `/ingresar/`. La excepción no se
activa en la configuración de producción habitual. Ver [acceso de presentación](docs/ACCESO_CORREO_DEMO.md).

| Archivo | Contenido |
|---|---|
| `CLAUDE.md` | Instrucciones y reglas para el agente de desarrollo |
| `docs/00_INICIO.md` | Cómo iniciar la conversación de desarrollo |
| `docs/01_DISENO.md` | Arquitectura, apps, roles, pantallas, API, sincronización, integraciones y seguridad |
| `docs/02_ALGORITMOS.md` | Motores: capacidad, promesa, simulador, reservas, proyección, reorden, corte y comparación |
| `docs/03_LIBRERIAS.md` | Librerías y versiones verificadas, con su justificación |
| `docs/04_HOJA_DE_RUTA.md` | Incrementos I1 a I6, historias, aceptación y validación |
| `docs/05_DATOS_SEMILLA.md` | Datos del caso y parámetros iniciales |
| `docs/06_DECISIONES.md` | Registro de decisiones |
| `docs/requisitos/` | Historias (80), casos de uso (28), modelo de datos base (34 entidades), requisitos, reglas y escenarios |
| `docs/PRIVACIDAD_HU80.md` | Controles locales de privacidad, operación, pruebas y pendientes de aprobación |
| `docs/fuentes/` | Informes 1 y 2 y sus anexos, en Markdown |
| `docs/plantillas/` | `pyproject.toml`, `package.json` y `env.example` de partida |

## Carga de defensa en PostgreSQL

En el equipo de defensa, la aplicación local está en `http://127.0.0.1:8000/`.
El contenedor `correas-defensa-web` usa `config.settings.defensa_local` y la
base persistente `correas_defensa`. Si se detiene Docker, vuelve a iniciar
PostgreSQL y Redis con `docker compose -f infra/docker-compose.yml up -d --wait postgres redis`
y luego ejecuta `docker start correas-defensa-web`.

Desde `backend`, con el entorno de la aplicación y las migraciones aplicadas, revisa
el plan con:

```powershell
python manage.py cargar_defensa_postgres --crear-perfiles --flujo --stock-evaluacion --asignar-estaciones
```

`python manage.py cargar_defensa_postgres --inspeccionar` comprueba la conexión
configurada, el nombre de la base, las cuentas de evaluación y el stock físico
de los materiales usados. Ejecuta la inspección contra el destino de la página
antes de aplicar.

En una base de evaluación nueva, `cargar_caso` prepara catálogo, listas de
materiales, proveedores, estaciones y tiempos. En una base con datos, comprueba
esos datos maestros antes de cargar. Usa una configuración de correo sin
entrega externa para preparar el flujo completo.

Define una contraseña distinta para cada alta nueva en las variables
`DEFENSA_CLAVE_DUENO`, `DEFENSA_CLAVE_ADMINISTRACION`, `DEFENSA_CLAVE_OPERARIO`,
`DEFENSA_CLAVE_OPERARIO2`, `DEFENSA_CLAVE_COMERCIAL`, `DEFENSA_CLAVE_BODEGA`,
`DEFENSA_CLAVE_PRODUCCION`, `DEFENSA_CLAVE_FINANZAS` y `DEFENSA_CLAVE_CLIENTE`.
En PowerShell 7 puedes ingresarlas con `Read-Host -MaskInput` en la misma sesión.
Para aplicar, agrega `--aplicar --base NOMBRE_EXACTO` al comando de vista previa.
Si las nueve cuentas de evaluación deben usar la contraseña compartida la clave compartida de demostración (entregada al docente; variable CLAVE_DEMO),
agrega `--clave-compartida`. Esta opción también actualiza las cuentas previamente
creadas por el cargador y conserva el segundo factor.
`--stock-evaluacion` registra entradas de prueba y `--asignar-estaciones`
reemplaza los responsables de estaciones activas por los operarios de evaluación.
Usa estas dos opciones en una base reservada para esa presentación.

Las cuentas usan el alias del perfil y el dominio `@defensa.correas-itata.test`.
Abre `/equipo/ingresar/` para el equipo y `/ingresar/` para el cliente. En la
aplicación local, `backend/.env.defensa.local` configura los destinatarios y la
credencial SMTP. Con esa configuración, cada cuenta confirma el ingreso con
un enlace de correo válido cinco minutos. Abre el enlace en el mismo navegador
y equipo en que escribiste la contraseña en `http://127.0.0.1:8000`.

El cargador guarda una ejecución base y una de Navidad (+20 %) en el historial
del motor, con **Referencia mensual del caso** de noviembre de 2024 a octubre
de 2026. Para demostrar el traspaso a Finanzas, confirma la
entrega de **DEF-09**. **DEF-10** deja un despacho listo para revisar en la bandeja.
Para preparar también **DEF-11**, agrega `--facturacion-simulada` en una base de
evaluación con OpenFactura en modo falso habilitado. Con `config.settings.carga`
se habilita con `CARGA_DTE_SIMULADOS=true`. El comando registra datos tributarios
ficticios en la ficha de evaluación y comprueba que el documento quede emitido
por el simulador. Muestra el número de cada pedido, compra y ejecución.

[Matriz de casos y requisitos](docs/POBLACION_DEFENSA_POSTGRES.json)

## Stack

Python 3.13 · Django 5.2 LTS · DRF · PostgreSQL 17 · Celery y Redis · React 19 · TypeScript 6.0 · Vite 8 · PWA (Workbox y Dexie) · Docker · DigitalOcean · OpenFactura · Webpay Plus.

# Preparación y despliegue de I6

Esta guía prepara la versión local de Talabartería Chillán para desplegarla. No se ha ejecutado sobre producción. El destino documentado usa systemd y un túnel Cloudflare; Compose es una alternativa. No mezclar las rutas de ambos entornos ni copiar configuraciones por encima de otros sitios del servidor compartido.

## Versión y respaldo

Antes del cambio, identificar la versión saliente y conservar código, manifest Vite, estáticos, configuración de servicios/Nginx, copia de la base y archivos subidos. Comprobar una restauración aislada. La reversión debe recuperar un conjunto compatible de código y esquema; una migración inversa puede eliminar los datos nuevos de I6. No ejecutar `cargar_caso` ni `cargar_catalogo_demo` sobre producción para preparar esta versión.

## Configuración preparada en el código

- SMTP lee EMAIL_HOST, EMAIL_PORT, EMAIL_HOST_USER, EMAIL_HOST_PASSWORD, EMAIL_USE_TLS, EMAIL_USE_SSL y EMAIL_TIMEOUT. No activar TLS y SSL a la vez. SMTP STARTTLS suele usar TLS/587; un relay local puede tener otra configuración. En producción se rechazan los backends de consola, memoria, archivos y descarte para evitar perder verificaciones o escribir códigos en logs.
- CORREO_BACKEND debe seleccionarse expresamente. La implementación incluida soporta SMTP; si se elige una API de correo se debe configurar y probar su backend específico antes de habilitarlo.
- Sin bucket, MEDIA_ROOT productivo usa `/var/www/correas-itata-media`, coincidente con Nginx. En systemd, crear esa carpeta y permitir escritura al usuario de la app y lectura al usuario de Nginx. La variable MEDIA_ROOT permite otro destino, pero el alias Nginx debe coincidir. No basta declarar una variable que la app no lee.
- Compose monta el volumen `archivos` en esa ruta: escritura en web y lectura en Nginx. No ejecutar `docker compose down -v`, que borraría volúmenes persistentes.
- Con AWS_STORAGE_BUCKET_NAME se usa Spaces/S3. Configurar AWS_S3_ENDPOINT_URL HTTPS, AWS_S3_REGION_NAME y credenciales con acceso al bucket. Las opciones se pasan al backend; las URL usan addressing_style path y la CSP admite exclusivamente ese origen para imágenes y video. No se habilitan comodines ni CDN externos por defecto.
- Nginx reserva 32 MiB a `/sitio/configurar/` para un video de 20 MiB, dos imágenes de 5 MiB y el cuerpo multipart. Las imágenes siguen sujetas a la validación de 5 MiB de la app; otras rutas mantienen 10 MiB. El proxy externo debe admitir el mismo cuerpo.
- Google OAuth es opcional para el arranque: si no se definen GOOGLE_CLIENT_ID y GOOGLE_CLIENT_SECRET, el botón permanece oculto. El retorno autorizado es `https://talabarteriachillan.cl/cuentas/google/login/callback/`.

El archivo `.env.example` documenta nombres de variables sin credenciales reales. Nunca copiar secretos a esta guía ni al repositorio.

## Verificación local reproducible

Desde backend, usar `config.settings.test`, DATABASE_URL=`sqlite://:memory:` y REDIS_URL vacío para las pruebas aisladas, con proveedores falsos. Ejecutar pytest con cobertura, Ruff y mypy desde backend (no desde la raíz, donde no se encuentra su configuración). Las pruebas de producción importan settings en procesos separados con datos sintéticos y bloquean la lectura del `.env`.

Desde frontend: `npm run build`, `npm run typecheck`, `npm run lint` y `npm test`. Probar además en Edge los recorridos E2E de paneles y sitio público con el manifest compilado. La tablet física y las pruebas PostgreSQL requieren el entorno correspondiente.

La estructura de Compose puede comprobarse sin resolver secretos con:

```text
docker compose --env-file .env.example -f infra/compose.prod.yml config --no-env-resolution --no-interpolate --quiet
```

## Secuencia en el servidor cuando se autorice desplegar

1. Confirmar respaldos, rutas y ventana de cambio. Preparar la nueva copia con lockfiles y una identificación verificable de la versión. Mantener disponible la copia saliente.
2. Instalar las dependencias bloqueadas; compilar frontend antes de collectstatic, porque Tailwind escanea las plantillas y Vite genera un manifest nuevo. No sustituir archivos hash sin coordinar el reinicio de web.
3. Cargar las variables de producción en el mecanismo protegido del servicio. Comprobar configuración sin imprimir secretos, incluyendo SMTP y medios. El backend consola ya no permite arrancar producción.
4. Con el rol de migración, revisar `python manage.py migrate --plan` y después aplicar las migraciones. I6 incluye catalogo.0007/0008, cuentas.0005, sitio.0001, tienda.0005, ventas.0010 y dependencias socialaccount; el plan real del servidor decide cuáles faltan. No aplicar contra una base sin respaldo.
5. Ejecutar `python manage.py collectstatic --noinput` con el destino real de estáticos; conservar el manifest correspondiente a esa copia del código.
6. Revisar la configuración Nginx adaptada al servidor y ejecutar `nginx -t` antes de recargarla. Reiniciar `correas-itata-web`, `correas-itata-worker` y `correas-itata-beat` con la versión nueva. En Compose, reconstruir y recrear los servicios equivalentes conservando volúmenes.
7. Verificar `/salud/`, páginas públicas, carga y lectura de imágenes/miniaturas/video, correo de registro y recuperación, aprobación mayorista, preservación del carro al ingresar, checkout autenticado y aislamiento por rol.
8. Revisar y guardar contacto, horario, catálogo y textos reales. No quitar la marca de prueba sin revisar el contenido. Verificar la actualización de la PWA y un avance sin conexión en la tablet.

## Pendientes de información externa

- Proveedor y credenciales de correo, remitente y entrega efectiva. Se pueden completar después del trabajo local; son necesarios para habilitar registros con verificación en producción.
- Credenciales Google si se desea habilitar ese canal.
- Confirmación del contacto real, textos legales y derechos de fotos/video.
- Resolver la redacción contradictoria de MFA: el Informe 2 indica dueño/administración en seguridad y habla genéricamente de trabajadores con segundo factor en §4.2.4. El código mantiene MFA para dueño/administración. No se cambia la política del operario sin esa decisión.
- Validación física de Android, PostgreSQL/PDF, respaldo/restauración y comprobación de rutas, permisos y variables reales del servidor.

Estas condiciones no impiden construir ni probar localmente. Impiden declarar verificada la operación real o habilitar los canales que dependen de ellas.

# Publicación de la demo ampliada — 13-11-2026

Destino: https://talabarteriachillan.cl. Perfil: `config.settings.demo_servidor`.

- Paquete: 754 archivos, SHA-256 `d24ee6c707f89e6472f46ad83ececdef5fcfc2c8701d2e1b917f51a843721f80`.
- Respaldo operativo: `/var/backups/correas-itata/version-completa-20261113-03` (restringido a root).
- Código de la versión: `/opt/correas-itata-version-20261113`; manifiesto y comprobantes: `/var/tmp/correas-itata-20261113`.
- Preservados: ocho cuentas, hashes de contraseñas, roles, configuración privada, correo, Google, MFA y medios. PostgreSQL no se modificó.
- SQLite demo: 1.218 pedidos totales, incluidos los siete anteriores y 1.211 sintéticos importados. Histórico: 1.187 ventas entregadas, 27.035 correas y 24 cancelados, noviembre de 2024 a octubre de 2026. No son resultados reales ni datos aptos para entrenar el motor.
- Migraciones: compras 0006, indicadores 0003 y notificaciones 0001–0003.
- Web, worker y beat activos. Django check --deploy, integridad SQLite, reimportación sin duplicados, comparación de los 754 archivos y conservación de cuentas/configuración verificadas.
- HTTPS público: salud, portada, catálogo, ingreso y JS nuevos 200; rutas privadas 302 sin sesión. Sobre copia temporal aislada: análisis, calidad, notificaciones y disponibilidad 200 para el dueño. Correo de prueba en memoria; no se envió correo ni se probó OAuth interactivo.
- Dependencias Python sin cambios. Se respeta D-35: marshmallow 3.26.2. No se instaló pip ni pytest en el servidor. Las pruebas completas se realizaron previamente en local.

## Reversión

Los intentos iniciales se revirtieron automáticamente por controles del verificador (funciones SQLite de Django y clasificación de .env.example). El despliegue final terminó correctamente. Los respaldos previos se conservaron; el indicado arriba corresponde al intento exitoso.

Para volver a la versión inmediatamente anterior, mantener la aplicación sin tráfico; detener exclusivamente `correas-itata-beat`, `correas-itata-worker` y `correas-itata-web`; restaurar los archivos de `codigo/` usando `previo.json` y retirar solo los archivos nuevos del manifiesto; restaurar `catalogo.sqlite3` y su propietario correas-itata, descartando únicamente sus auxiliares WAL/SHM con los servicios detenidos; restaurar estáticos de `static/` en `/var/www/correas-itata-static` y su contexto SELinux; reiniciar esos tres servicios y verificar salud/HTTPS. Una reversión posterior descarta los cambios registrados después del respaldo: hacer primero un respaldo nuevo del estado actual. No retirar drop-ins, no cambiar `demo-servidor.env` y no usar PostgreSQL.

La evidencia local está en `C:/proyectos/Nueva Empresa/despliegue_2026-11-13/`. Las actualizaciones documentales posteriores al paquete se sincronizan por separado; no alteran código ejecutable.

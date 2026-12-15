# Publicación HU-87 y HU-88 — 16-11-2026

Destino: https://talabarteriachillan.cl. Perfil: `config.settings.demo_servidor`. Autorizada por el usuario en la conversación del 16-11-2026.

- Contenido: motor predictivo y escenarios (HU-87, `/analisis/motor/`, migración `indicadores.0004_ejecucionpredictiva`) y enlace Intranet del pie público hacia el ingreso de trabajadores (HU-88).
- Verificación local previa: 1.289 pruebas backend aprobadas (31 omitidas por PostgreSQL/Pango), 51 Vitest, typecheck correcto; `npm run build` sin cambios en el compilado.
- Paquete: 769 archivos, SHA-256 `bc552fc6e54239f4c887450daf8cf5a3b2dd7b358d4e0858d65fb2a1cfa576f9`. Dependencias Python sin cambios (pyproject y uv.lock idénticos al servidor).
- Respaldo: `/var/backups/correas-itata/version-completa-20261116-01`. Código preparado en `/opt/correas-itata-version-20261116`; comprobantes en `/var/tmp/correas-itata-20261116`.
- Resultado: migración aplicada, Django check --deploy correcto, integridad SQLite, histórico idempotente (0 pedidos nuevos), ocho cuentas y configuración privada conservadas, 1.218 pedidos. Web, worker y beat activos.
- HTTPS público: portada, salud e ingreso 200; `/analisis/motor/` 302 sin sesión; enlace Intranet presente. Como dueño (sesión forzada dentro de una transacción deshecha): `/analisis/motor/` y `/analisis/` 200.
- El motor no tiene ejecuciones guardadas en el servidor; la primera la genera el dueño desde la pantalla.
- No se modificó PostgreSQL, credenciales ni el acceso sin TOTP; no se enviaron correos.

Reversión: mismo procedimiento de `DESPLIEGUE_2026-11-13.md`, usando el respaldo de esta fecha. Evidencia local en `C:/proyectos/Nueva Empresa/despliegue_2026-11-16/`.

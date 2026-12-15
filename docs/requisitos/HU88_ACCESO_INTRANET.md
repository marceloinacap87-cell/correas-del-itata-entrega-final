# HU-88 — Acceso de trabajadores desde Intranet

**Fecha:** 14-11-2026.  
**Estado:** implementada, verificada y publicada en la demo HTTPS el 16-11-2026.  
**Relación:** precisa HU-72 y RF-19; navegación pública relacionada con RF-18. Necesidad N-06. Prioridad Must por solicitud del usuario; puntos por estimar. Ajuste de navegación de I6, sin dependencia del motor predictivo.

Como visitante o cliente, quiero que la pantalla de ingreso muestre únicamente el acceso de clientes y que el acceso de trabajadores esté disponible mediante un enlace Intranet en el pie de página, para distinguir el ingreso comercial del acceso interno.

## Criterios de aceptación

- CA-88.1: `/ingresar/` conserva el formulario de clientes, recuperación de clave, registro y Google cuando esté configurado; no contiene la invitación «¿Trabajas en…?» ni el enlace al equipo dentro del formulario o su contenido principal.
- CA-88.2: el pie público muestra un único enlace de acceso interno denominado «Intranet», dirigido a `/equipo/ingresar/`. Es un enlace navegable con teclado.
- CA-88.3: Intranet abre el ingreso separado de trabajadores. Se conservan rutas, permisos, separación de roles, límites de intentos y política de autenticación de cada entorno; no se crea un acceso sin controles.
- CA-88.4: se conservan los accesos existentes de clientes y trabajadores. La verificación incluye la regresión de accesos separados y registro, y la inspección del HTML renderizado para comprobar que el único enlace al equipo aparece en el footer con el texto Intranet.

## Implementación y evidencia

- `backend/templates/account/ingreso_clientes.html`: retirada la invitación y el enlace de trabajadores del contenido del acceso de clientes.
- `backend/templates/sitio/parciales/_pie_publico.html`: renombrado el enlace existente a «Intranet».
- Pruebas ejecutadas: `tests/cuentas/test_accesos_separados.py` y `tests/cuentas/test_registro_clientes.py`: 88 aprobadas.
- HTML renderizado de `/ingresar/`: HTTP 200; único enlace `/equipo/ingresar/` con texto Intranet situado en footer.

Esta historia se formaliza después de la implementación para subsanar la omisión documental. Es una precisión de navegación solicitada por el usuario y no una nueva elección tecnológica; no añade bibliotecas ni cambia la arquitectura. Incorporada a los informes el 16-11-2026 (Informe 1 §3.4.12 e Informe 2 §4.2.13).

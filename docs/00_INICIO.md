# Cómo iniciar la conversación de desarrollo

## Preparación (una vez)

1. Abrir una sesión nueva de Claude Code con la carpeta **`C:\proyectos\Nueva Empresa\correas-itata`** como directorio de trabajo. Así lee `CLAUDE.md` automáticamente.
2. Recomendado: crear un repositorio git (`git init`) y uno privado en GitHub, para usar GitHub Actions y GitHub Projects.
3. Tener instalado Docker Desktop. Python 3.13 y Node 26 ya están en el equipo.

## Mensaje para pegar en la nueva conversación

```text
Vas a construir el sistema de Correas del Itata siguiendo este repositorio.
Lee CLAUDE.md y luego docs/01_DISENO.md, docs/02_ALGORITMOS.md, docs/04_HOJA_DE_RUTA.md,
docs/03_LIBRERIAS.md y docs/05_DATOS_SEMILLA.md.

Empieza por la fase 0 del incremento I1 (estructura del repositorio, Docker Compose,
settings, usuario propio con roles y MFA, Bitacora, django-vite con Tailwind, CI y el
comando cargar_caso). Antes de escribir código, muéstrame un plan breve de la fase 0
con los archivos que vas a crear y confirma las versiones de docs/03_LIBRERIAS.md
contra PyPI y npm. Trabaja historia por historia con pruebas, y al terminar cada una
actualiza docs/BITACORA_DESARROLLO.md. No hagas commit sin pedírmelo.
```

## Mensajes para continuar en sesiones siguientes

- "Continúa con la siguiente historia pendiente de I<n> según docs/BITACORA_DESARROLLO.md."
- "Cierra el incremento I<n>: ejecuta todas las pruebas, Playwright y la cobertura, y prepara la demostración de sus escenarios CA."
- "Revisa el incremento I<n> contra CLAUDE.md (definición de terminado) y lista lo que falta."

## Qué revisar ustedes en cada incremento

- Que los escenarios CA del incremento se ejecuten en la demostración con los datos del caso.
- Que la prueba de referencia del motor correspondiente dé el valor esperado: calibración de 1.590 correas al mes, MAPE ≈ 10,4 % y 30 correas por piel teóricas.
- Que las decisiones nuevas queden en `docs/06_DECISIONES.md`, sobre todo si afectan lo escrito en los informes.

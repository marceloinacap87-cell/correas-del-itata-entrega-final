# Catálogo de demostración local

Desde el 12-11-2026, `preparar_demo` incorpora también [dos años de histórico de ventas](HISTORICO_DEMO.md):
1.187 ventas sintéticas, 27.035 correas y 24 pedidos cancelados, entre noviembre de 2024 y
octubre de 2026, conservando el stock y los seis pedidos en curso del caso.

La base de prueba ya está creada en `backend/datos_demo/catalogo.sqlite3`, separada de la base habitual. Los archivos subidos están en `backend/datos_demo/media`. Ambas rutas están excluidas de Git y del build Docker.

Abrir `http://127.0.0.1:8010/catalogo/` mientras el servidor local esté funcionando. Para iniciarlo de nuevo, ejecutar `./iniciar-demo.ps1` desde PowerShell en la raíz de correas-itata. El script prepara la base y arranca Django solo en 127.0.0.1:8010. Usa el build compilado existente; si faltan estáticos, ejecutar primero `npm run build` desde frontend.

## Contenido

Se revisó `DEV---Talabarteria-Chillan-main.zip`, cuya carpeta interna tiene el mismo nombre. El cargador reutiliza los artículos, rangos e imágenes del ejemplo y los datos sintéticos del caso:

- 15 artículos publicados y marcados `es_prueba`: cuatro correas programables y once productos para cotizar.
- Ocho categorías: Correas, Monturas, Bolsos, Accesorios, Ecuestre, Viaje, Mascotas y Decoración.
- Quince fotos con sus miniaturas, el video de portada (`portada.mp4`) y la imagen de Nosotros. La portada de prueba no usa imagen: muestra el logo en la pantalla inicial y luego el video; si el video falla, queda el fondo degradado de la marca.
- 48 variantes de correas, listas de materiales y precios; datos sintéticos de clientes, inventario, estaciones e historial para probar el sistema.

Los productos para cotizar incluyen monturas, carteras y bolsos, maletines, accesorios, creaciones a medida, riendas, billeteras, llaveros, arneses, bolsos de viaje y marcos. Los precios de referencia son de demostración, no una lista comercial aprobada.

## Aislamiento y repetición

`config.settings.demo` no lee `.env`, fija SQLite local, medios separados, correo de consola y pagos/documentos falsos; no usa Redis ni Google ni proveedores reales. Sus cookies usan nombres propios. `preparar_demo` rechaza ejecutarse contra otra base o settings habituales.

La preparación se puede repetir: conserva los 15 artículos, 15 fotos y ocho categorías sin duplicarlos. No usar `--retirar` para reiniciar esta base, ya que todo su contenido es de prueba. El sitio muestra un aviso explícito de demostración.

El catálogo es público. Desde el 13-11-2026 las siete cuentas de prueba usan la clave
la clave compartida de demostración (entregada al docente; variable CLAVE_PERFILES_DEMO), sin código por correo ni TOTP, por autorización expresa del usuario.
`preparar_demo` normaliza las claves; para repetir únicamente esta configuración:

```text
backend/.venv/Scripts/python.exe backend/manage.py configurar_accesos_demo --settings=config.settings.demo
```

Los roles y permisos se conservan. La omisión de segundo factor es exclusiva de los
entornos de demostración/desarrollo y no se aplica a producción habitual.

## Verificaciones

La preparación se ejecutó dos veces con el mismo conteo. Portada, catálogo, Nosotros y contacto respondieron 200; se solicitaron las 15 fotos y se comprobó en Edge que las imágenes del catálogo estaban cargadas. Se verificaron cuatro productos vendibles con las reglas de HU-62. Captura: `backend/evidencia/i6/catalogo-demo-cargado.png`. Las pruebas del cargador y del rechazo de otras bases pasan; la base habitual y producción no se modificaron.

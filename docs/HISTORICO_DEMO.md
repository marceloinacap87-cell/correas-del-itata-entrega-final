# Histórico de ventas para la presentación

Implementado el 12-11-2026 por solicitud del usuario. Disponible en la demo local y, desde el 13-11-2026, en la demo HTTPS del servidor. Ventas entregadas en los **24 meses de noviembre de 2024 a octubre de 2026**:
1.187 ventas, 27.035 correas y 24 pedidos cancelados adicionales. Se conservan los seis
pedidos en curso. Algunos encargos se registran antes del mes de entrega.

## Procedencia y estacionalidad

Los totales mensuales son los de `DEMANDA_POR_ANO` y `05_DATOS_SEMILLA.md`. Su desglose en
pedidos, fechas, clientes, variantes, campañas, documentos y pagos es **sintético [S]**.
No acredita ventas reales ni resultados del sistema. Los 34 meses de `DemandaHistorica`
siguen intactos: son el agregado de la misma demanda, no ventas adicionales. Noviembre y
diciembre de 2026 siguen siendo proyecciones y no se cargan como pasado.

| Temporada | Contexto de la simulación |
|---|---|
| Enero | Turismo y temporada de campo |
| Febrero | San Valentín |
| Marzo y abril | Retorno laboral, reposición y temporada ecuestre |
| Mayo | Día de la Madre |
| Junio | CyberDay y Día del Padre |
| Julio | Reposición de invierno |
| Agosto y septiembre | Preparación de Fiestas Patrias; más hebilla de fragua |
| Octubre | CyberMonday |
| Noviembre | Black Friday |
| Diciembre | Navidad |

Se conservan los máximos de septiembre y diciembre del caso. Las campañas distribuyen
actividad dentro del mes, sin aumentar el total. Su efecto en esta empresa es un supuesto,
no una conclusión de las fuentes. No se presupone participación oficial en eventos Cyber,
ni se inventa un día del cuero o una fecha única del rodeo.

Fechas contrastadas con fuentes primarias:

- [CyberDay 2025, 2 de junio (CCS)](https://www.ccs.cl/ecommerce/cyberday-2025-arranca-con-cifras-historicas-us200-millones-en-transacciones-durante-el-primer-dia/).
- [CyberMonday 2025, 6 de octubre (CCS)](https://www.ccs.cl/ecommerce/cyber-monday-2025/).
- [CyberDay 2026, 1 al 3 de junio (CCS)](https://www.ccs.cl/2026/05/26/cyberday-2026-incorporara-inteligencia-artificial-facilitar-la-experiencia-de-compra-online/).
- [CyberMonday 2026, 5 al 7 de octubre (CCS)](https://www.ccs.cl/ecommerce/cybermonday-2026/).
- [Black Friday 2024, 29 de noviembre (CCS)](https://prueba.ccs.cl/ecommerce/blackfriday-ccs-2024-mas-de-550-sitios-web-y-2000-tiendas-fisicas-se-unen-al-ultimo-evento-oficial-de-ofertas-del-ano/).
- [Black Friday 2025, 28 de noviembre (CCS)](https://cyber.cl/blackfriday/informacion).
- [Fiestas Patrias, 18 y 19 de septiembre (Chile Travel)](https://chile.travel/eventos/fiestas-patrias-2026/).

Los regalos se entregan antes de la celebración. El registro empresa anticipa la entrega
15 días y el minorista siete, salvo Cyber y Black Friday, que se registran durante el evento.
Black Friday tiene entrega rápida dentro del mes como supuesto de disponibilidad histórica;
no se simula la fabricación de esos artículos.

## Supuestos y límites

- Solo las cuatro correas programables tienen ventas; los once artículos para cotizar
  conservan su función. 15 % de unidades al consumidor, en pedidos de hasta cuatro; el resto
  entre las diez empresas, con pedidos de 50 a 150 unidades.
- Un cliente consumidor agregado representa el legado de demo; no es una persona real ni se
  vincula automáticamente a las cuentas del portal.
- Precios históricos: 90 % de referencia en 2024, 95 % en 2025 y 100 % en 2026 [S]. Se fijan
  en las líneas sin alterar listas vigentes. IVA y redondeos usan las funciones del sistema.
- Cada venta tiene orden histórica terminada, lotes de hasta 50, despacho entregado,
  factura o boleta en ambiente `falso` y pago simulado al entregar. El documento conserva
  el formato de la exportación existente. No se ejecutan proveedores ni correos.
- Hay una cancelación por mes, sin cobro, despacho ni documento; no integra unidades vendidas.
- No se crean reservas, movimientos, compras ni avances de estaciones. El stock y el faltante
  de cuero café de la presentación se conservan. La bitácora registra hoy la importación como
  `SIMULACIÓN`, sin retroceder su fecha ni emitir avisos históricos.
- Las entregas son completas y puntuales por construcción. Su OTIF es sintético y no demuestra
  mejoras reales. Costos, rendimiento, tiempos y trazabilidad integral siguen sin evidencia
  de operación importada: no se inventan mediciones para completar indicadores.

## Uso

Desde `backend/`, previsualizar sin escribir:

```powershell
.\.venv\Scripts\python.exe manage.py cargar_historico_demo --simular --settings=config.settings.demo
```

Cargar en una demo preparada:

```powershell
.\.venv\Scripts\python.exe manage.py cargar_historico_demo --settings=config.settings.demo
```

`preparar_demo` también lo invoca: `iniciar-demo.ps1` conserva el histórico al arrancar.
La carga comprueba marca de demo, motor SQLite y ruta exacta `datos_demo/catalogo.sqlite3`.
No admite la base habitual. Una transacción completa revierte la carga ante fallo.
Las claves UUID estables evitan duplicados y no reescriben pedidos importados.

Parámetros editables: `backend/apps/sitio/demo/historico.json`. Editarlos después de cargar
no modifica registros anteriores. Cambiar la versión añadiría otro conjunto; no usarlo para
reiniciar. Conservar un respaldo antes de ajustar el escenario.

Para presentar, ingresar con una cuenta autorizada a `/pedidos/` y filtrar entregados o
cancelados. `/contabilidad/exportar/?ano=2025&mes=9` exporta septiembre de 2025; diciembre
de 2025 permite mostrar el segundo máximo. `/indicadores/?mes=2025-09` muestra el tablero
existente, con los límites de evidencia indicados arriba.

## Validación

14 pruebas conjuntas del histórico, demo local y catálogo: conservación de totales, fechas,
montos, unidades despachadas, ausencia de movimientos y avisos, rechazo de otra base,
simulación sin escritura, reversión, exportación e idempotencia. Ruff pasó sobre los Python
modificados. No se cambiaron pantallas ni se validó visualmente el navegador.

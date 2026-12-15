# Datos semilla y parámetros iniciales

Origen: Anexo B del Informe 1 (`docs/fuentes/informe1_anexos_A_D.md`), consultado al 2 de noviembre de 2026. El comando `manage.py cargar_caso` debe cargar exactamente estos datos para el desarrollo, las pruebas y las demostraciones. **Todos los valores son parámetros editables**, porque se reemplazarán con la medición en el taller.

Convención de confiabilidad: **[C]** dato del caso; **[D]** derivado de datos del caso; **[S]** supuesto de diseño por confirmar con la empresa. Todo valor [S] debe verse como "por confirmar" en la pantalla de parámetros.

## Empresa y personas

- Correas del Itata SpA, Chillán. Taller en una casa; señal Wi-Fi inestable con 3 o 4 cortes por semana de 5 a 20 minutos, y 1 o 2 al mes de 2 a 4 horas. [C]
- Usuarios: Rodrigo Sepúlveda (`dueno`), Carolina Riquelme (`administracion`), Luis Fuentes (`operario`, preparación) y Daniela Toro (`operario`, confección). Los correos se generan como ficticios, con `@correasdelitata.test`. [C] para los nombres y [S] para los correos.

## Productos [C]

| Código | Producto | Ancho | Precio empresa (neto) | Precio persona (con IVA) | Costo de material |
|---|---|---|---|---|---|
| C3-L | 3 cm lisa | 3 | $9.000 | $13.000 | $4.026 |
| C4-L | 4 cm lisa | 4 | $10.000 | $15.000 | $5.125 |
| C4-D | 4 cm doble costura | 4 | $11.000 | $16.500 | $5.150 |
| C4-F | 4 cm con hebilla de fragua | 4 | $13.500 | $20.000 | $5.650 |

Colores: negro, café y miel. Largos: 90, 100, 110 y 120 cm, con una mezcla de 15 / 35 / 30 / 20 %. Hay 4 × 3 × 4 = **48 variantes**. El pedido mínimo para empresas es de 50 correas (RN-08).

## Lista de materiales por correa

| Material | C3-L | C4-L | C4-D | C4-F | Origen |
|---|---|---|---|---|---|
| Cuero del color (pieles) | 1 / 36,3 | 1 / 27,2 | 1 / 27,2 | 1 / 27,2 | [D] Tabla B.6, rendimiento actual; el motor aplica 5 % de holgura (RN-04) |
| Hebilla estándar | 1 | 1 | 1 | 0 | [D] Tabla B.12: 470 para 470 correas que no son C4-F |
| Hebilla de fragua | 0 | 0 | 0 | 1 | [D] 60 para 60 C4-F |
| Remaches y pasadores | 2 | 2 | 2 | 2 | [D] 1.060 para 530 correas |
| Hilo y tinte (unidad) | 1 / 1.000 | 1 / 1.000 | 1 / 1.000 | 1 / 1.000 | [C] entrevista: una unidad rinde unas 1.000 correas |

Comprobación: 150 C4-L negras más 50 C3-L negras requieren 150/27,2 + 50/36,3 = **6,9 pieles**, igual que la Tabla B.12. La doble costura usa más hilo, lo que no está cuantificado [S].

## Estaciones y tiempos [C]

| Orden | Estación | Min/100 correas | Responsable | Reemplazo |
|---|---|---|---|---|
| 1 | Corte | 33 | Luis | Rodrigo |
| 2 | Virado | 55 | Luis | Rodrigo |
| 3 | Descarnado | 55 | Luis | Rodrigo |
| 4 | Perforado | 155 | Luis | Rodrigo |
| 5 | Teñido | 167 | Luis | Daniela |
| 6 | Costura | 245 | Daniela | Rodrigo |
| 7 | Remachado | 167 | Daniela | Luis |
| 8 | Control y empaque | 123 | Rodrigo | Carolina |

Los mismos tiempos aplican a los cuatro productos [S]: el caso no los distingue. La C4-D probablemente toma más tiempo en costura, y debe recalibrarse con HU-29.

## Parámetros de capacidad y promesa

| Parámetro | Valor inicial | Origen |
|---|---|---|
| `jornada_minutos` | 480, de lunes a viernes | [S], calibrado para obtener ≈ 1.600 correas al mes |
| `eficiencia` | 0,70 | [C] |
| `preparacion_min` por pedido | 60 | [C] |
| `secado_horas` | 4 | [C] RN-11 |
| `corte_secado_hora` | 14:00 | [C] RN-11 |
| `lote_max` | 50 correas | [S] (una caja) |
| `dias_despacho` | 1 día hábil | [S] |
| Cupo semanal de consumidores | 46 correas; 70 en septiembre y diciembre | [C] RN-09 |
| Plazo de encargos de consumidores | 7 días desde el abono de 50 % | [C] RN-09 |
| `plazo_respuesta_cliente` | 3 días hábiles para aceptar la propuesta | [S] recomendado, por confirmar |
| Capacidad declarada | 1.603 correas al mes | [C] (prueba de calibración) |

## Proveedores [C]

| Material | Proveedor | Plazo normal | Plazo en peak | Lote mínimo | Precio neto | Pago | Rol |
|---|---|---|---|---|---|---|---|
| Cuero | Curtiembre, Santiago | 7 | 12 | 10 pieles | $125.000 | Crédito 60 días, cupo $20 M | Principal |
| Cuero | Distribuidor, Concepción | 2 | 3 | 1 piel | $145.000 | Contado | Respaldo |
| Hebilla estándar | Importador, Santiago | 15 | 20 | 500 | $600 | 30 días | Principal |
| Hebilla estándar | Tienda de herrajes, Santiago | 4 | 6 | 100 | $700 | Contado | Respaldo |
| Hebilla de fragua | Herrero artesanal | 30 | 30 | 50 | $1.100 | Contado | Único; tope de 200 al mes (RN-10) |
| Remaches y pasadores | Proveedor local, Chillán | 3 | 3 | 1.000 | $50 | Contado | Principal |
| Hilo y tinte | Distribuidor, Santiago | 5 | 8 | 2 unidades | $50.000 | Contado | Principal |

Los meses de peak son septiembre y diciembre. La bodega admite 60 pieles en total (RN-15). Los nombres comerciales de los proveedores no están en el caso: usar nombres genéricos [S].

## Corte de cuero [C]

Zona útil de 250 × 63 cm. Columnas por piel: 15 para 4 cm y 20 para 3 cm. El largo de tira es el largo más 12 cm. Dos tiras comparten una columna si suman ≤ 250 cm. Hoy se obtienen 27,2 correas de 4 cm por piel (teórico 30) y 36,3 de 3 cm (teórico 40). El retazo es cerca del 18 %.

## Clientes empresa [C]

| Código | Tipo y ciudad | Correas al mes | Plazo exigido | Plazo de pago pactado | Pago real | Cupo |
|---|---|---|---|---|---|---|
| CL-01 | Cadena de vestuario, Concepción | 300 | 15 días | 60 | 72 | $8,9 M |
| CL-02 | Ropa de trabajo, Los Ángeles | 220 | 15 | 60 | 68 | $6,5 M |
| CL-03 | Distribuidor, Talca | 180 | 15 | 30 | 36 | $2,7 M |
| CL-04 | Agroferretería, Chillán | 100 | 10 | 30 | 33 | $1,5 M |
| CL-05 | Ferretería, Linares | 50 | 15 | 30 | 41 | $0,7 M |
| CL-06 | Tienda de ropa, Chillán | 50 | 10 | 30 | 30 | $0,7 M |
| CL-07 | Tienda huasa, Parral | 110 | 20 | 30 | 35 | $2,1 M |
| CL-08 | Asociación de rodeo, San Carlos | 30 | 25 | 15 | 18 | $0,3 M |
| CL-09 | Agroservicios, Bulnes | 110 | 15 | 30 | 44 | $1,7 M |
| CL-10 | Regalos y turismo, Pinto | 50 | 15 | 30 | 31 | $0,9 M |

CL-05 y CL-09 superan su cupo y sirven para CA-10. **Categoría del cliente** (RN-07): no está definida en el caso [S]. Propuesta inicial: A para CL-01 y CL-02, B para CL-03, CL-07 y CL-09, y C para el resto, por confirmar con la empresa. RUT, razón social y contactos son sintéticos y válidos solo en su formato (dígito verificador correcto) [S].

## Despachos [C]

Concepción y Talca, $8.500 por caja; Los Ángeles, $8.000; Linares, $7.500; Parral, $7.000; clientes cercanos, ruta propia a $9.000 por salida; persona, courier a $4.500 pagado por el cliente, o retiro sin costo. Una caja lleva 50 correas y pesa unos 10 kg.

## Estado inicial al 2 de noviembre de 2026 [C]

Pedidos en curso (Tabla B.11): CL-01 C4-L negro 150 para el 16-nov; CL-02 C4-D café 110 para el 17-nov; CL-04 C3-L negro 50 para el 10-nov; CL-07 C4-F café 60 para el 20-nov; CL-09 C4-L café 110 para el 16-nov; CL-10 C3-L miel 50 para el 17-nov. Total: 530 correas. El largo no viene en la tabla: repartirlo con la mezcla 15 / 35 / 30 / 20 % [S].

Bodega (Tabla B.12): cuero negro 8, café 5 y miel 2 pieles; hebilla estándar 1.000; hebilla de fragua 90; remaches 3.000. El hilo y tinte no se informan; usar 3 unidades [S]. **Resultado esperado**: el cuero café queda en −5,3 pieles frente a lo requerido, y la demostración de CA-03 parte de ahí.

## Demanda histórica [C]

| Mes | 2024 | 2025 | 2026 |
|---|---|---|---|
| Ene | 405 | 760 | 1.220 |
| Feb | 360 | 640 | 980 |
| Mar | 420 | 785 | 1.280 |
| Abr | 445 | 820 | 1.280 |
| May | 515 | 910 | 1.340 |
| Jun | 415 | 730 | 1.040 |
| Jul | 410 | 720 | 1.040 |
| Ago | 605 | 1.065 | 1.520 |
| Sep | 890 | 1.725 | 2.220 |
| Oct | 610 | 1.085 | 1.400 |
| Nov | 675 | 1.240 | 1.580 (proyectado) |
| Dic | 950 | 1.610 | 2.100 (proyectado) |

## Línea base de indicadores [C]

OTIF 65 %; primera respuesta 9 h; confirmación con fecha 32 h; error de fecha 6,5 días; fechas acertadas (±1 día) 45 %; exactitud de inventario 70 %; faltas de material 3 al mes; 27,2 correas de 4 cm por piel; devoluciones de empresas 0,8 % y de personas 1,5 %; trazabilidad 0 %. Las metas están en `docs/requisitos/requisitos.md`.

## Tiempos de referencia por etapa del flujo (`flujo.TiempoReferencia`) [S]

Tiempo máximo esperado en cada etapa antes de que un pedido se marque detenido en el tablero del flujo (HU-110, CA-110.2). Todos son parámetros editables por el dueño, por confirmar con la empresa [S]:

| Etapa (`Etapa`) | Nombre | Sección responsable | Horas de referencia | Origen |
|---|---|---|---|---|
| `evaluacion` | Registro y evaluación | Jefe comercial | 8 h | [S] 1 jornada laboral (alineado con primera respuesta base de 9 h) |
| `materiales` | Visto bueno de materiales | Jefe de bodega | 8 h | [S] 1 jornada laboral para verificar existencias o informar faltante |
| `aprobacion` | Aprobación y confirmación | Dueño | 24 h | [S] dentro de las 32 h base de confirmación con fecha |
| `orden` | Órdenes de trabajo | Jefe de producción | 8 h | [S] 1 jornada laboral tras confirmarse el pedido con reserva |
| `fabricacion` | Fabricación | Operario | 72 h | [S] 3 días corridos de paso por estaciones para un lote estándar |
| `recepcion` | Recepción de terminados | Jefe de bodega | 8 h | [S] 1 jornada laboral desde el término en la última estación |
| `entrega` | Despacho y entrega | Jefe comercial | 24 h | [S] 1 día (`dias_despacho` = 1 día hábil) |
| `facturacion` | Documento tributario | Finanzas | 24 h | [S] 1 día desde la confirmación de entrega |

# Especificación I12 a I16 — Perfiles, flujo integrado, facturación por período, sitio comercial y BI

Estado al 21-11-2026. I12, I16, I13, I14 e I15 implementados localmente con evidencia E2E registrada en la bitácora. HU-92 integra la validación de HU-107. Las tres pruebas de concurrencia de recepción, despacho y facturación pasaron en PostgreSQL 17.
Historias y criterios:

- `docs/requisitos/HU89_103_PERFILES_FACTURACION_SITIO_BI.md` (HU-89 a HU-103, CA-89.1 a CA-103.5);
- `docs/requisitos/HU104_111_FLUJO_INTEGRADO.md` (HU-104 a HU-111, CA-104.0 a CA-111.5).

Decisiones: D-60 a D-66 en `docs/06_DECISIONES.md`.

Orden de ejecución: I12 → I16 → I13 → I15, con I14 en paralelo. I16 lleva un número mayor porque se registró después, pero se construye antes de I13.

## 1. Problema

1. **La organización interna no escala.** Cada usuario tiene un solo rol, entre 5. El dueño concentra 22 enlaces de menú y mezcla la operación diaria con las decisiones. Un taller de 4 personas que crece necesita delegar por sección sin crear cuentas duplicadas.
2. **La facturación no se ajusta a la práctica B2B.** Hoy se emite un documento por despacho. Los clientes empresa reciben varias guías en el mes y esperan una factura mensual.
3. **El sitio público no lleva al canal mayorista.** No hay una ficha de producto. El flujo de solicitud mayorista existe, pero no se llega a él desde el producto y no filtra solicitudes informales.
4. **El análisis está disperso** en 5 pantallas con cálculos propios. El dueño no tiene una vista integrada de la empresa.
5. **La presentación pública está incompleta:** no hay pantalla inicial, la historia está vacía y las preguntas frecuentes no aceptan consultas escritas.
6. **Las secciones no se entregan el trabajo entre sí.** Los datos pasan de un módulo a otro, pero ninguna sección valida lo que recibe:
   - Bodega no revisa los materiales antes de la aprobación.
   - Solo el dueño genera órdenes de trabajo.
   - Se despacha lo que el operario marcó como terminado, sin recepción de Bodega.
   - Finanzas factura sin ver quién validó cada etapa.
   - No hay una vista que muestre el recorrido completo de un pedido.

## 2. Objetivos medibles

| Objetivo | Medida de éxito |
|---|---|
| Reducir la carga del dueño | Menú del dueño con 5 entradas o menos (hoy 22); panel con decisiones y 6 a 8 indicadores |
| Delegar por sección | 4 roles nuevos con su matriz de permisos verificada por prueba parametrizada |
| Permitir varios roles | Una persona con 2 o más roles cambia el rol activo; el menú, los permisos y el color cambian juntos |
| Facturar por período | Una factura por cliente y mes con N guías; 0 despachos facturados dos veces, también ante solicitudes simultáneas |
| Canal mayorista | Desde cualquier ficha se llega al precio mayorista en 3 pasos o menos si el cliente está aprobado |
| Filtro de formalidad | Las solicitudes que no cumplen no llegan al dueño; el resultado de cada verificación queda adjunto |
| BI integrado | `/bi/` reemplaza 5 pantallas; los totales cuadran con las fuentes sin diferencia |
| Flujo integrado | Un pedido recorre las 8 etapas con un usuario distinto en cada una; 0 despachos por sobre lo recibido por Bodega y 0 documentos de despachos sin validar |
| Evidencia del flujo | La línea de tiempo de cada pedido muestra el 100 % de sus etapas con responsable, rol activo y fecha |

## 3. Perfiles y responsabilidades

| Rol | Clave | Color (D-60) | Responsabilidad | Menú principal |
|---|---|---|---|---|
| Dueño | `dueno` | Oro viejo | Decide y analiza | Panel, Decisiones, BI, Bitácora, Usuarios |
| Finanzas | `finanzas` | Verde botella | Facturación, cobranza, pagos, costos y contador | Facturación, Cobranza, Pagos, Exportaciones, BI Finanzas |
| Jefe de producción | `jefe_produccion` | Terracota | Capacidad, programación y avance | Planificación, Simulador, Gantt, Taller, BI Producción |
| Jefe de bodega | `jefe_bodega` | Azul acero | Materiales, stock y compras | Inventario, Recepciones, Materiales, Compras, Proveedores, BI Bodega |
| Jefe comercial | `jefe_comercial` | Burdeo | Pedidos, precios, catálogo y clientes | Pedidos, Precios, Catálogo web, Solicitudes mayoristas, BI Comercial |
| Administrador | `administracion` | Gris pizarra | Sistema, no operación | Usuarios y roles, Sitio público, Preguntas frecuentes, Privacidad, Carga de datos |
| Operario | `operario` | Café vaqueta | Registrar avances | PWA del taller |
| Cliente mayorista | `cliente_empresa` | Tema de marca | Comprar al por mayor | Portal, Precios mayoristas, Mis pedidos, Facturas |
| Cliente minorista | `consumidor` | Tema de marca | Comprar al detalle | Tienda, Mis pedidos, Solicitar cuenta mayorista |

Reglas:

- Permisos según el **rol activo** (D-61).
- Los roles de cliente no se combinan con roles internos.
- El segundo factor se exige si algún rol asignado lo requiere.

## 3.1 Flujo entre secciones (I16, D-66)

| Etapa | Sección que la ejecuta | Qué valida | Pasa a | Historia |
|---|---|---|---|---|
| 1. Registro y evaluación | Comercial | Líneas, fecha sugerida y faltantes | Bodega | Existente |
| 2. Visto bueno de materiales | Bodega | Disponible suficiente o faltante con propuesta de compra | Dueño | HU-104 |
| 3. Aprobación y confirmación | Dueño y cliente | Fecha comprometida y reserva (D-04) | Producción | Existente |
| 4. Órdenes de trabajo | Producción | Reserva completa; lotes con QR | Operario | HU-105 |
| 5. Fabricación | Operario | Avance por estación | Bodega | Existente |
| 6. Recepción de terminados | Bodega | Cantidad conforme por lote | Comercial o Bodega | HU-106 |
| 7. Despacho y entrega | Comercial o Bodega | Hasta lo recibido conforme; entrega confirmada | Finanzas | Existente, ajustado |
| 8. Documento tributario | Finanzas | Despacho recibido y entregado | — | HU-107, HU-92 |

Reglas:

- Cada traspaso deja un registro en la bitácora con el rol activo y un aviso para la sección que recibe (HU-108).
- Si ninguna persona tiene asignado el rol que recibe, la tarea va al dueño.
- Una persona con los dos roles de un traspaso igual lo registra en dos pasos, uno con cada rol activo.
- Las excepciones (aprobar sin visto bueno, generar una orden sin reserva completa) son solo del dueño, con motivo.
- Los encargos de la tienda conservan su flujo: reservan al pagar (D-44) y no esperan el visto bueno de Bodega.

## 4. Alcance funcional

- **I12 (HU-89, 90, 91, 103):** asignación de roles, rol activo con selector, 4 roles nuevos, matriz de permisos, menú por rol, panel reducido del dueño y tokens de color por rol.
- **I16 (HU-104 a 111):** visto bueno de Bodega, órdenes por el jefe de producción, recepción de terminados por lote, regla única de despacho facturable, bandeja «Por atender» por sección, pestaña «Trazabilidad» del pedido con exportación a PDF, indicador de pedidos detenidos y caso de demostración con E2E de punta a punta.
- **I13 (HU-92, 93):** pantalla de facturación por período (mes y cliente, selección de despachos, vista previa, emisión con referencias a guías) y resumen mensual exportable. Solo lista los despachos facturables según la regla de HU-107.
- **I14 (HU-94 a 100):** ficha `/catalogo/<slug>/`, botón «Mayorista» según el estado del usuario, campos nuevos de la solicitud, filtro tributario por adaptador, pantalla inicial, historia con línea de tiempo y chatbot de preguntas frecuentes administrables.
- **I15 (HU-101, 102):** app `bi` con dimensiones y hechos, carga nocturna idempotente, conciliación y panel `/bi/` con pestañas por área, filtros en la URL y permisos por sección.

## 5. Fuera de alcance

- Multiempresa (regla del proyecto).
- Una herramienta BI externa (D-65).
- Un modelo de IA en el chatbot (D-64).
- Conexión real al SII en la demo (D-63).
- Facturas que mezclen clientes o meses.
- Notas de crédito por período: se mantienen las notas por documento.
- Cambiar la PWA del taller, salvo el color del operario. La recepción de terminados (HU-106) es una pantalla de Bodega en la intranet, no de la PWA.
- Inventario de producto terminado: las correas se fabrican por pedido y la recepción se registra por lote, sin stock de terminados.
- Un motor de flujos configurable: las 8 etapas son fijas y se implementan con los estados y servicios existentes.

## 6. Requisitos no funcionales aplicables

- RNF-02: el panel del dueño responde en menos de 1 s (p95) y el BI en menos de 1,5 s (p95) con 24 meses de demostración.
- RN-06: la emisión por período, la carga del BI, el visto bueno y la recepción de terminados son idempotentes por clave.
- RNF-06: dos recepciones o despachos simultáneos del mismo lote no superan lo terminado ni lo recibido.
- La línea de tiempo de un pedido con 50 eventos responde en menos de 1 s (p95), sin N+1.
- Todo cambio de rol, emisión, decisión de solicitud y edición de preguntas o de la historia queda en `Bitacora`.
- Permisos por objeto con una prueba negativa por recurso y por rol nuevo.
- Contraste WCAG AA, uso en tablet de 800 × 1280 o más y textos en español de Chile.
- Las pruebas nunca llaman servicios reales: OpenFactura y el verificador tributario usan adaptadores falsos.

## 7. Escenarios de aceptación principales (Gherkin resumido)

```gherkin
Escenario: rol activo
  Dado Camila con los roles finanzas y jefe_comercial
  Cuando cambia el rol activo a finanzas
  Entonces ve el menú de Finanzas en verde botella
  Y recibe 403 en /catalogo/precios/
  Y la bitácora registra el cambio

Escenario: factura de período
  Dado CL-01 con 4 despachos entregados en octubre y 1 ya facturado
  Cuando Finanzas elige octubre, CL-01 y marca 3 despachos
  Entonces se emite 1 factura tipo 33 que referencia 3 guías
  Y un segundo intento con los mismos despachos se rechaza

Escenario: botón Mayorista
  Dado un consumidor sin solicitud
  Cuando presiona «Mayorista» en la ficha C4-L
  Entonces llega al formulario de solicitud mayorista

Escenario: filtro tributario
  Dada una solicitud con un RUT sin inicio de actividades
  Entonces queda «No admitida» con su motivo
  Y no aparece en las decisiones del dueño

Escenario: pedido de punta a punta
  Dado el pedido de demostración de 100 correas de CL-01
  Cuando el jefe comercial lo evalúa, el jefe de bodega da el visto bueno,
    el dueño lo aprueba, el cliente confirma, el jefe de producción genera la orden,
    el operario registra los avances, el jefe de bodega recibe 98 conformes y 2 con defecto,
    se despachan y entregan las 98 y Finanzas emite la factura
  Entonces la línea de tiempo muestra las 8 etapas con su responsable y rol activo
  Y no se pueden despachar más de 98 correas de ese pedido

Escenario: factura sin validación de Bodega
  Dado un despacho entregado cuyo lote no tiene recepción de Bodega
  Cuando Finanzas intenta emitir su factura
  Entonces el sistema lo rechaza con un mensaje claro
  Y no llama al adaptador DTE

Escenario: rol sin persona asignada
  Dado que nadie tiene el rol de jefe de bodega
  Cuando un pedido queda evaluado
  Entonces el visto bueno aparece en la bandeja del dueño

Escenario: BI conciliado
  Dado el histórico de demostración
  Cuando se carga el BI
  Entonces las ventas netas de cada mes son iguales a la suma de los documentos emitidos
```

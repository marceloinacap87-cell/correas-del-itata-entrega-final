# Alcance de rectificación posterior a la emisión de facturas agrupadas (T17.8 / CA-114.5)

Estado al 21-11-2026: **Definido para historia posterior** (no implementado en I17).

## 1. Casos de ajuste a cubrir

1. **Anulación total de factura agrupada (Nota de Crédito tipo 61):**
   - Por error en datos del receptor, error de precios/cantidades o rechazo comercial posterior a la emisión.
   - Conserva intacto el folio original (`DocumentoTributario` nunca se borra ni sobrescribe).
   - La NC referencia el folio de la factura agrupada original (`original = factura`) y registra `motivo`, `usuario` y rol activo en `Bitacora`.
2. **Anulación parcial o corrección de monto (Nota de Crédito tipo 61 parcial o Nota de Débito tipo 56):**
   - Ajusta diferencias de precio o devoluciones parciales vinculadas a uno o más despachos de la factura agrupada sin liberar necesariamente todos los despachos.
3. **Reemisión tras anulación total:**
   - Solo permitida cuando existe una Nota de Crédito en estado `EMITIDO` por el **100 %** del total de la factura agrupada original (sin saldo pendiente).
   - Permite volver a seleccionar los despachos liberados en el mes correspondiente para emitir una nueva factura agrupada con nueva clave de idempotencia.

## 2. Límites técnicos detectados en el modelo actual (`apps/facturacion/models.py`)

Antes de construir la historia posterior se deben migrar de forma reversible dos restricciones:

1. **`CheckConstraint` `dte_despacho_o_periodo_valido` en `DocumentoTributario`:**
   - Hoy exige `tipo=TipoDocumento.FACTURA` y `original__isnull=True` cuando `despacho__isnull=True`.
   - Para soportar NC (61) y ND (56) sobre facturas agrupadas (`despacho__isnull=True`), debe admitir `tipo__in=(CREDITO, DEBITO)` cuando `original__isnull=False` y `cliente__isnull=False` (heredando `periodo` de `original`).
2. **`UniqueConstraint` `despacho_base_facturado_una_vez` en `DocumentoDespacho`:**
   - Hoy impide que un mismo `despacho` tenga más de una fila con `es_base=True`.
   - Para permitir reemisión controlada tras una NC total emitida sin perder el historial del vínculo original, se requiere agregar un estado o campo booleano `vigente` (p. ej. `UniqueConstraint(fields=["despacho"], condition=Q(es_base=True, vigente=True))`) que se marque `vigente=False` únicamente dentro de la transacción que confirma la NC total emitida.

## 3. Criterios de validación exigidos para la historia posterior

- Nunca borrar ni editar `DocumentoTributario` ni `DocumentoDespacho` previos.
- Verificar concurrencia en PostgreSQL (dos intentos simultáneos de NC total o reemisión sobre el mismo despacho).
- Actualizar `resumen_mensual`, `apps/bi/carga.py` y el portal mayorista para reflejar las notas vinculadas a facturas agrupadas y cuadrar `$0` en conciliación.

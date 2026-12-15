import { leerJsonScript, pedirJson, type Respuesta } from "../comun/api";
import { z } from "../comun/zod";

// Datos iniciales que ventas/detalle.html entrega con {{ datos_evaluador|json_script:"datos-evaluador" }}.
// Solo identifican el pedido y la ruta del cálculo: la isla nunca decide fechas, stock ni montos.
export const esquemaDatosEvaluador = z.object({
  numero: z.number().int().positive(),
  url: z.string().startsWith("/"),
  csrf: z.string().min(1),
});

export type DatosEvaluador = z.infer<typeof esquemaDatosEvaluador>;

// Lee y valida el JSON del <script type="application/json">. Si falta o no es válido devuelve
// null: la isla no se monta y la página sigue funcionando con el formulario del servidor.
export function leerDatosIniciales(
  id: string,
  documento: Document = document,
): DatosEvaluador | null {
  return leerJsonScript(id, esquemaDatosEvaluador, documento);
}

const fechaIso = z.iso.date();
const pesos = z.number().int();

// Respuesta de POST /api/v1/pedidos/<numero>/evaluacion/ (apps/ventas/api_evaluacion.py).
// El margen y el cupo llegan en null para quien no puede ver costos.
export const esquemaEvaluacion = z.object({
  numero: z.number().int(),
  fecha_entrega: fechaIso,
  fecha_solicitada: fechaIso.nullable(),
  fecha_sugerida: fechaIso.nullable(),
  holgura_dias: z.number().int().nullable(),
  limitante: z.object({ codigo: z.string(), explicacion: z.string() }),
  faltantes: z.array(
    z.object({
      codigo: z.string(),
      nombre: z.string(),
      unidad: z.string(),
      faltante: z.string(),
      a_comprar: z.number().int(),
    }),
  ),
  alternativas: z.array(
    z.object({
      proveedor: z.string(),
      material: z.string(),
      cantidad: z.string(),
      fecha: fechaIso,
      dias_antes: z.number().int(),
      costo_neto: pesos.optional(),
    }),
  ),
  entrega_parcial: z.object({ correas: z.number().int(), total: z.number().int() }).nullable(),
  margen: z
    .object({
      ingreso_neto: pesos,
      costo_material: pesos.nullable(),
      margen: pesos.nullable(),
    })
    .nullable(),
  credito: z
    .object({ cupo: pesos, comprometido: pesos, pedido: pesos, excede: z.boolean() })
    .nullable(),
});

export type Evaluacion = z.infer<typeof esquemaEvaluacion>;

export type ResultadoConsulta = Respuesta<Evaluacion>;

const MENSAJE_GENERICO = "No se pudo calcular la evaluación. Intenta de nuevo en unos segundos.";
const MENSAJE_RECARGAR = "La página quedó desactualizada. Recárgala para volver a calcular.";

// Pide el cálculo al servidor. Nunca lanza: devuelve el mensaje del servidor o uno genérico.
export async function consultarEvaluacion(
  datos: DatosEvaluador,
  pedir: typeof fetch = fetch,
): Promise<ResultadoConsulta> {
  return pedirJson(
    datos.url,
    esquemaEvaluacion,
    { generico: MENSAJE_GENERICO, recargar: MENSAJE_RECARGAR },
    { metodo: "POST", csrf: datos.csrf },
    pedir,
  );
}

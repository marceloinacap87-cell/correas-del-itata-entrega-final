import { pedirJson, type Respuesta } from "../comun/api";
import { z } from "../comun/zod";

// Datos iniciales que ventas/detalle.html deja en los atributos data-* del div#isla-simulador.
// Solo identifican el pedido y la ruta del cálculo: la isla nunca decide fechas ni prioridades.
export const esquemaDatosSimulador = z.object({
  numero: z.coerce.number().int().positive(),
  url: z.string().startsWith("/"),
  csrf: z.string().min(1),
});

export type DatosSimulador = z.infer<typeof esquemaDatosSimulador>;

// Lee y valida los atributos del contenedor. Si falta alguno devuelve null: la isla no se monta
// y queda el enlace a la página de simulación del servidor.
export function leerDatosIniciales(contenedor: HTMLElement): DatosSimulador | null {
  const { numero, url, csrf } = contenedor.dataset;
  if (!numero || !/^\d+$/.test(numero)) {
    return null;
  }
  const resultado = esquemaDatosSimulador.safeParse({ numero, url, csrf });
  return resultado.success ? resultado.data : null;
}

const fechaIso = z.iso.date();

// Respuesta de POST /api/v1/simulaciones/ (apps/ventas/api_simulacion.py). El resumen lo
// calcula el servidor: la isla no cuenta atrasos por su cuenta.
export const esquemaSimulacion = z.object({
  numero: z.number().int(),
  afectados: z.array(
    z.object({
      numero: z.number().int(),
      url: z.string().startsWith("/"),
      simulado: z.boolean(),
      fecha_base: fechaIso,
      fecha_urgente: fechaIso,
      cambio_dias: z.number().int(),
      fuera_de_fecha: z.boolean(),
    }),
  ),
  resumen: z.object({
    atrasados: z.number().int().nonnegative(),
    fuera_de_fecha: z.number().int().nonnegative(),
    adelanto_dias: z.number().int(),
  }),
});

export type Simulacion = z.infer<typeof esquemaSimulacion>;

export type ResultadoSimulacion = Respuesta<Simulacion>;

const MENSAJE_GENERICO = "No se pudo simular la urgencia. Intenta de nuevo en unos segundos.";
const MENSAJE_RECARGAR = "La página quedó desactualizada. Recárgala para volver a simular.";

// Pide la simulación al servidor. Nunca lanza: devuelve el mensaje del servidor o uno genérico.
export async function consultarSimulacion(
  datos: DatosSimulador,
  pedir: typeof fetch = fetch,
): Promise<ResultadoSimulacion> {
  return pedirJson(
    datos.url,
    esquemaSimulacion,
    { generico: MENSAJE_GENERICO, recargar: MENSAJE_RECARGAR },
    { metodo: "POST", csrf: datos.csrf, cuerpo: { numero: datos.numero } },
    pedir,
  );
}

import { pedirJson, type Respuesta } from "../comun/api";
import { z } from "../comun/zod";

// planificacion/gantt.html entrega la ruta de la API en data-url del div#isla-gantt.
export function leerUrl(contenedor: HTMLElement): string | null {
  const url = contenedor.dataset.url;
  return url && url.startsWith("/") && !url.startsWith("//") ? url : null;
}

const fechaIso = z.iso.date();
// El motor programa en hora local de Santiago, sin zona: "2026-11-11T08:00:00".
const fechaHoraLocal = z.iso.datetime({ local: true });
export const esquemaEstado = z.enum(["en_plazo", "en_riesgo", "atrasado"]);
const esquemaEstacion = z.object({ nombre: z.string(), en_curso: z.boolean() }).nullable();

// Respuesta de GET /api/v1/programacion/ (apps/planificacion/api_programacion.py). El estado de
// cada pedido, su atraso y el resumen los calcula el servidor.
export const esquemaProgramacion = z.object({
  hoy: fechaIso,
  error: z.string(),
  limitado: z.boolean(),
  estaciones: z.array(
    z.object({
      nombre: z.string(),
      por_iniciar: z.number().int(),
      en_curso: z.number().int(),
      terminadas: z.number().int(),
    }),
  ),
  pedidos: z.array(
    z.object({
      numero: z.number().int(),
      url: z.string().startsWith("/"),
      inicio: fechaIso,
      entrega: fechaIso,
      fecha_comprometida: fechaIso.nullable(),
      dias_atraso: z.number().int().nonnegative(),
      estado: esquemaEstado,
      estacion: esquemaEstacion,
      correas: z.number().int(),
    }),
  ),
  barras: z.array(
    z.object({
      id: z.string(),
      pedido: z.number().int(),
      lote: z.number().int().positive(),
      lotes: z.number().int().positive(),
      producto: z.string(),
      cantidad: z.number().int(),
      inicio: fechaHoraLocal,
      entrega: fechaIso,
      estado: esquemaEstado,
      estacion: esquemaEstacion,
    }),
  ),
  atrasados: z.array(
    z.object({
      numero: z.number().int(),
      url: z.string().startsWith("/"),
      fecha_comprometida: fechaIso,
    }),
  ),
  resumen: z.object({
    pedidos: z.number().int(),
    en_riesgo: z.number().int(),
    atrasados: z.number().int(),
  }),
});

export type Programacion = z.infer<typeof esquemaProgramacion>;
export type Barra = Programacion["barras"][number];
export type EstadoPedido = z.infer<typeof esquemaEstado>;

export type ResultadoProgramacion = Respuesta<Programacion>;

const MENSAJE_GENERICO = "No se pudo cargar la programación. Intenta de nuevo en unos segundos.";

// Pide la programación al servidor. Nunca lanza: devuelve el mensaje del servidor o uno genérico.
export async function consultarProgramacion(
  url: string,
  pedir: typeof fetch = fetch,
): Promise<ResultadoProgramacion> {
  // Sin mensaje de recarga: es un GET y no lleva token CSRF.
  return pedirJson(url, esquemaProgramacion, { generico: MENSAJE_GENERICO }, {}, pedir);
}

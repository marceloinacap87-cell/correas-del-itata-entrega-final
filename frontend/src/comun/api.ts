import { z } from "./zod";

// Resultado de una consulta a la API: nunca lanza, para que la isla solo decida qué mostrar.
export type Respuesta<T> = { ok: true; datos: T } | { ok: false; mensaje: string };

export type MensajesConsulta = {
  // Se muestra si el servidor responde sin detalle o con un cuerpo que no calza con el esquema.
  generico: string;
  // Se muestra ante un 403 sin detalle (rechazo CSRF de Django): reintentar no sirve, hay que
  // recargar la página. Si no se indica, se usa el genérico.
  recargar?: string;
};

export const MENSAJE_SIN_CONEXION =
  "Sin conexión con el servidor. Revisa la red e intenta de nuevo.";

const esquemaDetalle = z.object({ detalle: z.string() });

type OpcionesConsulta = {
  metodo?: "GET" | "POST";
  csrf?: string;
  cuerpo?: unknown;
};

// Pide JSON a la API del mismo origen y lo valida con el esquema. Los mensajes de error del
// servidor llegan en {"detalle": "..."} y se muestran tal cual.
export async function pedirJson<T>(
  url: string,
  esquema: z.ZodType<T>,
  mensajes: MensajesConsulta,
  opciones: OpcionesConsulta = {},
  pedir: typeof fetch = fetch,
): Promise<Respuesta<T>> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (opciones.cuerpo !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  if (opciones.csrf) {
    headers["X-CSRFToken"] = opciones.csrf;
  }
  const init: RequestInit = { credentials: "same-origin", headers };
  if (opciones.metodo) {
    init.method = opciones.metodo;
  }
  if (opciones.cuerpo !== undefined) {
    init.body = JSON.stringify(opciones.cuerpo);
  }

  let respuesta: Response;
  try {
    respuesta = await pedir(url, init);
  } catch {
    return { ok: false, mensaje: MENSAJE_SIN_CONEXION };
  }
  let cuerpo: unknown = null;
  try {
    cuerpo = await respuesta.json();
  } catch {
    cuerpo = null;
  }
  if (!respuesta.ok) {
    const detalle = esquemaDetalle.safeParse(cuerpo);
    if (detalle.success) {
      return { ok: false, mensaje: detalle.data.detalle };
    }
    const recargar = respuesta.status === 403 && mensajes.recargar;
    return { ok: false, mensaje: recargar || mensajes.generico };
  }
  const datos = esquema.safeParse(cuerpo);
  return datos.success
    ? { ok: true, datos: datos.data }
    : { ok: false, mensaje: mensajes.generico };
}

// Lee y valida el JSON de un <script type="application/json"> (json_script de Django). Si falta
// o no es válido devuelve null, y la página sigue con lo que entrega el servidor.
export function leerJsonScript<T>(
  id: string,
  esquema: z.ZodType<T>,
  documento: Document = document,
): T | null {
  const nodo = documento.getElementById(id);
  if (!nodo?.textContent) {
    return null;
  }
  try {
    const resultado = esquema.safeParse(JSON.parse(nodo.textContent));
    return resultado.success ? resultado.data : null;
  } catch {
    return null;
  }
}

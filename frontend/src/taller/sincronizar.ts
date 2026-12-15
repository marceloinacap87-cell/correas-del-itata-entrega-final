import { cerrarSesionLocal, colaUsuario, db } from "./datos";
import type { EnCola, LoteLocal, SesionTaller } from "./datos";

interface FotoTaller {
  usuario: number;
  vence: string;
  csrf: string;
  lotes: LoteLocal[];
}

interface RespuestaEvento {
  clave: string;
  estado: "aplicado" | "duplicado" | "conflicto";
  detalle?: string;
}

const lotesApi = "/api/taller/lotes/";
const sincronizarApi = "/api/taller/sincronizar/";

async function foto(): Promise<FotoTaller | undefined> {
  const respuesta = await fetch(lotesApi, { cache: "no-store", signal: AbortSignal.timeout(8000) });
  if (respuesta.status === 401 || respuesta.status === 403) {
    await cerrarSesionLocal();
    return undefined;
  }
  if (!respuesta.ok) throw new Error("No se pudo consultar Taller.");
  return (await respuesta.json()) as FotoTaller;
}

async function guardarFoto(
  actual: FotoTaller, cola: EnCola[] = [], confirmaciones = new Map<string, RespuestaEvento>(),
) {
  const sesion: SesionTaller = { id: "actual", usuario: actual.usuario, vence: actual.vence };
  await db.transaction("rw", db.sesion, db.lotes, db.cola, async () => {
    await db.lotes.clear();
    await db.lotes.bulkPut(actual.lotes);
    for (const fila of cola) {
      const resultado = confirmaciones.get(fila.evento.clave);
      if (resultado?.estado === "aplicado" || resultado?.estado === "duplicado") {
        await db.cola.delete(fila.id);
      } else if (resultado?.estado === "conflicto") {
        await db.cola.update(fila.id, { conflicto: resultado.detalle || "Registro rechazado." });
      }
    }
    await db.sesion.put(sesion);
  });
}

export async function sincronizar(): Promise<boolean> {
  const actual = await foto();
  if (!actual) return false;
  const anterior = await db.sesion.get("actual");
  if (anterior && anterior.usuario !== actual.usuario) await cerrarSesionLocal();
  const cola = (await colaUsuario(actual.usuario)).filter((fila) => !fila.conflicto);
  const confirmaciones = new Map<string, RespuestaEvento>();
  for (let inicio = 0; inicio < cola.length; inicio += 50) {
    const grupo = cola.slice(inicio, inicio + 50);
    const respuesta = await fetch(sincronizarApi, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": actual.csrf },
      body: JSON.stringify({ usuario: actual.usuario, eventos: grupo.map((fila) => fila.evento) }),
      signal: AbortSignal.timeout(10000),
    });
    if (respuesta.status === 401 || respuesta.status === 403) {
      await cerrarSesionLocal();
      return false;
    }
    if (!respuesta.ok) throw new Error("No se pudo sincronizar la cola.");
    const { resultados } = (await respuesta.json()) as { resultados: RespuestaEvento[] };
    for (const resultado of resultados) confirmaciones.set(resultado.clave, resultado);
    if (grupo.some((fila) => !confirmaciones.has(fila.evento.clave))) {
      throw new Error("El servidor devolvió una confirmación incompleta.");
    }
  }
  if (cola.length) {
    const actualizada = await foto();
    if (!actualizada) return false;
    if (actualizada.usuario !== actual.usuario) {
      await cerrarSesionLocal();
      return false;
    }
    await guardarFoto(actualizada, cola, confirmaciones);
  } else {
    await guardarFoto(actual);
  }
  return true;
}

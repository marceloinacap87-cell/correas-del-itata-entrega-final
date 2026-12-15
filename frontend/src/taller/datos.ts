import Dexie from "dexie";
import type { EntityTable } from "dexie";

export interface EstacionLocal {
  id: number;
  nombre: string;
  por_iniciar: number;
  en_curso: number;
  terminadas: number;
  /** Primera estación activa: recibe las correas descartadas para volver a cortarlas. */
  primera?: boolean;
  /** Estación de corte: un descarte allí exige la merma medida. */
  corte?: boolean;
}

export interface LoteLocal {
  codigo: string;
  nombre: string;
  cantidad: number;
  estaciones: EstacionLocal[];
  materiales: { id: number; nombre: string; unidad: string }[];
}

export interface SesionTaller {
  id: "actual";
  usuario: number;
  vence: string;
}

export interface Evento {
  clave: string;
  codigo: string;
  estacion: number;
  cantidad: number;
  tipo: "inicio" | "termino" | "defecto";
  ts_dispositivo: string;
  causa?: string;
  resolucion?: string;
  material?: number;
  merma?: string;
}

export interface EnCola {
  id: number;
  usuario: number;
  evento: Evento;
  conflicto?: string;
}

export const db = new Dexie("correas-taller") as Dexie & {
  sesion: EntityTable<SesionTaller, "id">;
  lotes: EntityTable<LoteLocal, "codigo">;
  cola: EntityTable<EnCola, "id">;
};

db.version(1).stores({ sesion: "id", lotes: "codigo", cola: "++id,usuario" });

export function colaUsuario(usuario: number): Promise<EnCola[]> {
  return db.cola.where("usuario").equals(usuario).sortBy("id");
}

export async function cerrarSesionLocal() {
  await db.transaction("rw", db.sesion, db.lotes, async () => {
    await db.sesion.clear();
    await db.lotes.clear();
  });
}

export async function sesionVigente(): Promise<SesionTaller | undefined> {
  const sesion = await db.sesion.get("actual");
  if (sesion && Date.parse(sesion.vence) <= Date.now()) {
    await cerrarSesionLocal();
    return undefined;
  }
  return sesion;
}

export function proyectarEstaciones(lote: LoteLocal, cola: EnCola[]): EstacionLocal[] {
  const estaciones = lote.estaciones.map((estacion) => ({ ...estacion }));
  for (const { evento, conflicto } of cola) {
    if (conflicto || evento.codigo !== lote.codigo) continue;
    const estacion = estaciones.find((fila) => fila.id === evento.estacion);
    if (!estacion) continue;
    if (evento.tipo === "inicio") {
      estacion.en_curso += evento.cantidad;
      estacion.por_iniciar = Math.max(0, estacion.por_iniciar - evento.cantidad);
    } else if (evento.tipo === "termino") {
      estacion.en_curso = Math.max(0, estacion.en_curso - evento.cantidad);
      estacion.terminadas += evento.cantidad;
    } else if (evento.resolucion === "descartar") {
      estacion.en_curso = Math.max(0, estacion.en_curso - evento.cantidad);
      // La correa descartada se repone: vuelve a quedar por cortar en la primera estación,
      // si este operario la tiene asignada (el servidor confirma al sincronizar).
      const primera = estaciones.find((fila) => fila.primera);
      if (primera) primera.por_iniciar += evento.cantidad;
    }
  }
  return estaciones;
}

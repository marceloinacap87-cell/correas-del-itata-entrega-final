// Pruebas de la cola local de Taller (HU-41, HU-42, CA-06 y CA-07). IndexedDB se simula con
// fake-indexeddb y fetch con un doble que imita la API del servidor, sin red real.
import "fake-indexeddb/auto";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { colaUsuario, db, proyectarEstaciones, sesionVigente } from "../datos";
import type { EnCola, Evento, LoteLocal } from "../datos";
import { sincronizar } from "../sincronizar";

const USUARIO = 7;
const LOTE: LoteLocal = {
  codigo: "11111111-1111-4111-8111-111111111111",
  nombre: "OT 1 · Lote 1",
  cantidad: 30,
  estaciones: [{ id: 1, nombre: "Corte", por_iniciar: 30, en_curso: 0, terminadas: 0 }],
  materiales: [],
};

function evento(clave: string, campos: Partial<Evento> = {}): Evento {
  return {
    clave,
    codigo: LOTE.codigo,
    estacion: 1,
    cantidad: 1,
    tipo: "inicio",
    ts_dispositivo: "2026-11-10T13:00:00Z",
    ...campos,
  };
}

function foto(usuario = USUARIO) {
  return {
    usuario,
    vence: new Date(Date.now() + 3_600_000).toISOString(),
    csrf: "csrf-prueba",
    lotes: [LOTE],
  };
}

function json(cuerpo: unknown, status = 200) {
  return new Response(JSON.stringify(cuerpo), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

beforeEach(async () => {
  await db.delete();
  await db.open();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("proyectarEstaciones", () => {
  it("aplica inicio, término y descarte pendientes sin bajar de cero", () => {
    const cola: EnCola[] = [
      { id: 1, usuario: USUARIO, evento: evento("a", { cantidad: 10 }) },
      { id: 2, usuario: USUARIO, evento: evento("b", { tipo: "termino", cantidad: 4 }) },
      {
        id: 3,
        usuario: USUARIO,
        evento: evento("c", { tipo: "defecto", cantidad: 2, resolucion: "descartar" }),
      },
      { id: 4, usuario: USUARIO, evento: evento("d", { tipo: "defecto", resolucion: "reparar" }) },
      { id: 5, usuario: USUARIO, evento: evento("e", { cantidad: 99 }), conflicto: "Rechazado" },
      { id: 6, usuario: USUARIO, evento: evento("f", { codigo: "otro-lote", cantidad: 5 }) },
      { id: 7, usuario: USUARIO, evento: evento("g", { estacion: 99 }) },
      { id: 8, usuario: USUARIO, evento: evento("h", { tipo: "termino", cantidad: 50 }) },
    ];
    const [corte] = proyectarEstaciones(LOTE, cola);
    expect(corte).toMatchObject({ por_iniciar: 20, en_curso: 0, terminadas: 54 });
    expect(LOTE.estaciones[0]?.por_iniciar).toBe(30);
  });

  it("un descarte en otra estación vuelve a quedar por iniciar en la primera", () => {
    const lote: LoteLocal = {
      ...LOTE,
      estaciones: [
        { id: 1, nombre: "Corte", por_iniciar: 0, en_curso: 0, terminadas: 30, primera: true },
        { id: 2, nombre: "Costura", por_iniciar: 0, en_curso: 30, terminadas: 0 },
      ],
    };
    const cola: EnCola[] = [
      {
        id: 1,
        usuario: USUARIO,
        evento: evento("a", { estacion: 2, tipo: "defecto", cantidad: 3, resolucion: "descartar" }),
      },
    ];
    const [corte, costura] = proyectarEstaciones(lote, cola);
    expect(corte).toMatchObject({ por_iniciar: 3, terminadas: 30 });
    expect(costura).toMatchObject({ en_curso: 27 });
  });
});

describe("sesionVigente", () => {
  it("retira los lotes locales cuando la sesión venció", async () => {
    await db.sesion.put({ id: "actual", usuario: USUARIO, vence: "2000-01-01T00:00:00Z" });
    await db.lotes.put(LOTE);
    expect(await sesionVigente()).toBeUndefined();
    expect(await db.lotes.count()).toBe(0);
  });
});

describe("sincronizar", () => {
  it("envía la cola en grupos de 50, borra lo confirmado y marca los conflictos", async () => {
    for (let i = 0; i < 60; i++) {
      await db.cola.add({ usuario: USUARIO, evento: evento(`clave-${i}`) } as EnCola);
    }
    await db.cola.add({ usuario: 99, evento: evento("ajena") } as EnCola);
    const envios: string[][] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, opciones?: RequestInit) => {
        if (url.endsWith("/lotes/")) return json(foto());
        const cuerpo = JSON.parse(String(opciones?.body)) as { eventos: Evento[] };
        envios.push(cuerpo.eventos.map((e) => e.clave));
        expect((opciones?.headers as Record<string, string>)["X-CSRFToken"]).toBe("csrf-prueba");
        return json({
          resultados: cuerpo.eventos.map((e) => ({
            clave: e.clave,
            estado: e.clave === "clave-3" ? "conflicto" : "aplicado",
            detalle: e.clave === "clave-3" ? "Cantidad no disponible." : undefined,
          })),
        });
      }),
    );
    expect(await sincronizar()).toBe(true);
    expect(envios.map((grupo) => grupo.length)).toEqual([50, 10]);
    expect(envios.flat()).not.toContain("ajena");
    const restante = await colaUsuario(USUARIO);
    expect(restante).toHaveLength(1);
    expect(restante[0]).toMatchObject({ conflicto: "Cantidad no disponible." });
    expect(await colaUsuario(99)).toHaveLength(1);
    expect(await db.lotes.count()).toBe(1);

    // Un conflicto no se reenvía en la sincronización siguiente.
    envios.length = 0;
    expect(await sincronizar()).toBe(true);
    expect(envios).toEqual([]);
  });

  it("una sesión revocada retira los lotes y conserva la cola", async () => {
    await db.sesion.put({ id: "actual", usuario: USUARIO, vence: foto().vence });
    await db.lotes.put(LOTE);
    await db.cola.add({ usuario: USUARIO, evento: evento("pendiente") } as EnCola);
    vi.stubGlobal("fetch", vi.fn(async () => json({ detalle: "Inicia sesión" }, 401)));
    expect(await sincronizar()).toBe(false);
    expect(await db.lotes.count()).toBe(0);
    expect(await db.sesion.count()).toBe(0);
    expect(await colaUsuario(USUARIO)).toHaveLength(1);
  });

  it("una confirmación incompleta no borra nada de la cola", async () => {
    await db.cola.add({ usuario: USUARIO, evento: evento("x") } as EnCola);
    await db.cola.add({ usuario: USUARIO, evento: evento("y") } as EnCola);
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) =>
        url.endsWith("/lotes/")
          ? json(foto())
          : json({ resultados: [{ clave: "x", estado: "aplicado" }] }),
      ),
    );
    await expect(sincronizar()).rejects.toThrow("incompleta");
    expect(await colaUsuario(USUARIO)).toHaveLength(2);
  });

  it("un error del servidor conserva la cola para reintentar con las mismas claves", async () => {
    await db.cola.add({ usuario: USUARIO, evento: evento("z") } as EnCola);
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => (url.endsWith("/lotes/") ? json(foto()) : json({}, 500))),
    );
    await expect(sincronizar()).rejects.toThrow("No se pudo sincronizar");
    const [fila] = await colaUsuario(USUARIO);
    expect(fila?.evento.clave).toBe("z");
    expect(fila?.conflicto).toBeUndefined();
  });
});

// Pruebas de la isla del Gantt: montaje, carga desde la API, tablas equivalentes, escala,
// tareas y detalle de frappe-gantt (simulado: jsdom no mide SVG), y errores.
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Root } from "react-dom/client";
import type { ContextoPopup, OpcionesGantt, TareaGantt } from "frappe-gantt";
import { consultarProgramacion, leerUrl, type Programacion } from "../datos";
import { formatearFechaHora, rellenarPopup, tareasGantt, textoEstacion } from "../formato";
import { montarGantt } from "../montar";

const creados: { tareas: TareaGantt[]; opciones: OpcionesGantt }[] = [];

vi.mock("frappe-gantt", () => ({
  default: class {
    config = { view_mode: null, ignored_positions: [1] };
    constructor(elemento: HTMLElement, tareas: TareaGantt[], opciones: OpcionesGantt) {
      creados.push({ tareas, opciones });
      elemento.innerHTML = '<svg class="gantt"></svg>';
    }
    change_view_mode() {}
    protected highlight_current() {}
  },
}));

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let raiz: Root | null = null;

beforeEach(() => {
  creados.length = 0;
});

afterEach(() => {
  act(() => raiz?.unmount());
  raiz = null;
  document.body.innerHTML = "";
});

const URL_API = "/api/v1/programacion/";

const PROGRAMACION: Programacion = {
  hoy: "2026-11-10",
  error: "",
  limitado: false,
  estaciones: [
    { nombre: "Corte", por_iniciar: 40, en_curso: 0, terminadas: 10 },
    { nombre: "Virado", por_iniciar: 8, en_curso: 2, terminadas: 0 },
  ],
  pedidos: [
    {
      numero: 3,
      url: "/pedidos/3/",
      inicio: "2026-11-11",
      entrega: "2026-11-13",
      fecha_comprometida: "2026-11-09",
      dias_atraso: 4,
      estado: "atrasado",
      estacion: { nombre: "Virado", en_curso: true },
      correas: 50,
    },
    {
      numero: 4,
      url: "/pedidos/4/",
      inicio: "2026-11-12",
      entrega: "2026-11-18",
      fecha_comprometida: "2026-11-20",
      dias_atraso: 0,
      estado: "en_plazo",
      estacion: null,
      correas: 40,
    },
  ],
  barras: [
    {
      id: "pedido-3-lote-1",
      pedido: 3,
      lote: 1,
      lotes: 1,
      producto: "C4-F",
      cantidad: 50,
      inicio: "2026-11-11T08:00:00",
      entrega: "2026-11-13",
      estado: "atrasado",
      estacion: { nombre: "Virado", en_curso: true },
    },
    {
      id: "pedido-4-lote-1",
      pedido: 4,
      lote: 1,
      lotes: 2,
      producto: "C4-L",
      cantidad: 25,
      inicio: "2026-11-12T09:30:00",
      entrega: "2026-11-17",
      estado: "en_plazo",
      estacion: null,
    },
    {
      id: "pedido-4-lote-2",
      pedido: 4,
      lote: 2,
      lotes: 2,
      producto: "C4-L",
      cantidad: 15,
      inicio: "2026-11-13T08:00:00",
      entrega: "2026-11-18",
      estado: "en_plazo",
      estacion: null,
    },
  ],
  atrasados: [{ numero: 3, url: "/pedidos/3/", fecha_comprometida: "2026-11-09" }],
  resumen: { pedidos: 2, en_riesgo: 0, atrasados: 1 },
};

function prepararPagina(url = URL_API) {
  document.body.innerHTML = `<div id="isla-gantt" data-url="${url}"><h2>Carga por estación</h2></div>`;
}

function respuesta(cuerpo: unknown, status = 200): Response {
  return new Response(JSON.stringify(cuerpo), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

async function montarYCargar(pedir: typeof fetch) {
  prepararPagina();
  await act(async () => {
    raiz = montarGantt(document, pedir);
    await Promise.resolve();
  });
  return document.getElementById("isla-gantt");
}

describe("isla del Gantt", () => {
  it("no monta sin contenedor o sin una ruta propia", () => {
    document.body.innerHTML = "<main></main>";
    expect(montarGantt()).toBeNull();
    prepararPagina("https://otro.test/api");
    expect(montarGantt()).toBeNull();
    prepararPagina("//otro.test/api");
    expect(montarGantt()).toBeNull();
    expect(document.querySelector("h2")?.textContent).toBe("Carga por estación");
    prepararPagina();
    const contenedor = document.getElementById("isla-gantt");
    expect(contenedor && leerUrl(contenedor)).toBe(URL_API);
  });

  it("carga la programación al montar y muestra resumen y tablas equivalentes", async () => {
    const pedir = vi.fn(async () => respuesta(PROGRAMACION));
    const isla = await montarYCargar(pedir as unknown as typeof fetch);
    expect(pedir).toHaveBeenCalledWith(
      URL_API,
      expect.objectContaining({ credentials: "same-origin" }),
    );
    expect(isla?.querySelector('[role="status"]')?.textContent).toContain(
      "2 pedidos, 0 en riesgo y 1 atrasados",
    );
    const filas = [...(isla?.querySelectorAll("table")[0]?.querySelectorAll("tbody tr") ?? [])];
    expect(filas).toHaveLength(2);
    const [atrasado, enPlazo] = filas;
    expect(atrasado?.querySelector(".estado-peligro")?.textContent).toBe("Atrasado · 4 días tarde");
    expect(atrasado?.textContent).toContain("13-11-2026");
    expect(atrasado?.textContent).toContain("En curso en Virado");
    expect(atrasado?.textContent).toContain("C4-F: 50 correas");
    expect(enPlazo?.querySelector(".estado-ok")?.textContent).toBe("En plazo");
    expect(enPlazo?.textContent).toContain("Sin avances registrados");
    expect(enPlazo?.querySelectorAll("li")).toHaveLength(2);
    const carga = isla?.querySelectorAll("table")[1];
    expect(carga?.textContent).toContain("Virado");
    expect(isla?.textContent).toContain("comprometido para el 09-11-2026");
    // El gráfico queda oculto para lectores de pantalla: la tabla es su equivalente.
    expect(isla?.querySelector(".isla-gantt")?.getAttribute("aria-hidden")).toBe("true");
  });

  it("dibuja con frappe-gantt de solo lectura y cambia de escala", async () => {
    await montarYCargar((async () => respuesta(PROGRAMACION)) as typeof fetch);
    expect(creados.at(-1)?.opciones).toMatchObject({
      view_mode: "Day",
      language: "es",
      readonly: true,
      holidays: null,
    });
    expect(creados.at(-1)?.tareas).toHaveLength(3);
    const semana = [...document.querySelectorAll("button")].find((b) => b.textContent === "Semana");
    expect(semana?.getAttribute("aria-pressed")).toBe("false");
    act(() => semana?.click());
    expect(semana?.getAttribute("aria-pressed")).toBe("true");
    expect(creados.at(-1)?.opciones.view_mode).toBe("Week");
  });

  it("convierte las barras en tareas con su estado y sin HTML", () => {
    const [primera, segunda] = tareasGantt([
      { ...PROGRAMACION.barras[0]!, producto: "<b>X</b>" },
      PROGRAMACION.barras[1]!,
    ]);
    expect(primera).toEqual({
      id: "pedido-3-lote-1",
      name: "N° 3 · &lt;b&gt;X&lt;/b&gt; 1/1 · Atrasado",
      start: "2026-11-11 08:00",
      end: "2026-11-13",
      progress: 0,
      custom_class: "barra-atrasado",
    });
    expect(segunda?.name).toBe("N° 4 · C4-L 1/2");
    expect(segunda?.custom_class).toBe("barra-en_plazo");
  });

  it("arma el detalle de la barra con textContent", () => {
    const [titulo, subtitulo, detalle] = [0, 1, 2].map(() => document.createElement("div"));
    const contexto = {
      task: { id: "pedido-3-lote-1" },
      get_title: () => titulo,
      get_subtitle: () => subtitulo,
      get_details: () => detalle,
    } as unknown as ContextoPopup;
    const porId = new Map(PROGRAMACION.barras.map((barra) => [barra.id, barra]));
    expect(rellenarPopup(contexto, porId)).toBeUndefined();
    expect(titulo?.textContent).toBe("Pedido 3 · Atrasado");
    expect(subtitulo?.textContent).toBe("Lote 1 de 1 · C4-F · 50 correas");
    expect(detalle?.textContent).toBe(
      "En curso en Virado\nCorte desde 11-11-2026 08:00\nEntrega estimada 13-11-2026",
    );
    const otro = { ...contexto, task: { id: "no-existe" } } as unknown as ContextoPopup;
    expect(rellenarPopup(otro, porId)).toBe(false);
  });

  it("muestra el aviso del servidor y la cola vacía", async () => {
    const vacia = {
      ...PROGRAMACION,
      error: "Completa los tiempos estándar para programar la cola.",
      pedidos: [],
      barras: [],
      atrasados: [],
      resumen: { pedidos: 0, en_riesgo: 0, atrasados: 0 },
    };
    const isla = await montarYCargar((async () => respuesta(vacia)) as typeof fetch);
    expect(isla?.textContent).toContain("Completa los tiempos estándar");
    expect(isla?.textContent).toContain("Sin programación para mostrar.");
    expect(isla?.querySelector(".isla-gantt")).toBeNull();
    expect(creados).toHaveLength(0);
  });

  it("muestra el error al actualizar y conserva la programación anterior", async () => {
    // StrictMode ejecuta el efecto de carga dos veces al montar: la respuesta va por llamada.
    const pedir = vi.fn(async () => respuesta(PROGRAMACION));
    const isla = await montarYCargar(pedir as unknown as typeof fetch);
    pedir.mockImplementation(async () =>
      respuesta({ detalle: "No tienes permiso para ver la programación del taller." }, 403),
    );
    const actualizar = [...document.querySelectorAll("button")].find(
      (b) => b.textContent === "Actualizar",
    );
    await act(async () => {
      actualizar?.click();
      await Promise.resolve();
    });
    expect(isla?.querySelector('[role="alert"]')?.textContent).toBe(
      "No tienes permiso para ver la programación del taller.",
    );
    expect(isla?.querySelectorAll("table")[0]?.querySelectorAll("tbody tr")).toHaveLength(2);
  });

  it("avisa sin conexión y ante una respuesta fuera de contrato", async () => {
    const sinRed = (async () => {
      throw new TypeError("Failed to fetch");
    }) as typeof fetch;
    expect(await consultarProgramacion(URL_API, sinRed)).toEqual({
      ok: false,
      mensaje: expect.stringContaining("Sin conexión"),
    });
    const rara = (async () => respuesta({ ...PROGRAMACION, barras: [{ id: 1 }] })) as typeof fetch;
    expect(await consultarProgramacion(URL_API, rara)).toEqual({
      ok: false,
      mensaje: expect.stringContaining("No se pudo cargar"),
    });
    const caida = (async () => new Response("<html>502</html>", { status: 502 })) as typeof fetch;
    expect((await consultarProgramacion(URL_API, caida)).ok).toBe(false);
  });
});

describe("formatos del Gantt", () => {
  it("formatea fecha y hora local y la estación", () => {
    expect(formatearFechaHora("2026-11-11T08:05:00")).toBe("11-11-2026 08:05");
    expect(textoEstacion({ nombre: "Corte", en_curso: false })).toBe("Por iniciar en Corte");
    expect(textoEstacion(null)).toBe("Sin avances registrados");
  });
});

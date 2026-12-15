// Pruebas de la isla del evaluador: montaje, datos iniciales, llamada al servidor con CSRF,
// resultado completo, roles sin costos y errores del servidor o de la red.
import { act } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Root } from "react-dom/client";
import { consultarEvaluacion, leerDatosIniciales, type Evaluacion } from "../datos";
import { formatearFecha, formatearPesos } from "../../comun/formato";
import { montarEvaluador } from "../montar";

// Necesario para que act() no avise en un entorno que no es Jest.
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let raiz: Root | null = null;

afterEach(() => {
  act(() => raiz?.unmount());
  raiz = null;
  document.body.innerHTML = "";
});

const DATOS = { numero: 9, url: "/api/v1/pedidos/9/evaluacion/", csrf: "token-csrf" };

const EVALUACION: Evaluacion = {
  numero: 9,
  fecha_entrega: "2026-11-27",
  fecha_solicitada: "2026-11-20",
  fecha_sugerida: null,
  holgura_dias: -7,
  limitante: { codigo: "material:CUE-CAF", explicacion: "Disponibilidad de material · CUE-CAF" },
  faltantes: [
    { codigo: "CUE-CAF", nombre: "Cuero café", unidad: "piel", faltante: "5.81", a_comprar: 6 },
  ],
  alternativas: [
    {
      proveedor: "Curtiembre Sur",
      material: "CUE-CAF",
      cantidad: "6",
      fecha: "2026-11-24",
      dias_antes: 3,
      costo_neto: 1_440_000,
    },
  ],
  entrega_parcial: { correas: 30, total: 50 },
  margen: { ingreso_neto: 500_000, costo_material: 180_000, margen: 320_000 },
  credito: { cupo: 8_900_000, comprometido: 8_500_000, pedido: 595_000, excede: true },
};

function prepararPagina(datos: unknown = DATOS) {
  document.body.innerHTML = `
    <div id="isla-evaluador"></div>
    <script type="application/json" id="datos-evaluador">${JSON.stringify(datos)}</script>
  `;
}

function respuesta(cuerpo: unknown, status = 200): Response {
  return new Response(JSON.stringify(cuerpo), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

async function montarYCalcular(pedir: typeof fetch) {
  prepararPagina();
  act(() => {
    raiz = montarEvaluador(document, pedir);
  });
  const boton = document.querySelector("button");
  expect(boton?.textContent).toBe("Calcular evaluación");
  await act(async () => {
    boton?.click();
    await Promise.resolve();
  });
  return document.getElementById("isla-evaluador");
}

describe("isla del evaluador", () => {
  it("no monta sin contenedor o sin datos válidos", () => {
    document.body.innerHTML = "<main></main>";
    expect(montarEvaluador()).toBeNull();
    prepararPagina({ numero: "9" });
    expect(montarEvaluador()).toBeNull();
  });

  it("lee los datos iniciales y rechaza JSON mal formado", () => {
    prepararPagina();
    expect(leerDatosIniciales("datos-evaluador")).toEqual(DATOS);
    document.body.innerHTML = `<script type="application/json" id="datos-evaluador">{no es json</script>`;
    expect(leerDatosIniciales("datos-evaluador")).toBeNull();
  });

  it("pide el cálculo por POST con el token CSRF y muestra el resultado", async () => {
    const pedir = vi.fn(async () => respuesta(EVALUACION));
    const isla = await montarYCalcular(pedir as unknown as typeof fetch);
    expect(pedir).toHaveBeenCalledWith(
      DATOS.url,
      expect.objectContaining({
        method: "POST",
        headers: expect.objectContaining({ "X-CSRFToken": "token-csrf" }),
      }),
    );
    const texto = isla?.textContent ?? "";
    expect(texto).toContain("27-11-2026");
    expect(texto).toContain("7 días después de lo solicitado");
    expect(texto).toContain("Disponibilidad de material · CUE-CAF");
    expect(texto).toContain("comprar 6 pieles");
    expect(texto).toContain("Curtiembre Sur");
    expect(texto).toContain("$1.440.000");
    expect(texto).toContain("30 de 50 correas");
    expect(texto).toContain("$320.000");
    expect(texto).toContain("Supera el cupo");
    expect(document.querySelector("button")?.textContent).toBe("Volver a calcular");
  });

  it("distingue holgura positiva, nula y sin fecha solicitada", async () => {
    const casos: [Partial<Evaluacion>, string][] = [
      [{ holgura_dias: 4 }, "Llega a tiempo · 4 días de holgura"],
      [{ holgura_dias: 0 }, "Llega justo en la fecha solicitada"],
      [{ holgura_dias: null, fecha_solicitada: null }, "Sin fecha solicitada"],
    ];
    for (const [cambio, esperado] of casos) {
      const isla = await montarYCalcular((async () =>
        respuesta({ ...EVALUACION, ...cambio })) as typeof fetch);
      expect(isla?.textContent).toContain(esperado);
      act(() => raiz?.unmount());
      raiz = null;
    }
  });

  it("sin costos no muestra montos, margen ni cupo", async () => {
    const sinCostos = {
      ...EVALUACION,
      alternativas: EVALUACION.alternativas.map((alternativa) => {
        const sinCosto = { ...alternativa };
        delete sinCosto.costo_neto;
        return sinCosto;
      }),
      margen: null,
      credito: null,
    };
    const isla = await montarYCalcular((async () => respuesta(sinCostos)) as typeof fetch);
    const texto = isla?.textContent ?? "";
    expect(texto).toContain("Curtiembre Sur");
    expect(texto).not.toContain("$");
    expect(texto).not.toContain("Margen");
    expect(texto).not.toContain("Cupo de crédito");
  });

  it("avisa si la propuesta guardada difiere de la fecha calculada", async () => {
    const pedir = (async () =>
      respuesta({ ...EVALUACION, fecha_sugerida: "2026-11-25" })) as typeof fetch;
    const isla = await montarYCalcular(pedir);
    expect(isla?.textContent).toContain("la propuesta guardada es del 25-11-2026");
  });

  it("dice cuando ninguna correa alcanza para la fecha solicitada", async () => {
    const pedir = (async () =>
      respuesta({ ...EVALUACION, entrega_parcial: { correas: 0, total: 50 } })) as typeof fetch;
    const isla = await montarYCalcular(pedir);
    expect(isla?.textContent).toContain("Ninguna correa alcanza a entregarse al 20-11-2026");
  });

  it("muestra el mensaje del servidor cuando no se puede evaluar", async () => {
    const pedir = async () =>
      respuesta({ detalle: "Completa las listas de materiales antes de evaluar el pedido." }, 422);
    const isla = await montarYCalcular(pedir as typeof fetch);
    expect(isla?.querySelector('[role="alert"]')?.textContent).toBe(
      "Completa las listas de materiales antes de evaluar el pedido.",
    );
  });

  it("avisa sin conexión y ante una respuesta que no cumple el contrato", async () => {
    const sinRed = (async () => {
      throw new TypeError("Failed to fetch");
    }) as typeof fetch;
    expect(await consultarEvaluacion(DATOS, sinRed)).toEqual({
      ok: false,
      mensaje: expect.stringContaining("Sin conexión"),
    });
    const rara = (async () => respuesta({ fecha_entrega: 5 })) as typeof fetch;
    expect((await consultarEvaluacion(DATOS, rara)).ok).toBe(false);
    const html = (async () => new Response("<html>403</html>", { status: 403 })) as typeof fetch;
    expect(await consultarEvaluacion(DATOS, html)).toEqual({
      ok: false,
      mensaje: expect.stringContaining("Recárgala"),
    });
    const caida = (async () => new Response("<html>502</html>", { status: 502 })) as typeof fetch;
    expect(await consultarEvaluacion(DATOS, caida)).toEqual({
      ok: false,
      mensaje: expect.stringContaining("No se pudo calcular"),
    });
  });
});

describe("formatos de Chile", () => {
  it("formatea pesos y fechas como las plantillas", () => {
    expect(formatearPesos(15_588_000)).toBe("$15.588.000");
    expect(formatearPesos(-12_345)).toBe("-$12.345");
    expect(formatearFecha("2026-11-27")).toBe("27-11-2026");
  });
});

// Pruebas de la isla del simulador: montaje, datos iniciales, llamada con CSRF y cuerpo JSON,
// resumen y tabla de afectados, y errores del servidor o de la red.
import { act } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Root } from "react-dom/client";
import { consultarSimulacion, leerDatosIniciales, type Simulacion } from "../datos";
import { montarSimulador } from "../montar";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let raiz: Root | null = null;

afterEach(() => {
  act(() => raiz?.unmount());
  raiz = null;
  document.body.innerHTML = "";
});

const DATOS = { numero: 999, url: "/api/v1/simulaciones/", csrf: "token-csrf" };

const SIMULACION: Simulacion = {
  numero: 999,
  afectados: [
    {
      numero: 4,
      url: "/pedidos/4/",
      simulado: false,
      fecha_base: "2026-11-20",
      fecha_urgente: "2026-11-23",
      cambio_dias: 3,
      fuera_de_fecha: true,
    },
    {
      numero: 6,
      url: "/pedidos/6/",
      simulado: false,
      fecha_base: "2026-11-24",
      fecha_urgente: "2026-11-25",
      cambio_dias: 1,
      fuera_de_fecha: false,
    },
    {
      numero: 999,
      url: "/pedidos/999/",
      simulado: true,
      fecha_base: "2026-12-10",
      fecha_urgente: "2026-11-30",
      cambio_dias: -10,
      fuera_de_fecha: false,
    },
  ],
  resumen: { atrasados: 2, fuera_de_fecha: 1, adelanto_dias: 10 },
};

function prepararPagina(
  atributos = 'data-numero="999" data-url="/api/v1/simulaciones/" data-csrf="token-csrf"',
) {
  document.body.innerHTML = `
    <div id="isla-simulador" ${atributos}><p><a href="/pedidos/999/simular/">Simular como pedido urgente</a></p></div>
  `;
}

function respuesta(cuerpo: unknown, status = 200): Response {
  return new Response(JSON.stringify(cuerpo), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

async function montarYSimular(pedir: typeof fetch) {
  prepararPagina();
  act(() => {
    raiz = montarSimulador(document, pedir);
  });
  const boton = document.querySelector("button");
  expect(boton?.textContent).toBe("Simular urgencia");
  await act(async () => {
    boton?.click();
    await Promise.resolve();
  });
  return document.getElementById("isla-simulador");
}

describe("isla del simulador", () => {
  it("no monta sin contenedor o con datos inválidos y deja el enlace de respaldo", () => {
    document.body.innerHTML = "<main></main>";
    expect(montarSimulador()).toBeNull();
    prepararPagina('data-numero="abc" data-url="/api/v1/simulaciones/" data-csrf="x"');
    expect(montarSimulador()).toBeNull();
    prepararPagina('data-numero="999" data-url="https://otro.test/" data-csrf="x"');
    expect(montarSimulador()).toBeNull();
    prepararPagina('data-numero="999" data-url="/api/v1/simulaciones/"');
    expect(montarSimulador()).toBeNull();
    expect(document.querySelector("a")?.textContent).toBe("Simular como pedido urgente");
  });

  it("lee los datos de los atributos del contenedor", () => {
    prepararPagina();
    const contenedor = document.getElementById("isla-simulador");
    expect(contenedor && leerDatosIniciales(contenedor)).toEqual(DATOS);
  });

  it("reemplaza el enlace de respaldo al montar", () => {
    prepararPagina();
    act(() => {
      raiz = montarSimulador(document, vi.fn() as unknown as typeof fetch);
    });
    expect(document.querySelector('a[href="/pedidos/999/simular/"]')).toBeNull();
    expect(document.querySelector("h3")?.textContent).toBe("Simular como pedido urgente");
  });

  it("pide la simulación por POST con CSRF y el número y muestra el resumen", async () => {
    const pedir = vi.fn(async () => respuesta(SIMULACION));
    const isla = await montarYSimular(pedir as unknown as typeof fetch);
    expect(pedir).toHaveBeenCalledWith(
      DATOS.url,
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ numero: 999 }),
        headers: expect.objectContaining({
          "X-CSRFToken": "token-csrf",
          "Content-Type": "application/json",
        }),
      }),
    );
    const ficha = isla?.querySelector("dl")?.textContent ?? "";
    expect(ficha).toContain("Se adelanta 10 días");
    expect(ficha).toContain("Pedidos que se atrasan2");
    expect(ficha).toContain("Quedan fuera de plazo1");
    expect(isla?.querySelector('[role="status"]')?.textContent).toContain(
      "Se atrasan 2 pedidos; 1 queda fuera de plazo.",
    );
    expect(document.querySelector("button")?.textContent).toBe("Volver a simular");
  });

  it("resalta el atraso, el adelanto y lo que queda fuera de plazo con fechas de Chile", async () => {
    const isla = await montarYSimular((async () => respuesta(SIMULACION)) as typeof fetch);
    const filas = [...(isla?.querySelectorAll("tbody tr") ?? [])];
    expect(filas).toHaveLength(3);
    const [primera, segunda, propia] = filas;
    expect(primera?.textContent).toContain("20-11-2026");
    expect(primera?.textContent).toContain("23-11-2026");
    expect(primera?.querySelector(".estado-alerta")?.textContent).toBe("3 días de atraso");
    expect(primera?.querySelector(".estado-peligro")?.textContent).toBe("Fuera de plazo");
    expect(segunda?.querySelector(".estado-alerta")?.textContent).toBe("1 día de atraso");
    expect(segunda?.querySelector(".estado-peligro")).toBeNull();
    expect(propia?.textContent).toContain("Simulado");
    expect(propia?.querySelector(".estado-ok")?.textContent).toBe("10 días antes");
    expect(primera?.querySelector("a")?.getAttribute("href")).toBe("/pedidos/4/");
    expect(isla?.querySelector("caption")?.textContent).toContain("N° 999");
  });

  it("dice cuando ningún otro pedido cambia", async () => {
    const solo = {
      ...SIMULACION,
      afectados: SIMULACION.afectados.filter((fila) => fila.simulado),
      resumen: { atrasados: 0, fuera_de_fecha: 0, adelanto_dias: 10 },
    };
    const isla = await montarYSimular((async () => respuesta(solo)) as typeof fetch);
    expect(isla?.textContent).toContain("Ningún otro pedido cambia su fecha de entrega.");
    expect(isla?.querySelector('[role="status"]')?.textContent).toContain(
      "Ningún otro pedido se atrasa.",
    );
  });

  it("muestra el mensaje del servidor y conserva el resultado anterior", async () => {
    const pedir = vi
      .fn()
      .mockResolvedValueOnce(respuesta(SIMULACION))
      .mockResolvedValueOnce(
        respuesta({ detalle: "Solo se pueden simular pedidos pendientes o ya evaluados." }, 409),
      );
    const isla = await montarYSimular(pedir as unknown as typeof fetch);
    await act(async () => {
      document.querySelector("button")?.click();
      await Promise.resolve();
    });
    expect(isla?.querySelector('[role="alert"]')?.textContent).toBe(
      "Solo se pueden simular pedidos pendientes o ya evaluados.",
    );
    expect(isla?.querySelectorAll("tbody tr")).toHaveLength(3);
  });

  it("avisa sin conexión, con CSRF vencido y ante una respuesta fuera de contrato", async () => {
    const sinRed = (async () => {
      throw new TypeError("Failed to fetch");
    }) as typeof fetch;
    expect(await consultarSimulacion(DATOS, sinRed)).toEqual({
      ok: false,
      mensaje: expect.stringContaining("Sin conexión"),
    });
    const html = (async () => new Response("<html>403</html>", { status: 403 })) as typeof fetch;
    expect(await consultarSimulacion(DATOS, html)).toEqual({
      ok: false,
      mensaje: expect.stringContaining("Recárgala"),
    });
    const rara = (async () => respuesta({ ...SIMULACION, resumen: null })) as typeof fetch;
    expect(await consultarSimulacion(DATOS, rara)).toEqual({
      ok: false,
      mensaje: expect.stringContaining("No se pudo simular"),
    });
  });
});

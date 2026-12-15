import { beforeEach, expect, it, vi } from "vitest";
import { iniciarPreguntas } from "../preguntas.ts";

beforeEach(() => {
  document.body.innerHTML = `
    <form action="/api/v1/preguntas/" data-preguntas-formulario hidden>
      <input name="consulta" value="¿Hay mayoreo?">
    </form>
    <div data-preguntas-resultados></div>`;
});

it("envía por POST y muestra la respuesta almacenada como texto", async () => {
  const fetch = vi.fn().mockResolvedValue({
    ok: true,
    json: async () => ({
      respuestas: [
        { pregunta: "Mayorista", respuesta: "<img src=x>", enlace: "Solicitar", url: "/solicitud-mayorista/" },
      ],
    }),
  });
  iniciarPreguntas(document, { fetch } as unknown as Window);
  const form = document.querySelector("form")!;
  expect(form.hidden).toBe(false);
  form.dispatchEvent(new Event("submit", { cancelable: true }));
  await vi.waitFor(() => expect(document.querySelector('[data-preguntas-resultados] a')).not.toBeNull());
  const [url, opciones] = fetch.mock.calls[0]!;
  expect(url).toContain("/api/v1/preguntas/");
  expect(url).not.toContain("mayoreo");
  expect(opciones.method).toBe("POST");
  expect(opciones.body.get("consulta")).toBe("¿Hay mayoreo?");
  expect(document.querySelector("img")).toBeNull();
  expect(document.querySelector("[data-preguntas-resultados]")?.textContent).toContain("<img src=x>");
});

it("ofrece el contacto del panel cuando no hay coincidencias", async () => {
  const fetch = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ respuestas: [] }) });
  iniciarPreguntas(document, { fetch } as unknown as Window);
  document.querySelector("form")!.dispatchEvent(new Event("submit", { cancelable: true }));
  await vi.waitFor(() =>
    expect(document.querySelector("[data-preguntas-resultados]")?.textContent).toContain("Escríbenos"),
  );
});

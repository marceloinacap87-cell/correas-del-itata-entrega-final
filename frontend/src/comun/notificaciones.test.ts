import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { iniciarNotificaciones } from "./notificaciones";

let detener = (): void => {};
beforeEach(() => {
  vi.useFakeTimers();
  vi.spyOn(navigator, "onLine", "get").mockReturnValue(true);
  vi.spyOn(document, "hidden", "get").mockReturnValue(false);
  document.body.innerHTML = `<aside data-notificaciones data-resumen="/notificaciones/resumen/" data-intervalo="30"><span data-contador>…</span><p data-urgentes hidden><span data-cantidad-urgentes></span></p><span data-actualizacion></span></aside>`;
});
afterEach(() => {
  detener();
  vi.clearAllTimers();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});
it("actualiza contadores con una consulta privada sin marcar avisos leídos", async () => {
  const fetch = vi.fn().mockResolvedValue({
    ok: true,
    headers: new Headers({ "content-type": "application/json" }),
    json: async () => ({ no_leidas: 3, urgentes: 1, intervalo: 30 }),
  });
  vi.stubGlobal("fetch", fetch);
  detener = iniciarNotificaciones();
  await vi.advanceTimersByTimeAsync(1);
  expect(document.querySelector("[data-contador]")?.textContent).toBe("3");
  expect((document.querySelector("[data-urgentes]") as HTMLElement).hidden).toBe(false);
  expect(fetch.mock.calls[0]?.[1]).toMatchObject({ credentials: "same-origin", cache: "no-store" });
});
it("sin conexión conserva la antigüedad y no consulta al servidor", async () => {
  vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
  const fetch = vi.fn();
  vi.stubGlobal("fetch", fetch);
  detener = iniciarNotificaciones();
  await vi.advanceTimersByTimeAsync(1);
  expect(fetch).not.toHaveBeenCalled();
  expect(document.querySelector("[data-actualizacion]")?.textContent).toContain("Sin conexión");
});
it("un error conserva el contador anterior y no afirma datos actuales", async () => {
  document.querySelector("[data-contador]")!.textContent = "2";
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("red")));
  detener = iniciarNotificaciones();
  await vi.advanceTimersByTimeAsync(1);
  expect(document.querySelector("[data-contador]")?.textContent).toBe("2");
  expect(document.querySelector("[data-actualizacion]")?.textContent).toContain(
    "No se pudo actualizar",
  );
});
it("no consulta si la página está oculta y deja de consultar al desmontar", async () => {
  vi.spyOn(document, "hidden", "get").mockReturnValue(true);
  const fetch = vi.fn();
  vi.stubGlobal("fetch", fetch);
  detener = iniciarNotificaciones();
  await vi.advanceTimersByTimeAsync(31000);
  expect(fetch).not.toHaveBeenCalled();
  detener();
  await vi.advanceTimersByTimeAsync(60000);
  expect(fetch).not.toHaveBeenCalled();
});

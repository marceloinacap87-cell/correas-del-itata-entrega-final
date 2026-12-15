import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { iniciarPantallaInicial } from "../pantalla_inicial.ts";

describe("pantalla inicial de la portada", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    window.sessionStorage.clear();
    document.documentElement.classList.add("js");
    document.body.innerHTML = `
      <a href="#portada" id="enlace">Portada</a>
      <div data-pantalla-inicial hidden aria-hidden="true"></div>
      <p role="status" data-estado-pantalla-inicial data-mensaje="Cargando la marca"></p>
      <video data-video-portada></video>`;
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.useRealTimers();
    document.documentElement.classList.remove("js");
  });

  const pantalla = (): HTMLElement => document.querySelector("[data-pantalla-inicial]")!;

  it("espera al menos un segundo aunque el video esté listo y conserva el foco", () => {
    const enlace = document.getElementById("enlace")!;
    enlace.focus();
    iniciarPantallaInicial(document, window);
    expect(document.activeElement).toBe(enlace);
    expect(document.querySelector('[role="status"]')?.textContent).toBe("Cargando la marca");
    document.querySelector("video")?.dispatchEvent(new Event("canplay"));
    vi.advanceTimersByTime(999);
    expect(pantalla().hidden).toBe(false);
    vi.advanceTimersByTime(1);
    expect(pantalla().hidden).toBe(true);
  });

  it("oculta el logo cuando el video queda listo después del mínimo", () => {
    iniciarPantallaInicial(document, window);
    vi.advanceTimersByTime(1200);
    expect(pantalla().hidden).toBe(false);
    document.querySelector("video")?.dispatchEvent(new Event("canplay"));
    expect(pantalla().hidden).toBe(true);
  });

  it("libera la portada al llegar al máximo aunque no cargue el video", () => {
    iniciarPantallaInicial(document, window);
    vi.advanceTimersByTime(3999);
    expect(pantalla().hidden).toBe(false);
    vi.advanceTimersByTime(1);
    expect(pantalla().hidden).toBe(true);
    iniciarPantallaInicial(document, window);
    expect(pantalla().hidden).toBe(true);
  });

  it("libera la portada tras el mínimo si el video falla", () => {
    iniciarPantallaInicial(document, window);
    document.querySelector("video")?.dispatchEvent(new Event("error"));
    vi.advanceTimersByTime(999);
    expect(pantalla().hidden).toBe(false);
    vi.advanceTimersByTime(1);
    expect(pantalla().hidden).toBe(true);
  });

  it("funciona sin animación ni espera del video con movimiento reducido", () => {
    vi.stubGlobal("matchMedia", () => ({ matches: true }));
    iniciarPantallaInicial(document, window);
    vi.advanceTimersByTime(1000);
    expect(pantalla().hidden).toBe(true);
    vi.unstubAllGlobals();
  });

  it("deja la portada visible con almacenamiento restringido o sin JavaScript", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("Acceso denegado");
    });
    iniciarPantallaInicial(document, window);
    expect(pantalla().hidden).toBe(true);
    vi.restoreAllMocks();
    document.documentElement.classList.remove("js");
    iniciarPantallaInicial(document, window);
    expect(pantalla().hidden).toBe(true);
  });
});

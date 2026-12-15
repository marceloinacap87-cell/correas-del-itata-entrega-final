// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from "vitest";
import { abrirDestino, iniciarSecciones } from "./secciones";

beforeEach(() => {
  document.body.innerHTML = `
    <button data-secciones="abrir">Abrir todo</button><button data-secciones="cerrar">Cerrar todo</button>
    <details class="analisis-seccion" id="seccion-ventas"><summary>Ventas</summary>
      <table><tr id="mes-2026-03"><td>1</td></tr></table></details>
    <details class="analisis-seccion" id="seccion-anual"><summary>Años</summary></details>`;
  window.location.hash = "";
});

describe("índice desplegable del análisis", () => {
  it("parte con todo cerrado y abre o cierra todo", () => {
    iniciarSecciones();
    const secciones = [...document.querySelectorAll<HTMLDetailsElement>("details")];
    expect(secciones.every(s => !s.open)).toBe(true);
    document.querySelector<HTMLButtonElement>('[data-secciones="abrir"]')!.click();
    expect(secciones.every(s => s.open)).toBe(true);
    document.querySelector<HTMLButtonElement>('[data-secciones="cerrar"]')!.click();
    expect(secciones.every(s => !s.open)).toBe(true);
  });

  it("abre la sección del enlace, también si apunta a una fila de adentro", () => {
    expect(abrirDestino("#seccion-anual")?.id).toBe("seccion-anual");
    expect(abrirDestino("#mes-2026-03")?.id).toBe("seccion-ventas");
    expect(abrirDestino("#no-existe")).toBeNull();
    expect(abrirDestino("")).toBeNull();
  });
});

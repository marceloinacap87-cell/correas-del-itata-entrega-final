import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  iniciarFiltros,
  iniciarImprimir,
  iniciarMenu,
  iniciarMenuAgrupado,
  iniciarVideoPortada,
  iniciarVistaPreviaTienda,
  textoEstado,
} from "../sitio.ts";

function montar(html: string): void {
  document.body.innerHTML = html;
}

describe("menú del encabezado", () => {
  beforeEach(() => {
    montar(`
      <button data-hamburguesa aria-expanded="false" aria-controls="menu-principal" hidden></button>
      <div id="menu-principal" data-menu><a href="#x">Inicio</a></div>`);
  });

  it("muestra el botón y alterna aria-expanded y la clase abierto", () => {
    iniciarMenu(document);
    const boton = document.querySelector<HTMLButtonElement>("[data-hamburguesa]")!;
    const menu = document.querySelector<HTMLElement>("[data-menu]")!;
    expect(boton.hidden).toBe(false);
    boton.click();
    expect(boton.getAttribute("aria-expanded")).toBe("true");
    expect(menu.classList.contains("abierto")).toBe(true);
    boton.click();
    expect(boton.getAttribute("aria-expanded")).toBe("false");
  });

  it("Escape cierra el menú y devuelve el foco al botón", () => {
    iniciarMenu(document);
    const boton = document.querySelector<HTMLButtonElement>("[data-hamburguesa]")!;
    const menu = document.querySelector<HTMLElement>("[data-menu]")!;
    boton.click();
    menu.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    expect(menu.classList.contains("abierto")).toBe(false);
    expect(document.activeElement).toBe(boton);
  });
});

describe("menú agrupado de trabajadores", () => {
  it("deja un solo grupo abierto y Escape lo cierra", () => {
    montar(`
      <details data-grupo-menu id="a"><summary>Ventas</summary><a href="#">Pedidos</a></details>
      <details data-grupo-menu id="b"><summary>Producción</summary><a href="#">Taller</a></details>`);
    iniciarMenuAgrupado(document);
    const a = document.querySelector<HTMLDetailsElement>("#a")!;
    const b = document.querySelector<HTMLDetailsElement>("#b")!;
    a.open = true;
    a.dispatchEvent(new Event("toggle"));
    b.open = true;
    b.dispatchEvent(new Event("toggle"));
    expect(a.open).toBe(false);
    b.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    expect(b.open).toBe(false);
  });
});

describe("filtros del catálogo", () => {
  const html = `
    <nav data-filtros>
      <a href="/catalogo/" data-filtro="" aria-current="true">Todos</a>
      <a href="/catalogo/?categoria=bolsos" data-filtro="bolsos">Bolsos</a>
    </nav>
    <p data-filtro-estado></p>
    <ul GRILLA>
      <li data-categoria="bolsos">Bolso</li>
      <li data-categoria="correas">Correa</li>
      <li data-categoria="bolsos">Maletín</li>
    </ul>`;

  it("filtra en la página cuando la grilla está completa", () => {
    montar(html.replace("GRILLA", "data-grilla-completa"));
    window.history.replaceState(null, "", "/catalogo/");
    iniciarFiltros(document, window);
    document.querySelector<HTMLAnchorElement>('[data-filtro="bolsos"]')!.click();
    const ocultas = document.querySelectorAll("[data-categoria][hidden]");
    expect(ocultas).toHaveLength(1);
    expect(document.querySelector('[data-filtro="bolsos"]')!.getAttribute("aria-current")).toBe(
      "true",
    );
    expect(document.querySelector('[data-filtro=""]')!.hasAttribute("aria-current")).toBe(false);
    expect(document.querySelector("[data-filtro-estado]")!.textContent).toBe("2 productos en Bolsos");
    expect(window.location.search).toBe("?categoria=bolsos");
  });

  it("sin la grilla completa deja que el enlace navegue", () => {
    montar(html.replace("GRILLA", ""));
    iniciarFiltros(document, window);
    const evento = new MouseEvent("click", { bubbles: true, cancelable: true });
    document.querySelector('[data-filtro="bolsos"]')!.dispatchEvent(evento);
    expect(evento.defaultPrevented).toBe(false);
  });

  it("redacta el estado en singular y plural", () => {
    expect(textoEstado(1, "")).toBe("1 producto en el catálogo");
    expect(textoEstado(3, "Viaje")).toBe("3 productos en Viaje");
  });
});

describe("video de portada", () => {
  function preparar(reducir: boolean) {
    montar(`<video data-video-portada preload="none"></video>`);
    const video = document.querySelector<HTMLVideoElement>("video")!;
    const play = vi.fn(() => Promise.resolve());
    video.play = play;
    video.pause = vi.fn();
    const ventana = {
      matchMedia: () => ({ matches: reducir, addEventListener: vi.fn() }),
    } as unknown as Window;
    iniciarVideoPortada(document, ventana);
    return { video, play };
  }

  it("se reproduce si no se pidió reducir el movimiento", () => {
    const { play, video } = preparar(false);
    expect(play).toHaveBeenCalled();
    expect(video.preload).toBe("auto");
  });

  it("se oculta y deja el fondo de respaldo si su fuente falla", () => {
    const { video } = preparar(false);
    video.innerHTML = `<source src="/no-existe.mp4" type="video/mp4">`;
    video.querySelector("source")?.dispatchEvent(new Event("error"));
    expect(video.hidden).toBe(true);
  });

  it("no se reproduce con prefers-reduced-motion: reduce", () => {
    const { play, video } = preparar(true);
    expect(play).not.toHaveBeenCalled();
    expect(video.preload).toBe("none");
  });

  it("se detiene o reanuda si cambia la preferencia de movimiento", () => {
    montar(`<video data-video-portada preload="none"></video>`);
    const video = document.querySelector<HTMLVideoElement>("video")!;
    video.play = vi.fn(() => Promise.resolve());
    video.pause = vi.fn();
    let alCambiar: (evento: { matches: boolean }) => void = () => undefined;
    const ventana = {
      matchMedia: () => ({
        matches: true,
        addEventListener: (_: string, fn: typeof alCambiar) => (alCambiar = fn),
      }),
    } as unknown as Window;
    iniciarVideoPortada(document, ventana);
    alCambiar({ matches: false });
    expect(video.play).toHaveBeenCalled();
    alCambiar({ matches: true });
    expect(video.pause).toHaveBeenCalled();
  });
});

describe("vista previa de producto en tienda", () => {
  it("actualiza la foto al cambiar de variante y se oculta si no hay selección", () => {
    montar(`
      <figure data-tienda-vista-previa hidden>
        <img data-tienda-vista-img alt="">
        <figcaption>
          <span data-tienda-vista-nombre></span>
          <span data-tienda-vista-detalle></span>
        </figcaption>
      </figure>
      <select id="id_variante">
        <option value="">Elige una correa</option>
        <option value="10">4 cm lisa</option>
        <option value="20">4 cm fragua</option>
      </select>
      <script id="tienda-fotos-variantes" type="application/json">
        {"10":{"url":"/media/c4l.webp","alt":"Correa 4 cm lisa","nombre":"4 cm lisa","detalle":"Café · 100 cm · $15.000","ancho":800,"alto":800}}
      </script>
    `);
    iniciarVistaPreviaTienda(document);
    const vista = document.querySelector<HTMLElement>("[data-tienda-vista-previa]")!;
    const img = document.querySelector<HTMLImageElement>("[data-tienda-vista-img]")!;
    const select = document.getElementById("id_variante") as HTMLSelectElement;

    expect(vista.hidden).toBe(true);
    select.value = "10";
    select.dispatchEvent(new Event("change"));
    expect(vista.hidden).toBe(false);
    expect(img.getAttribute("src")).toBe("/media/c4l.webp");
    expect(img.alt).toBe("Correa 4 cm lisa");
    expect(document.querySelector("[data-tienda-vista-nombre]")!.textContent).toBe("4 cm lisa");

    select.value = "20";
    select.dispatchEvent(new Event("change"));
    expect(vista.hidden).toBe(true);
  });
});

describe("botón imprimir de documentos tributarios", () => {
  it("abre el diálogo de impresión al hacer clic", () => {
    montar(`<button type="button" data-imprimir>Imprimir</button>`);
    const imprimir = vi.fn();
    iniciarImprimir(document, { print: imprimir, history: { length: 2 } } as unknown as Window);
    document.querySelector<HTMLButtonElement>("[data-imprimir]")!.click();
    expect(imprimir).toHaveBeenCalledTimes(1);
  });

  it("en una pestaña nueva, «Volver» cierra la pestaña", () => {
    montar(`<a href="/facturacion/" data-cerrar-pestana>Volver a facturación</a>`);
    const cerrar = vi.fn();
    const win = { print: vi.fn(), close: cerrar, history: { length: 1 }, setTimeout: vi.fn() };
    iniciarImprimir(document, win as unknown as Window);
    const enlace = document.querySelector<HTMLAnchorElement>("[data-cerrar-pestana]")!;
    expect(enlace.textContent).toBe("Cerrar y volver");
    enlace.click();
    expect(cerrar).toHaveBeenCalledTimes(1);
  });

  it("si se llegó navegando, «Volver» queda como enlace normal", () => {
    montar(`<a href="/facturacion/" data-cerrar-pestana>Volver a facturación</a>`);
    const cerrar = vi.fn();
    iniciarImprimir(document, { print: vi.fn(), close: cerrar, history: { length: 3 } } as unknown as Window);
    expect(document.querySelector("[data-cerrar-pestana]")!.textContent).toBe("Volver a facturación");
  });
});

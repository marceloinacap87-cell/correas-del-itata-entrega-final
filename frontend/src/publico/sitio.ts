// Comportamientos del encabezado y del sitio público, separados de main.ts para probarlos
// con jsdom. Cada función recibe el documento (y la ventana cuando la necesita) y no hace nada
// si la página no tiene sus elementos.

/** Botón del menú en teléfono: muestra u oculta #menu-principal con aria-expanded. */
export function iniciarMenu(doc: Document): void {
  const boton = doc.querySelector<HTMLButtonElement>("[data-hamburguesa]");
  const menu = doc.querySelector<HTMLElement>("[data-menu]");
  if (!boton || !menu) return;
  boton.hidden = false;
  const fijar = (abierto: boolean): void => {
    boton.setAttribute("aria-expanded", String(abierto));
    menu.classList.toggle("abierto", abierto);
  };
  boton.addEventListener("click", () => {
    fijar(boton.getAttribute("aria-expanded") !== "true");
  });
  menu.addEventListener("keydown", (evento) => {
    if (evento.key === "Escape" && boton.getAttribute("aria-expanded") === "true") {
      fijar(false);
      boton.focus();
    }
  });
  menu.addEventListener("click", (evento) => {
    const destino = evento.target as Element | null;
    if (destino?.closest("a")) fijar(false);
  });
}

/** Menú agrupado (details/summary): uno abierto a la vez, Escape y clic fuera lo cierran. */
export function iniciarMenuAgrupado(doc: Document): void {
  const grupos = Array.from(doc.querySelectorAll<HTMLDetailsElement>("[data-grupo-menu]"));
  if (!grupos.length) return;
  for (const grupo of grupos) {
    grupo.addEventListener("toggle", () => {
      if (!grupo.open) return;
      for (const otro of grupos) if (otro !== grupo) otro.open = false;
    });
    grupo.addEventListener("keydown", (evento) => {
      if (evento.key !== "Escape" || !grupo.open) return;
      grupo.open = false;
      grupo.querySelector<HTMLElement>("summary")?.focus();
    });
  }
  doc.addEventListener("click", (evento) => {
    const destino = evento.target as Node | null;
    for (const grupo of grupos) {
      if (grupo.open && destino && !grupo.contains(destino)) grupo.open = false;
    }
  });
}

/** Sombra del encabezado al bajar, como en el diseño del cliente. */
export function iniciarScroll(doc: Document, win: Window): void {
  const encabezado = doc.querySelector<HTMLElement>("[data-encabezado]");
  if (!encabezado) return;
  const revisar = (): void => {
    encabezado.classList.toggle("con-scroll", win.scrollY > 50);
  };
  win.addEventListener("scroll", revisar, { passive: true });
  revisar();
}

export function textoEstado(cantidad: number, categoria: string): string {
  const productos = cantidad === 1 ? "1 producto" : `${cantidad} productos`;
  return categoria ? `${productos} en ${categoria}` : `${productos} en el catálogo`;
}

/** Filtros por categoría sin recargar, solo cuando la grilla tiene todo el catálogo. */
export function iniciarFiltros(doc: Document, win: Window): void {
  const barra = doc.querySelector<HTMLElement>("[data-filtros]");
  const grilla = doc.querySelector<HTMLElement>("[data-grilla-completa]");
  if (!barra || !grilla) return;
  const estado = doc.querySelector<HTMLElement>("[data-filtro-estado]");
  const enlaces = Array.from(barra.querySelectorAll<HTMLAnchorElement>("a[data-filtro]"));
  const tarjetas = Array.from(grilla.querySelectorAll<HTMLElement>("[data-categoria]"));
  for (const enlace of enlaces) {
    enlace.addEventListener("click", (evento) => {
      if (evento.metaKey || evento.ctrlKey || evento.shiftKey || evento.altKey) return;
      evento.preventDefault();
      const filtro = enlace.dataset.filtro ?? "";
      let visibles = 0;
      for (const tarjeta of tarjetas) {
        const mostrar = !filtro || tarjeta.dataset.categoria === filtro;
        tarjeta.hidden = !mostrar;
        if (mostrar) visibles += 1;
      }
      for (const otro of enlaces) {
        if (otro === enlace) otro.setAttribute("aria-current", "true");
        else otro.removeAttribute("aria-current");
      }
      if (estado) estado.textContent = textoEstado(visibles, filtro ? enlace.textContent?.trim() ?? "" : "");
      // En /catalogo/ la dirección refleja el filtro (se puede compartir o recargar); en la
      // portada el enlace apunta a otra página, así que la dirección no cambia.
      const destino = new URL(enlace.href, win.location.href);
      if (destino.pathname === win.location.pathname) {
        win.history.replaceState(null, "", destino.pathname + destino.search);
      }
    });
  }
}

/** Video de portada: se reproduce solo si la persona no pidió reducir el movimiento; si lo pide
 *  después, se detiene, y vuelve a reproducirse si lo desactiva. Sin botón de pausa por decisión de diseño: el video es un fondo mudo. */
export function iniciarVideoPortada(doc: Document, win: Window): void {
  const video = doc.querySelector<HTMLVideoElement>("[data-video-portada]");
  if (!video) return;
  // Respaldo si el video no carga: se oculta y queda el fondo degradado de la portada (CSS).
  video.addEventListener(
    "error",
    () => {
      video.hidden = true;
    },
    { capture: true, once: true },
  );
  const reducir = win.matchMedia?.("(prefers-reduced-motion: reduce)");
  if (!reducir?.matches) {
    video.preload = "auto";
    // El navegador puede rechazar la reproducción (ahorro de datos): queda el póster o el fondo.
    video.play()?.catch(() => undefined);
  }
  reducir?.addEventListener?.("change", (evento) => {
    if (evento.matches) video.pause();
    else void video.play()?.catch(() => undefined);
  });
}

interface FotoVarianteTienda {
  url: string;
  alt: string;
  nombre: string;
  detalle: string;
  ancho: number;
  alto: number;
}

/** Actualiza la foto de vista previa en la tienda al cambiar de correa o variante. */
export function iniciarVistaPreviaTienda(doc: Document): void {
  const datosEl = doc.getElementById("tienda-fotos-variantes");
  const select = doc.getElementById("id_variante") as HTMLSelectElement | null;
  const vista = doc.querySelector<HTMLElement>("[data-tienda-vista-previa]");
  const img = doc.querySelector<HTMLImageElement>("[data-tienda-vista-img]");
  if (!datosEl || !select || !vista || !img) return;
  let fotos: Record<string, FotoVarianteTienda>;
  try {
    fotos = JSON.parse(datosEl.textContent || "{}") as Record<string, FotoVarianteTienda>;
  } catch {
    return;
  }
  const nombre = doc.querySelector<HTMLElement>("[data-tienda-vista-nombre]");
  const detalle = doc.querySelector<HTMLElement>("[data-tienda-vista-detalle]");
  const actualizar = (): void => {
    const info = fotos[select.value];
    if (!info) {
      vista.hidden = true;
      return;
    }
    img.src = info.url;
    img.alt = info.alt;
    img.width = info.ancho;
    img.height = info.alto;
    if (nombre) nombre.textContent = info.nombre;
    if (detalle) detalle.textContent = info.detalle;
    vista.hidden = false;
  };
  select.addEventListener("change", actualizar);
  actualizar();
}

/** Botones [data-imprimir]: abren el diálogo de impresión (también sirve para guardar en PDF). */
export function iniciarImprimir(doc: Document, win: Window): void {
  for (const boton of doc.querySelectorAll<HTMLButtonElement>("[data-imprimir]")) {
    boton.addEventListener("click", () => win.print());
  }
  // Documento abierto en pestaña nueva: «Volver» la cierra; si el navegador no deja, navega.
  if (win.history.length > 1) return;
  for (const enlace of doc.querySelectorAll<HTMLAnchorElement>("a[data-cerrar-pestana]")) {
    enlace.textContent = "Cerrar y volver";
    enlace.addEventListener("click", (evento) => {
      evento.preventDefault();
      win.close();
      win.setTimeout(() => win.location.assign(enlace.href), 300);
    });
  }
}

// Índice desplegable del «Análisis detallado» (D-75): abrir o cerrar todo, y abrir la sección
// a la que apunta un enlace (#seccion-ventas, #mes-2026-03…). Sin JavaScript, cada <details>
// sigue abriéndose con un clic.

export function seccionDe(destino: Element | null): HTMLDetailsElement | null {
  return destino?.closest<HTMLDetailsElement>("details.analisis-seccion") ?? null;
}

export function abrirDestino(hash: string, raiz: Document = document): HTMLDetailsElement | null {
  if (!hash || hash === "#") return null;
  let destino: Element | null = null;
  try {
    destino = raiz.getElementById(decodeURIComponent(hash.slice(1)));
  } catch {
    return null;
  }
  const seccion = destino instanceof HTMLDetailsElement && destino.classList.contains("analisis-seccion")
    ? destino
    : seccionDe(destino);
  if (seccion) seccion.open = true;
  return seccion;
}

export function iniciarSecciones(raiz: Document = document): void {
  const secciones = () => [...raiz.querySelectorAll<HTMLDetailsElement>("details.analisis-seccion")];
  if (!secciones().length) return;
  raiz.querySelectorAll<HTMLButtonElement>("[data-secciones]").forEach(boton => {
    boton.addEventListener("click", () => {
      const abrir = boton.dataset.secciones === "abrir";
      secciones().forEach(s => { s.open = abrir; });
    });
  });
  abrirDestino(window.location.hash, raiz);
  window.addEventListener("hashchange", () => abrirDestino(window.location.hash, raiz));
}

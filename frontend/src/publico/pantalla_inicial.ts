const CLAVE_SESION = "correas.pantalla-inicial";
const MINIMO_MS = 1000;
const MAXIMO_MS = 4000;
const VIDEO_PUEDE_REPRODUCIR = 3;

export function iniciarPantallaInicial(documento: Document, ventana: Window): void {
  const pantalla = documento.querySelector<HTMLElement>("[data-pantalla-inicial]");
  if (!pantalla || !documento.documentElement.classList.contains("js")) return;
  try {
    if (ventana.sessionStorage.getItem(CLAVE_SESION)) return;
    ventana.sessionStorage.setItem(CLAVE_SESION, "vista");
  } catch {
    // Un navegador que bloquea el almacenamiento conserva el acceso directo a la portada.
    return;
  }

  const estado = documento.querySelector<HTMLElement>("[data-estado-pantalla-inicial]");
  const video = documento.querySelector<HTMLVideoElement>("[data-video-portada]");
  const reduceMovimiento = ventana.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  let lista = !video || Boolean(reduceMovimiento) || video.readyState >= VIDEO_PUEDE_REPRODUCIR;
  let transcurrioMinimo = false;

  pantalla.hidden = false;
  if (estado) estado.textContent = estado.dataset.mensaje ?? "";
  const alPrepararVideo = (): void => {
    lista = true;
    if (transcurrioMinimo) ocultar();
  };
  const ocultar = (): void => {
    pantalla.hidden = true;
    if (estado) estado.textContent = "";
    ventana.clearTimeout(maximo);
    video?.removeEventListener("canplay", alPrepararVideo);
    video?.removeEventListener("error", alPrepararVideo, true);
  };
  const maximo = ventana.setTimeout(ocultar, MAXIMO_MS);
  ventana.setTimeout(() => {
    transcurrioMinimo = true;
    if (lista) ocultar();
  }, MINIMO_MS);
  if (!lista) {
    video?.addEventListener("canplay", alPrepararVideo, { once: true });
    // Si el video falla (también el error de su <source>, que no burbujea), no se espera al
    // máximo: se libera la portada con su fondo de respaldo.
    video?.addEventListener("error", alPrepararVideo, { capture: true, once: true });
  }
}

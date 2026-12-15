// Solo contadores. No persiste mensajes, datos de clientes ni acciones en la PWA.
export function iniciarNotificaciones(): () => void {
  const panel = document.querySelector<HTMLElement>("[data-notificaciones]");
  if (!panel) return () => {};
  const contador = panel.querySelector<HTMLElement>("[data-contador]");
  const urgentes = panel.querySelector<HTMLElement>("[data-urgentes]");
  const cantidad = panel.querySelector<HTMLElement>("[data-cantidad-urgentes]");
  const estado = panel.querySelector<HTMLElement>("[data-actualizacion]");
  const endpoint = panel.dataset.resumen;
  if (!endpoint) return () => {};
  let consultando = false;
  let detenido = false;
  let temporizador = 0;
  let intervalo = Math.min(300, Math.max(10, Number(panel.dataset.intervalo) || 30));
  let ultima = "Todavía no se ha actualizado la bandeja.";
  const sinConexion = (): void => {
    if (estado) estado.textContent = `Sin conexión. ${ultima} Los avisos pueden haber cambiado.`;
  };
  const actualizar = async (): Promise<void> => {
    if (!navigator.onLine) {
      sinConexion();
      return;
    }
    if (detenido || document.hidden || consultando) return;
    consultando = true;
    const abortar = new AbortController();
    const timeout = window.setTimeout(() => abortar.abort(), 8000);
    try {
      const respuesta = await fetch(endpoint, {
        credentials: "same-origin",
        cache: "no-store",
        signal: abortar.signal,
        headers: { Accept: "application/json" },
      });
      if (!respuesta.ok || !respuesta.headers.get("content-type")?.includes("application/json")) {
        throw new Error("No se pudo actualizar la bandeja.");
      }
      const datos: unknown = await respuesta.json();
      if (
        typeof datos !== "object" ||
        datos === null ||
        !("no_leidas" in datos) ||
        !("urgentes" in datos) ||
        !Number.isSafeInteger(datos.no_leidas) ||
        !Number.isSafeInteger(datos.urgentes) ||
        Number(datos.no_leidas) < 0 ||
        Number(datos.urgentes) < 0
      ) {
        throw new Error("Respuesta no válida.");
      }
      if (contador) contador.textContent = String(datos.no_leidas);
      if (cantidad) cantidad.textContent = String(datos.urgentes);
      if (urgentes) urgentes.hidden = Number(datos.urgentes) === 0;
      if ("intervalo" in datos && Number.isSafeInteger(datos.intervalo)) {
        intervalo = Math.min(300, Math.max(10, Number(datos.intervalo)));
      }
      ultima = `Actualizado a las ${new Date().toLocaleTimeString("es-CL")}.`;
      if (estado) estado.textContent = ultima;
    } catch {
      if (estado) estado.textContent = `No se pudo actualizar. ${ultima}`;
    } finally {
      window.clearTimeout(timeout);
      consultando = false;
    }
  };
  const consultar = (): void => {
    void actualizar();
  };
  const ciclo = async (): Promise<void> => {
    await actualizar();
    if (!detenido)
      temporizador = window.setTimeout(() => {
        void ciclo();
      }, intervalo * 1000);
  };
  window.addEventListener("offline", sinConexion);
  window.addEventListener("online", consultar);
  document.addEventListener("visibilitychange", consultar);
  void ciclo();
  return () => {
    detenido = true;
    window.clearTimeout(temporizador);
    window.removeEventListener("offline", sinConexion);
    window.removeEventListener("online", consultar);
    document.removeEventListener("visibilitychange", consultar);
  };
}

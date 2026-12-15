const traspasos = document.querySelector("[data-traspasos-url]");
let consultando = false;

async function actualizarTraspasos() {
  if (consultando || document.hidden || traspasos.contains(document.activeElement)) return;
  consultando = true;
  try {
    const respuesta = await fetch(traspasos.dataset.traspasosUrl, { cache: "no-store" });
    if (!respuesta.ok || respuesta.redirected) return;
    const pagina = new DOMParser().parseFromString(await respuesta.text(), "text/html");
    const nuevo = pagina.querySelector("[data-traspasos-url]");
    if (
      nuevo?.dataset.traspasosRol === traspasos.dataset.traspasosRol &&
      nuevo.innerHTML !== traspasos.innerHTML &&
      !traspasos.contains(document.activeElement)
    ) {
      traspasos.replaceChildren(...nuevo.childNodes);
    }
  } catch {
    // El panel conserva el último resultado y vuelve a consultar en el siguiente intervalo.
  } finally {
    consultando = false;
  }
}

if (traspasos) {
  window.setInterval(actualizarTraspasos, 5000);
  document.addEventListener("visibilitychange", actualizarTraspasos);
  window.addEventListener("focus", actualizarTraspasos);
}

interface Respuesta {
  pregunta: string;
  respuesta: string;
  url: string;
  enlace: string;
}

export function iniciarPreguntas(documento: Document, ventana: Window): void {
  const formulario = documento.querySelector<HTMLFormElement>("[data-preguntas-formulario]");
  const resultados = documento.querySelector<HTMLElement>("[data-preguntas-resultados]");
  if (!formulario || !resultados || typeof ventana.fetch !== "function") return;
  formulario.hidden = false;
  let activa: AbortController | undefined;

  formulario.addEventListener("submit", (evento) => {
    evento.preventDefault();
    activa?.abort();
    activa = new AbortController();
    const consulta = activa;
    resultados.textContent = "Buscando…";
    void buscar(consulta);
  });

  async function buscar(consulta: AbortController): Promise<void> {
    if (!formulario || !resultados) return;
    try {
      const respuesta = await ventana.fetch(formulario.action, {
        method: "POST",
        body: new FormData(formulario),
        signal: consulta.signal,
        headers: { Accept: "application/json" },
      });
      if (!respuesta.ok) throw new Error("Consulta no disponible");
      const datos = (await respuesta.json()) as { respuestas: Respuesta[] };
      if (consulta.signal.aborted) return;
      if (!datos.respuestas.length) {
        resultados.textContent = "No encontramos una respuesta. Escríbenos desde el enlace del panel.";
        return;
      }
      const lista = documento.createElement("ul");
      for (const item of datos.respuestas) {
        const respuestaItem = documento.createElement("li");
        const titulo = documento.createElement("strong");
        const texto = documento.createElement("p");
        titulo.textContent = item.pregunta;
        texto.textContent = item.respuesta;
        respuestaItem.append(titulo, texto);
        if (item.url.startsWith("/") && !item.url.startsWith("//")) {
          const enlace = documento.createElement("a");
          enlace.href = item.url;
          enlace.textContent = item.enlace;
          respuestaItem.append(enlace);
        }
        lista.append(respuestaItem);
      }
      resultados.replaceChildren(lista);
    } catch {
      if (!consulta.signal.aborted) {
        resultados.textContent = "Por ahora no pudimos buscar. Revisa las preguntas del panel o escríbenos.";
      }
    }
  }
}

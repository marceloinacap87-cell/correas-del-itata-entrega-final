// Botón «Imprimir» de los documentos operativos. Va en archivo aparte para no depender de
// scripts en línea con nonce (CSP).
document.querySelectorAll("[data-imprimir]").forEach((boton) => {
  boton.addEventListener("click", () => window.print());
});

// Si el documento se abrió en una pestaña nueva, «Volver» cierra esa pestaña y deja al usuario
// donde estaba. Si el navegador no deja cerrarla, el enlace navega como siempre.
if (window.history.length <= 1) {
  document.querySelectorAll("[data-cerrar-pestana]").forEach((enlace) => {
    enlace.textContent = "Cerrar y volver";
    enlace.addEventListener("click", (evento) => {
      evento.preventDefault();
      window.close();
      window.setTimeout(() => window.location.assign(enlace.href), 300);
    });
  });
}

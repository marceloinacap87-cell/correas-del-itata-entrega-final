const formularioEnlace = document.querySelector("[data-confirmar-enlace]");
const tokenEnlace = window.location.hash.slice(1);

if (formularioEnlace && /^[a-zA-Z0-9]{32}$/.test(tokenEnlace)) {
  formularioEnlace.elements.namedItem("code").value = tokenEnlace;
  window.history.replaceState(null, "", window.location.pathname + window.location.search);
  formularioEnlace.hidden = false;
}

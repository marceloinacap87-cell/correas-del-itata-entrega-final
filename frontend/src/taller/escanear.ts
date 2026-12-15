import { activarEscaner } from "./camara";

const formulario = document.querySelector<HTMLFormElement>("#buscar-lote");
const codigo = formulario?.querySelector<HTMLInputElement>('[name="codigo"]');
if (formulario && codigo) {
  activarEscaner((leido) => {
    codigo.value = leido;
    formulario.requestSubmit();
  });
}

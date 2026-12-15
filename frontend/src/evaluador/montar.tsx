import { StrictMode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { leerDatosIniciales } from "./datos";
import { Evaluador } from "./Evaluador";

// Contrato con ventas/detalle.html: deben coincidir con el div#isla-evaluador y con el
// json_script "datos-evaluador" de la plantilla.
export const ID_CONTENEDOR = "isla-evaluador";
export const ID_DATOS = "datos-evaluador";

// Monta la isla si la página tiene el contenedor y datos válidos. Devuelve la raíz o null;
// sin isla, el detalle sigue funcionando con el formulario y las páginas del servidor.
export function montarEvaluador(documento: Document = document, pedir?: typeof fetch): Root | null {
  const contenedor = documento.getElementById(ID_CONTENEDOR);
  const datos = leerDatosIniciales(ID_DATOS, documento);
  if (!contenedor || !datos) {
    return null;
  }
  const raiz = createRoot(contenedor);
  raiz.render(
    <StrictMode>
      <Evaluador datos={datos} pedir={pedir} />
    </StrictMode>,
  );
  return raiz;
}

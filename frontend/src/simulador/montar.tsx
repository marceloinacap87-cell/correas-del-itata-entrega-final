import { StrictMode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { leerDatosIniciales } from "./datos";
import { Simulador } from "./Simulador";

// Contrato con ventas/detalle.html: div#isla-simulador con data-numero, data-url y data-csrf.
// Su contenido (el enlace a la página de simulación) es el respaldo sin JavaScript y React lo
// reemplaza al montar.
export const ID_CONTENEDOR = "isla-simulador";

export function montarSimulador(documento: Document = document, pedir?: typeof fetch): Root | null {
  const contenedor = documento.getElementById(ID_CONTENEDOR);
  const datos = contenedor ? leerDatosIniciales(contenedor) : null;
  if (!contenedor || !datos) {
    return null;
  }
  const raiz = createRoot(contenedor);
  raiz.render(
    <StrictMode>
      <Simulador datos={datos} pedir={pedir} />
    </StrictMode>,
  );
  return raiz;
}

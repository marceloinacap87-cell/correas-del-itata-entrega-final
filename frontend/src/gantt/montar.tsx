import { StrictMode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { leerUrl } from "./datos";
import { GanttTaller } from "./Gantt";

// Contrato con planificacion/gantt.html: div#isla-gantt con data-url. Su contenido (las tablas
// del servidor) es el respaldo sin JavaScript y React lo reemplaza al montar.
export const ID_CONTENEDOR = "isla-gantt";

export function montarGantt(documento: Document = document, pedir?: typeof fetch): Root | null {
  const contenedor = documento.getElementById(ID_CONTENEDOR);
  const url = contenedor ? leerUrl(contenedor) : null;
  if (!contenedor || !url) {
    return null;
  }
  const raiz = createRoot(contenedor);
  raiz.render(
    <StrictMode>
      <GanttTaller url={url} pedir={pedir} />
    </StrictMode>,
  );
  return raiz;
}

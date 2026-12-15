import type { ContextoPopup, TareaGantt } from "frappe-gantt";
import { formatearFecha } from "../comun/formato";
import type { Barra, EstadoPedido, Programacion } from "./datos";

// Textos y clases por estado. El estado lo decide el servidor; aquí solo se nombra y se pinta.
export const ETIQUETA_ESTADO: Record<EstadoPedido, string> = {
  en_plazo: "En plazo",
  en_riesgo: "En riesgo",
  atrasado: "Atrasado",
};

export const CLASE_ESTADO: Record<EstadoPedido, string> = {
  en_plazo: "estado-ok",
  en_riesgo: "estado-alerta",
  atrasado: "estado-peligro",
};

export function textoEstacion(estacion: Barra["estacion"]): string {
  if (!estacion) {
    return "Sin avances registrados";
  }
  return estacion.en_curso ? `En curso en ${estacion.nombre}` : `Por iniciar en ${estacion.nombre}`;
}

// "2026-11-11T08:05:00" → "11-11-2026 08:05", sin pasar por Date.
export function formatearFechaHora(iso: string): string {
  const [fecha = "", hora = ""] = iso.split("T");
  return `${formatearFecha(fecha)} ${hora.slice(0, 5)}`;
}

// frappe-gantt mete el nombre de la tarea con innerHTML en la etiqueta de la barra.
function escaparHtml(texto: string): string {
  return texto
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

// Una tarea de frappe-gantt por barra del servidor. Las fechas van como texto local
// ("AAAA-MM-DD HH:mm"), que frappe-gantt interpreta en la zona del navegador sin convertir.
// Una entrega sin hora cubre el día completo.
export function tareasGantt(barras: Programacion["barras"]): TareaGantt[] {
  return barras.map((barra) => {
    const aviso = barra.estado === "en_plazo" ? "" : ` · ${ETIQUETA_ESTADO[barra.estado]}`;
    return {
      id: barra.id,
      name: escaparHtml(
        `N° ${barra.pedido} · ${barra.producto} ${barra.lote}/${barra.lotes}${aviso}`,
      ),
      start: barra.inicio.replace("T", " ").slice(0, 16),
      end: barra.entrega,
      progress: 0,
      custom_class: `barra-${barra.estado}`,
    };
  });
}

// Contenido del detalle que muestra frappe-gantt al tocar una barra. Usa textContent, nunca
// innerHTML. Devuelve false si la barra no existe, y frappe-gantt no abre nada.
export function rellenarPopup(contexto: ContextoPopup, barras: Map<string, Barra>): false | void {
  const barra = barras.get(contexto.task.id);
  if (!barra) {
    return false;
  }
  contexto.get_title().textContent = `Pedido ${barra.pedido} · ${ETIQUETA_ESTADO[barra.estado]}`;
  contexto.get_subtitle().textContent = `Lote ${barra.lote} de ${barra.lotes} · ${barra.producto} · ${barra.cantidad} correas`;
  contexto.get_details().textContent = [
    textoEstacion(barra.estacion),
    `Corte desde ${formatearFechaHora(barra.inicio)}`,
    `Entrega estimada ${formatearFecha(barra.entrega)}`,
  ].join("\n");
}

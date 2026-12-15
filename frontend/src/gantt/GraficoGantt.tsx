import Gantt from "frappe-gantt";
import { useEffect, useRef } from "react";
import type { Barra } from "./datos";
import { rellenarPopup, tareasGantt } from "./formato";

export type Escala = "dia" | "semana";

const MODOS: Record<Escala, string> = { dia: "Day", semana: "Week" };

// frappe-gantt 1.2.2 dibuja dos cosas con estilos en línea, que la CSP (style-src 'self', sin
// 'unsafe-inline') bloquea y reporta en la consola: la trama de los días ignorados, que agrega
// con innerHTML y un atributo style, y el fondo de los feriados y fines de semana, con
// setAttribute("style"). La isla no usa días ignorados ni feriados, así que esta subclase se
// salta ambos y solo marca el día de hoy. Las posiciones que frappe-gantt asigna con
// elemento.style (CSSOM) sí están permitidas por la CSP.
class GanttCompatibleConCsp extends Gantt {
  protected override make_grid_highlights(): void {
    this.config.ignored_positions = [];
    this.highlight_current(this.config.view_mode);
  }
}

type PropiedadesGrafico = {
  barras: Barra[];
  escala: Escala;
};

// Envoltorio de frappe-gantt. Solo dibuja: las barras, sus fechas y su estado vienen del
// servidor. Es de solo lectura (no se arrastran barras) y se vuelve a crear si cambian las
// barras o la escala.
export function GraficoGantt({ barras, escala }: PropiedadesGrafico) {
  const nodo = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const contenedor = nodo.current;
    if (!contenedor || barras.length === 0) {
      return;
    }
    const porId = new Map(barras.map((barra) => [barra.id, barra]));
    new GanttCompatibleConCsp(contenedor, tareasGantt(barras), {
      view_mode: MODOS[escala],
      language: "es",
      readonly: true,
      popup_on: "click",
      popup: (contexto) => rellenarPopup(contexto, porId),
      holidays: null,
      today_button: false,
      view_mode_select: false,
      infinite_padding: false,
      scroll_to: "today",
      bar_height: 24,
      padding: 14,
      auto_move_label: false,
    });
    return () => contenedor.replaceChildren();
  }, [barras, escala]);

  return <div ref={nodo} className="grafico-gantt" data-escala={escala} />;
}

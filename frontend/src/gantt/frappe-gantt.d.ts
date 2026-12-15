// Tipos mínimos de frappe-gantt 1.2.2 (el paquete no trae declaraciones). Solo lo que usa la isla.
declare module "frappe-gantt" {
  export type TareaGantt = {
    id: string;
    name: string;
    start: string;
    end: string;
    progress?: number;
    custom_class?: string;
  };

  export type ContextoPopup = {
    task: TareaGantt;
    get_title: () => HTMLElement;
    get_subtitle: () => HTMLElement;
    get_details: () => HTMLElement;
  };

  export type OpcionesGantt = {
    view_mode?: string;
    language?: string;
    readonly?: boolean;
    popup_on?: "click" | "hover";
    popup?: (contexto: ContextoPopup) => false | string | void;
    holidays?: Record<string, unknown> | null;
    today_button?: boolean;
    view_mode_select?: boolean;
    infinite_padding?: boolean;
    scroll_to?: string | null;
    bar_height?: number;
    padding?: number;
    column_width?: number;
    lines?: "both" | "vertical" | "horizontal" | "none";
    auto_move_label?: boolean;
  };

  export default class Gantt {
    constructor(elemento: HTMLElement, tareas: TareaGantt[], opciones?: OpcionesGantt);
    config: { view_mode: unknown; ignored_positions: number[] };
    change_view_mode(modo?: string, mantener_posicion?: boolean): void;
    // Métodos internos que la isla redefine para respetar la CSP (ver GraficoGantt.tsx).
    protected make_grid_highlights(): void;
    protected highlight_holidays(): void;
    protected highlight_current(modo?: unknown): void;
  }
}

// Gráficos del dashboard al inicio de «Gráficos» (D-74). Lee «datos-tablero»; sin datos o
// con JSON roto no dibuja nada y la página conserva sus tablas «Ver cifras».
import Chart from "chart.js/auto";
import type { Plugin } from "chart.js";

export interface AnoTablero { ano: number; valores: (number | null)[]; fuentes: (string | null)[]; }
export interface PuntoTendencia { periodo: string; nombre: string; real: number | null; estimado: number | null; fuente: string | null; }
export interface OtifTablero { a_tiempo: number; fuera: number; entregados: number; porcentaje: number | null; meses: number; }
export interface DatosTablero { anual: AnoTablero[]; tendencia: PuntoTendencia[]; otif: OtifTablero; }

const MESES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"];
// Año anterior en bronce y año en curso en cuero (tokens.css); verde «ok» para lo cumplido.
const COLOR_ANTERIOR = "#b4893a";
const COLOR_ACTUAL = "#7b4321";
const COLOR_OK = "#24613a";
const COLOR_ESTIMADO = "#b4893a";
const formato = new Intl.NumberFormat("es-CL");
// Sin animación para quien pidió reducir el movimiento en su sistema.
const animacion = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches
  ? false as const
  : { duration: 600 };

function lienzo(nombre: string, etiqueta: string): HTMLCanvasElement | null {
  const destino = document.querySelector<HTMLElement>(`[data-tablero="${nombre}"]`);
  if (!destino) return null;
  const canvas = document.createElement("canvas");
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", etiqueta);
  destino.append(canvas);
  return canvas;
}

/** Barras agrupadas por mes, un color por año. */
export function seriesAnuales(anual: AnoTablero[]) {
  const colores = anual.length > 1 ? [COLOR_ANTERIOR, COLOR_ACTUAL] : [COLOR_ACTUAL];
  return anual.map((a, i) => ({
    label: String(a.ano),
    data: a.valores,
    backgroundColor: colores[Math.min(i, colores.length - 1)],
    borderRadius: 4,
    maxBarThickness: 22,
  }));
}

/** Real como área llena; estimado como área punteada que continúa desde el último mes real. */
export function seriesTendencia(puntos: PuntoTendencia[]) {
  return [
    {
      label: "Real",
      data: puntos.map(p => p.real),
      borderColor: COLOR_ACTUAL,
      backgroundColor: "rgba(123, 67, 33, 0.22)",
      fill: "origin" as const,
      tension: 0.35,
      pointRadius: 2,
    },
    {
      label: "Estimado por el motor",
      data: puntos.map(p => p.estimado),
      borderColor: COLOR_ESTIMADO,
      backgroundColor: "rgba(180, 137, 58, 0.18)",
      borderDash: [6, 4],
      fill: "origin" as const,
      tension: 0.35,
      pointRadius: 2,
    },
  ];
}

const textoCentro: Plugin<"doughnut"> = {
  id: "textoCentro",
  afterDraw(grafico) {
    const texto = grafico.canvas.closest<HTMLElement>("[data-porcentaje]")?.dataset.porcentaje;
    if (!texto) return;
    const { ctx, chartArea } = grafico;
    ctx.save();
    ctx.font = "600 1.6rem Georgia, serif";
    ctx.fillStyle = "#221b16";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(`${texto} %`, (chartArea.left + chartArea.right) / 2, (chartArea.top + chartArea.bottom) / 2);
    ctx.restore();
  },
};

const ejeY = { beginAtZero: true, ticks: { callback: (v: string | number) => formato.format(Number(v)) } };
const tooltip = {
  callbacks: {
    label: (i: { dataset: { label?: string }; parsed: { y: number | null } }) =>
      `${i.dataset.label}: ${i.parsed.y === null ? "Sin datos" : formato.format(i.parsed.y)} correas`,
  },
};

export function iniciarTablero(datos: DatosTablero): Chart[] {
  const graficos: Chart[] = [];
  const anual = lienzo("anual", "Correas por mes en barras, un color por año. Valores exactos en «Ver cifras».");
  if (anual && datos.anual?.length) {
    graficos.push(new Chart(anual, {
      type: "bar",
      data: { labels: MESES, datasets: seriesAnuales(datos.anual) },
      options: { responsive: true, maintainAspectRatio: false, animation: animacion, scales: { y: ejeY }, plugins: { legend: { position: "bottom" }, tooltip } },
    }));
  }
  const otif = datos.otif
    ? lienzo("otif", `Dona de pedidos a tiempo: ${datos.otif.a_tiempo} a tiempo y ${datos.otif.fuera} fuera de plazo.`)
    : null;
  if (otif && datos.otif) {
    const sinEntregas = datos.otif.entregados === 0;
    graficos.push(new Chart(otif, {
      type: "doughnut",
      data: {
        labels: sinEntregas ? ["Sin entregas"] : ["A tiempo y completos", "Fuera de plazo o incompletos"],
        datasets: [{
          data: sinEntregas ? [1] : [datos.otif.a_tiempo, datos.otif.fuera],
          backgroundColor: sinEntregas ? ["#d8cfc2"] : [COLOR_OK, COLOR_ESTIMADO],
          borderWidth: 0,
        }],
      },
      options: { responsive: true, maintainAspectRatio: false, animation: animacion, cutout: "72%", plugins: { legend: { display: false }, tooltip: { enabled: !sinEntregas } } },
      plugins: [textoCentro],
    }));
  }
  const tendencia = lienzo("tendencia", "Área de ventas reales de los últimos meses y área punteada de ventas estimadas. Valores exactos en «Ver cifras».");
  if (tendencia && datos.tendencia?.length) {
    graficos.push(new Chart(tendencia, {
      type: "line",
      data: { labels: datos.tendencia.map(p => p.nombre), datasets: seriesTendencia(datos.tendencia) },
      options: { responsive: true, maintainAspectRatio: false, animation: animacion, scales: { y: ejeY }, plugins: { legend: { position: "bottom" }, tooltip } },
    }));
  }
  return graficos;
}

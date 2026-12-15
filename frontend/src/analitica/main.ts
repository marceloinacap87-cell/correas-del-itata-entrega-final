import "./pronostico.css";
import Chart from "chart.js/auto";
import type { ChartConfiguration, ChartDataset } from "chart.js";
import { colores, comparacionAnual, meses, nivelIntensidad, numero } from "./series";
import type { SerieMensual } from "./series";
import { iniciarTablero } from "./tablero";
import type { DatosTablero } from "./tablero";
import { iniciarSecciones } from "./secciones";

// Un JSON ausente o roto no debe romper el módulo: la página sigue con las tablas del servidor.
function leerJson(id: string): unknown {
  const nodo = document.getElementById(id);
  if (!nodo) return undefined;
  try {
    return JSON.parse(nodo.textContent || "{}");
  } catch {
    return undefined;
  }
}

iniciarSecciones();

const datosTablero = leerJson("datos-tablero");
if (datosTablero !== undefined) iniciarTablero(datosTablero as DatosTablero);

const datosAnalisis = leerJson("datos-analisis");
if (datosAnalisis !== undefined) iniciarGraficos(datosAnalisis as Parameters<typeof iniciarGraficos>[0]);

const coloresMotor = ["#116b63", "#ba6237", "#3d6580", "#725594"];
const nombreMes = new Intl.DateTimeFormat("es-CL", { month: "short", year: "2-digit", timeZone: "UTC" });
function periodoCorto(periodo: string): string {
  return nombreMes.format(new Date(periodo.slice(0, 7) + "-01T00:00:00Z"));
}
document.querySelector<HTMLAnchorElement>(".pronostico-accion")?.addEventListener("click", () => {
  const formulario = document.querySelector<HTMLDetailsElement>("#nuevo-escenario");
  if (formulario) formulario.open = true;
});

const datosPredictivo = leerJson("datos-predictivo");
if (datosPredictivo !== undefined) {
  const datos = datosPredictivo as Parameters<typeof iniciarPredictivo>[0] & { carga?: FilaCarga[]; materiales?: FilaFaltante[] };
  iniciarPredictivo(datos);
  iniciarCarga(datos.carga ?? []);
  iniciarFaltantes(datos.materiales ?? []);
}

export function iniciarPredictivo(datos: {
  pronostico: { periodo: string; cantidad: string; escenario: string; corregido?: string; escenario_ridge?: string }[];
}): Chart | null {
  const destino = document.getElementById("grafico-predictivo");
  if (!destino || !datos.pronostico?.length) return null;
  const canvas = document.createElement("canvas");
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", "Pronóstico base, corrección Ridge y escenarios en correas. Valores exactos en la tabla siguiente.");
  const contenedor = document.createElement("div");
  contenedor.className = "analisis-lienzo";
  contenedor.append(canvas);
  destino.append(contenedor);
  const grafico = new Chart(canvas, {
    type: "line",
    data: {
      labels: datos.pronostico.map(f => periodoCorto(f.periodo)),
      datasets: [
        {label: "Pronóstico base", tension: 0.24, pointRadius: 4, borderWidth: 3, data: datos.pronostico.map(f => Number(f.cantidad)), borderColor: coloresMotor[0]},
        {label: "Escenario comercial", tension: 0.24, pointRadius: 4, borderWidth: 2, data: datos.pronostico.map(f => Number(f.escenario)), borderColor: coloresMotor[1], borderDash: [6, 3]},
        ...(datos.pronostico.some(f => f.corregido != null) ? [
          {label: "Ridge a un mes", data: datos.pronostico.map(f => f.corregido == null ? null : Number(f.corregido)), borderColor: coloresMotor[2]},
          {label: "Escenario con Ridge", data: datos.pronostico.map(f => f.escenario_ridge == null ? null : Number(f.escenario_ridge)), borderColor: coloresMotor[3], pointStyle: "rectRot" as const},
        ] : []),
      ],
    },
    options: {responsive: true, maintainAspectRatio: false, animation: false,
      scales: {y: {beginAtZero: true, title: {display: true, text: "Correas"}}}},
  });
  window.addEventListener("pagehide", () => grafico.destroy(), {once: true});
  return grafico;
}

interface FilaCarga {
  periodo: string;
  firme: number;
  adicional: string;
  adicional_ridge: string | null;
}

function iniciarCarga(filas: FilaCarga[]): void {
  const destino = document.getElementById("grafico-carga");
  if (!destino || !filas.length) return;
  const lienzo = document.createElement("div");
  lienzo.className = "analisis-lienzo";
  const canvas = document.createElement("canvas");
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", "Carga mensual firme y adicional en correas. Alertas de capacidad en la tabla.");
  lienzo.append(canvas);
  destino.append(lienzo);
  const grafico = new Chart(canvas, {
    type: "bar",
    data: {
      labels: filas.map(f => periodoCorto(f.periodo)),
      datasets: [
        { label: "Pedidos firmes", data: filas.map(f => f.firme), stack: "base", backgroundColor: coloresMotor[0] },
        { label: "Demanda adicional", data: filas.map(f => Number(f.adicional)), stack: "base", backgroundColor: coloresMotor[1] },
        ...(filas.some(f => f.adicional_ridge != null) ? [{
          label: "Carga con Ridge",
          data: filas.map(f => f.adicional_ridge == null ? null : f.firme + Number(f.adicional_ridge)),
          stack: "ridge", backgroundColor: coloresMotor[2],
        }] : []),
      ],
    },
    options: { responsive: true, maintainAspectRatio: false, animation: false, scales: { y: { beginAtZero: true } } },
  });
  window.addEventListener("pagehide", () => grafico.destroy(), { once: true });
}

interface FilaFaltante {
  codigo: string;
  unidad: string;
  neto: string;
  neto_ridge: string | null;
}

function iniciarFaltantes(materiales: FilaFaltante[]): void {
  const destino = document.getElementById("grafico-faltantes");
  const faltantes = materiales.filter(m => Number(m.neto) > 0 || Number(m.neto_ridge) > 0);
  if (!destino || !faltantes.length) return;
  const selector = document.createElement("select");
  const etiqueta = document.createElement("label");
  etiqueta.textContent = "Material ";
  etiqueta.append(selector);
  faltantes.forEach((m, indice) => selector.add(new Option(m.codigo, String(indice))));
  const lienzo = document.createElement("div");
  lienzo.className = "analisis-lienzo";
  const canvas = document.createElement("canvas");
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", "Faltante neto del material seleccionado. Valores exactos en la tabla.");
  lienzo.append(canvas);
  destino.append(etiqueta, lienzo);
  const grafico = new Chart<"bar", number[], string>(canvas, {
    type: "bar",
    data: { labels: [], datasets: [{ label: "Faltante neto", data: [], backgroundColor: coloresMotor[1] }] },
    options: { responsive: true, maintainAspectRatio: false, animation: false, scales: { y: { beginAtZero: true } } },
  });
  const actualizar = () => {
    const m = faltantes[Number(selector.value)];
    if (!m) return;
    const unidad = " (" + m.unidad + ")";
    const etiquetas = ["Escenario base" + unidad];
    const valores = [Number(m.neto)];
    if (m.neto_ridge != null) {
      etiquetas.push("Escenario con Ridge" + unidad);
      valores.push(Number(m.neto_ridge));
    }
    grafico.data.labels = etiquetas;
    grafico.data.datasets = [{ label: "Faltante neto", data: valores, backgroundColor: coloresMotor[1], maxBarThickness: 68 }];
    grafico.update();
  };
  selector.addEventListener("change", actualizar);
  actualizar();
  window.addEventListener("pagehide", () => grafico.destroy(), { once: true });
}

interface Material { codigo: string; unidad: string; fisico: string; reservado: string; necesidad: string; }
interface Consumo { codigo: string; unidad: string; plan: string; consumo: string; merma: string; registrado: boolean; }
interface Datos {
  ventas: SerieMensual[];
  materiales: Material[];
  consumos: Consumo[];
  produccion: { mes: string; plan: number | null; terminado: number | null }[];
  proveedores: { nombre: string; material: string; esperado: string | null; real: string | null }[];
}

export function iniciarGraficos(datos: Datos): () => void {
  const graficos: Chart[] = [];
  function dibujar(contenedor: HTMLElement, titulo: string, labels: string[], datasets: ChartDataset[], unidad: string, tipo: "bar" | "line" = "bar") {
    if (!datasets.some(s => s.data.some(v => v !== null))) {
      const vacio = document.createElement("p");
      vacio.textContent = "Sin registros suficientes para este gráfico. Consulta los valores y la calidad del período.";
      contenedor.append(vacio);
      return;
    }
    const envoltura = document.createElement("div");
    envoltura.className = "analisis-lienzo";
    const canvas = document.createElement("canvas");
    canvas.setAttribute("role", "img");
    canvas.setAttribute("aria-label", `${titulo}. Unidad: ${unidad}. Valores exactos en la tabla de esta sección.`);
    canvas.textContent = `${titulo}. Consulta la tabla accesible de la sección.`;
    envoltura.append(canvas);
    contenedor.append(envoltura);
    const opciones: ChartConfiguration = {
      type: tipo,
      data: { labels, datasets },
      options: {
        responsive: true, maintainAspectRatio: false, animation: false,
        plugins: { title: { display: true, text: `${titulo} (${unidad})` }, legend: { position: "bottom" }, tooltip: { callbacks: { label: item => `${item.dataset.label}: ${item.parsed.y === null ? "Sin datos" : item.parsed.y.toLocaleString("es-CL")} ${unidad}` } } },
        scales: { y: { beginAtZero: true }, x: { ticks: { maxRotation: 45, autoSkip: true, maxTicksLimit: 12 } } },
      },
    };
    try { graficos.push(new Chart(canvas, opciones)); }
    catch { envoltura.textContent = "No se pudo dibujar el gráfico. Los valores siguen disponibles en la tabla."; }
  }
  function contenedor(nombre: string): HTMLElement | null { return document.querySelector(`[data-grafico="${nombre}"]`); }
  function series(label: string, valores: unknown[], indice: number): ChartDataset {
    return { label, data: valores.map(numero), borderColor: colores[indice], backgroundColor: colores[indice], borderWidth: 2 };
  }
  const ventas = contenedor("ventas");
  if (ventas) dibujar(ventas, "Entregas y devoluciones observadas", datos.ventas.map(f => f.mes), [series("Entregadas", datos.ventas.map(f => f.entregadas),0), series("Devueltas",datos.ventas.map(f => f.devueltas),1)],"correas", "line");
  const anual = contenedor("anual");
  if (anual) dibujar(anual,"Entregas por año",meses,comparacionAnual(datos.ventas),"correas","line");
  const produccion = contenedor("produccion");
  if (produccion) dibujar(produccion,"Lotes creados: plan y estado al corte", datos.produccion.map(f => f.mes),[series("Planificadas",datos.produccion.map(f => f.plan),0),series("Terminadas al corte",datos.produccion.map(f => f.terminado),2)],"correas");
  const proveedores = contenedor("proveedores");
  if (proveedores) dibujar(proveedores,"Plazo ponderado por proveedor y material",datos.proveedores.map(p => `${p.nombre} · ${p.material}`),[series("Esperado",datos.proveedores.map(p => p.esperado),0),series("Real",datos.proveedores.map(p => p.real),1)],"días");
  for (const [nombre, filas] of [["materiales",datos.materiales],["consumos",datos.consumos]] as const) {
    const destino = contenedor(nombre);
    if (!destino) continue;
    const unidades = [...new Set(filas.map(f => f.unidad))];
    if (!unidades.length) destino.textContent = "Sin registros para este conjunto. No se infieren consumos ni mermas.";
    for (const unidad of unidades) {
      const parte = filas.filter(f => f.unidad === unidad);
      const celda = document.createElement("div");
      destino.append(celda);
      const datasets = nombre === "materiales"
        ? [series("Físico",(parte as Material[]).map(f => f.fisico),0),series("Reservado",(parte as Material[]).map(f => f.reservado),1),series("Necesidad sin reserva",(parte as Material[]).map(f => f.necesidad),2)]
        : [series("Plan congelado",(parte as Consumo[]).map(f => f.plan),0),series("Consumo registrado",(parte as Consumo[]).map(f => f.registrado ? f.consumo : null),2),series("Merma medida",(parte as Consumo[]).map(f => f.registrado ? f.merma : null),1)];
      dibujar(celda,nombre === "materiales" ? "Saldos actuales" : "Consumo acumulado de la cohorte",parte.map(f => f.codigo),datasets,unidad);
    }
  }
  const mapa = document.querySelector("[data-mapa]");
  if (mapa) {
    const tabla = document.createElement("table");
    const caption = tabla.createCaption(); caption.textContent = "Correas entregadas; intensidad relativa de 0 a 4. Guion: sin datos.";
    const cabeza = tabla.createTHead().insertRow();
    for (const texto of ["Año",...meses]) { const th = document.createElement("th"); th.textContent = texto; cabeza.append(th); }
    const maximo = Math.max(0,...datos.ventas.map(f => f.entregadas ?? 0));
    const cuerpo = tabla.createTBody();
    for (const serie of comparacionAnual(datos.ventas)) {
      const fila = cuerpo.insertRow(); const th = document.createElement("th"); th.textContent = serie.label; fila.append(th);
      serie.data.forEach((valor,i) => {
        const td = fila.insertCell(); td.className = `intensidad-${nivelIntensidad(valor,maximo)}`;
        const enlace = document.createElement("a"); enlace.href = `#mes-${serie.label}-${String(i+1).padStart(2,"0")}`;
        enlace.textContent = valor === null ? "—" : valor.toLocaleString("es-CL");
        enlace.setAttribute("aria-label",`${meses[i]} ${serie.label}: ${valor === null ? "sin datos" : `${valor} correas`}`);
        td.append(enlace);
      });
    }
    mapa.append(tabla);
    mapa.addEventListener("click",() => {
      // El mapa enlaza a filas de la tabla de ventas: abre su sección del índice y su detalle.
      ventas?.closest<HTMLDetailsElement>("details.analisis-seccion")?.setAttribute("open","");
      ventas?.closest("section")?.querySelector("details")?.setAttribute("open","");
    });
  }
  const corte = document.querySelector<HTMLElement>("[data-corte]");
  if (corte?.dataset.corte) corte.textContent = new Date(corte.dataset.corte).toLocaleString("es-CL", { timeZone: "America/Santiago" });
  const limpiar = () => graficos.forEach(g => g.destroy());
  window.addEventListener("pagehide",limpiar,{once:true});
  return limpiar;
}

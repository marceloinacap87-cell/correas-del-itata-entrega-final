import "../comun/estilos.css";
import { activarEscaner, uuid } from "./camara";
import { cerrarSesionLocal, colaUsuario, db, proyectarEstaciones, sesionVigente } from "./datos";
import type { EstacionLocal, Evento, LoteLocal } from "./datos";
import { sincronizar } from "./sincronizar";

function elemento<T extends HTMLElement>(id: string): T {
  const nodo = document.getElementById(id);
  if (!nodo) throw new Error(`Falta el elemento ${id} en Taller.`);
  return nodo as T;
}

const conexion = elemento("conexion");
const resumen = elemento("pendientes");
const resultado = elemento("resultado-local");
const selector = elemento<HTMLSelectElement>("seleccionar-lote");
const detalle = elemento("detalle-lote");
const buscador = elemento<HTMLFormElement>("buscar-lote");
const codigo = elemento<HTMLInputElement>("codigo");
let seleccionado = "";
let enCurso = false;
let solicitada = false;
// sessionStorage puede lanzar si el navegador bloquea el almacenamiento: Taller igual arranca.
const CLAVE_PAUSA = "correas-taller-pausa";
function recordarPausa(activa: boolean): void {
  try {
    if (activa) sessionStorage.setItem(CLAVE_PAUSA, "1");
    else sessionStorage.removeItem(CLAVE_PAUSA);
  } catch {
    // Sin almacenamiento la pausa dura solo mientras la página esté abierta.
  }
}
function leerPausa(): boolean {
  try {
    return sessionStorage.getItem(CLAVE_PAUSA) === "1";
  } catch {
    return false;
  }
}
let pausado = leerPausa();
let espera = 30000;
let temporizador: number | undefined;
let versionVista = 0;
let usuarioEnPantalla: number | undefined;

function nodo<K extends keyof HTMLElementTagNameMap>(etiqueta: K, texto = "") {
  const nuevo = document.createElement(etiqueta);
  nuevo.textContent = texto;
  return nuevo;
}

function opcion(valor: string, texto: string) {
  return new Option(texto, valor);
}

function campo(formulario: HTMLFormElement, control: HTMLInputElement | HTMLSelectElement, titulo: string) {
  const etiqueta = nodo("label", titulo);
  etiqueta.append(control);
  formulario.append(etiqueta);
  return control;
}

function cantidad(maximo: number, inicial: number) {
  const input = nodo("input");
  input.type = "number";
  input.required = true;
  input.min = "1";
  input.max = String(maximo);
  input.value = String(inicial);
  return input;
}

function formularioEvento(
  lote: LoteLocal,
  estacion: EstacionLocal,
  usuario: number,
  tipo: Evento["tipo"],
) {
  const formulario = nodo("form");
  formulario.className = "formulario mt-3 space-y-3";
  const limite = tipo === "inicio" ? estacion.por_iniciar : estacion.en_curso;
  const unidades = campo(formulario, cantidad(limite, tipo === "defecto" ? 1 : limite), "Cantidad");
  const causa = nodo("input");
  causa.maxLength = 50;
  causa.required = true;
  const resolucion = nodo("select");
  resolucion.append(opcion("reparar", "Reparar"), opcion("descartar", "Descartar"));
  const material = nodo("select");
  material.append(opcion("", "Sin merma de material"));
  for (const m of lote.materiales) material.append(opcion(String(m.id), `${m.nombre} (${m.unidad})`));
  const merma = nodo("input");
  merma.type = "number";
  merma.min = "0.01";
  merma.step = "0.01";
  if (tipo === "defecto") {
    campo(formulario, causa, "Causa");
    campo(formulario, resolucion, "Resolución");
    campo(formulario, material, "Material perdido");
    campo(formulario, merma, "Cantidad de material perdido");
  }
  const titulos = { inicio: "Registrar inicio", termino: "Registrar término", defecto: "Guardar defecto" };
  const guardar = nodo("button", titulos[tipo]);
  guardar.className = "boton boton-primario";
  guardar.type = "submit";
  formulario.append(guardar);
  formulario.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    if (guardar.disabled) return;
    // La merma es obligatoria al descartar solo en corte (o si la descarga no lo indica):
    // después del corte el cuero ya se descontó y solo se registra una pérdida adicional.
    const exigeMerma = resolucion.value === "descartar" && estacion.corte !== false;
    if (tipo === "defecto" && (
      Boolean(material.value) !== Boolean(merma.value) ||
      (exigeMerma && !material.value)
    )) {
      resultado.textContent = "Indica el material perdido y su cantidad para registrar la merma.";
      return;
    }
    guardar.disabled = true;
    const evento: Evento = {
      clave: crypto.randomUUID(),
      codigo: lote.codigo,
      estacion: estacion.id,
      cantidad: Number(unidades.value),
      tipo,
      ts_dispositivo: new Date().toISOString(),
    };
    if (tipo === "defecto") {
      evento.causa = causa.value.trim();
      evento.resolucion = resolucion.value;
      if (material.value) {
        evento.material = Number(material.value);
        evento.merma = merma.value;
      }
    }
    try {
      await db.transaction("rw", db.sesion, db.cola, async () => {
        const sesion = await db.sesion.get("actual");
        if (pausado || sesion?.usuario !== usuario || Date.parse(sesion.vence) <= Date.now()) {
          throw new Error("Vuelve a iniciar sesión en Taller.");
        }
        await db.cola.add({ usuario, evento });
      });
      resultado.textContent = "Guardado en este dispositivo. Pendiente de sincronizar.";
      await pintar();
      if (navigator.onLine) void actualizar();
    } catch {
      resultado.textContent = "No se guardó el registro. Revisa la sesión y el almacenamiento del dispositivo.";
      guardar.disabled = false;
    }
  });
  return formulario;
}

async function pintar(conservarEdicion = false) {
  const version = ++versionVista;
  if (!pausado) await sesionVigente();
  const { sesion, cola, lotes } = await db.transaction("r", db.sesion, db.cola, db.lotes, async () => {
    const sesion = pausado ? undefined : await db.sesion.get("actual");
    return {
      sesion,
      cola: sesion ? await colaUsuario(sesion.usuario) : [],
      lotes: sesion ? await db.lotes.toArray() : [],
    };
  });
  if (version !== versionVista) return;
  const cambioUsuario = usuarioEnPantalla !== sesion?.usuario;
  usuarioEnPantalla = sesion?.usuario;
  if (cambioUsuario) seleccionado = "";
  elemento("lotes").hidden = !sesion;
  resumen.textContent = sesion ? `${cola.filter((fila) => !fila.conflicto).length} pendientes de sincronizar.` : "";
  selector.replaceChildren(opcion("", "Selecciona un lote"), ...lotes.map((lote) => opcion(lote.codigo, lote.nombre)));
  selector.value = seleccionado;
  const conflictos = cola.filter((fila) => fila.conflicto);
  elemento("conflictos").hidden = !conflictos.length;
  elemento("lista-conflictos").replaceChildren(
    ...conflictos.map((fila) => nodo("li", `${fila.evento.tipo} · ${fila.evento.codigo} · ${fila.conflicto}`)),
  );
  const foco = document.activeElement;
  if (conservarEdicion && sesion && !cambioUsuario && foco?.matches("input, select") && detalle.contains(foco)) {
    return;
  }
  detalle.replaceChildren();
  const lote = lotes.find((fila) => fila.codigo === seleccionado);
  if (!sesion || !lote) return;
  detalle.append(nodo("h2", lote.nombre));
  for (const estacion of proyectarEstaciones(lote, cola)) {
    const panel = nodo("article");
    panel.className = "panel p-4";
    panel.append(nodo("h3", estacion.nombre), nodo("p", `${estacion.terminadas} terminadas.`));
    if (estacion.en_curso) {
      panel.append(formularioEvento(lote, estacion, sesion.usuario, "termino"));
      const bloque = nodo("details");
      bloque.append(nodo("summary", "Registrar defecto"), formularioEvento(lote, estacion, sesion.usuario, "defecto"));
      panel.append(bloque);
    } else if (estacion.por_iniciar) {
      panel.append(formularioEvento(lote, estacion, sesion.usuario, "inicio"));
    } else {
      panel.append(nodo("p", "No hay correas disponibles para iniciar."));
    }
    detalle.append(panel);
  }
}

async function elegir(valor: string) {
  const limpio = valor.trim().toLowerCase();
  seleccionado = uuid.test(limpio) ? limpio : "";
  const lote = seleccionado && (await db.lotes.get(seleccionado));
  resultado.textContent = lote ? "" : "El lote no está disponible en este dispositivo.";
  await pintar();
}

async function actualizar() {
  if (enCurso || pausado) return;
  if (temporizador !== undefined) window.clearTimeout(temporizador);
  enCurso = true;
  try {
    if (!navigator.onLine) throw new Error("Sin conexión");
    const activa = navigator.locks
      ? await navigator.locks.request("correas-taller-sync", { ifAvailable: true }, (lock) =>
        lock ? sincronizar() : true)
      : await sincronizar();
    conexion.textContent = activa ? "Taller conectado." : "Inicia sesión para preparar Taller sin conexión.";
    espera = 30000;
  } catch {
    conexion.textContent = "Sin conexión con el servidor. Los registros pendientes quedan guardados.";
    espera = Math.min(espera * 2, 300000);
  } finally {
    enCurso = false;
    if (pausado) await cerrarSesionLocal();
    await pintar(true);
    if (!pausado) {
      const demora = solicitada ? 0 : espera;
      solicitada = false;
      temporizador = window.setTimeout(() => void actualizar(), demora);
    }
  }
}

buscador.addEventListener("submit", (ev) => {
  ev.preventDefault();
  void elegir(codigo.value);
});
selector.addEventListener("change", () => void elegir(selector.value));
activarEscaner((leido) => void elegir(leido));
window.addEventListener("online", () => void actualizar());
window.addEventListener("offline", () => {
  if (!pausado) conexion.textContent = "Sin señal. Los registros nuevos se guardan en este dispositivo.";
});
elemento("sincronizar-ahora").addEventListener("click", () => {
  pausado = false;
  recordarPausa(false);
  if (enCurso) solicitada = true;
  else void actualizar();
});
elemento("cerrar-taller").addEventListener("click", async () => {
  pausado = true;
  recordarPausa(true);
  await cerrarSesionLocal();
  conexion.textContent = "Taller cerrado en este dispositivo.";
  resultado.textContent = "";
  await pintar();
});

if (import.meta.env.PROD && "serviceWorker" in navigator) {
  void navigator.serviceWorker.register(`${import.meta.env.BASE_URL}sw.js`).catch(() => {
    resultado.textContent = "El navegador no pudo preparar la aplicación para abrirla sin señal.";
  });
}
void pintar();
if (pausado) conexion.textContent = "Taller cerrado en este dispositivo.";
else void actualizar();

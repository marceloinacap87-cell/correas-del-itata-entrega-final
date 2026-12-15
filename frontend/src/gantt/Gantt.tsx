import { useEffect, useState } from "react";
import { dias, formatearFecha, horaActual } from "../comun/formato";
import { consultarProgramacion, type Programacion } from "./datos";
import { CLASE_ESTADO, ETIQUETA_ESTADO, textoEstacion } from "./formato";
import { GraficoGantt, type Escala } from "./GraficoGantt";

type PropiedadesGantt = {
  url: string;
  pedir?: typeof fetch;
};

type Estado =
  | { tipo: "cargando"; anterior: Programacion | null }
  | { tipo: "listo"; programacion: Programacion; hora: string }
  | { tipo: "error"; mensaje: string; anterior: Programacion | null };

const ESCALAS: [Escala, string][] = [
  ["dia", "Día"],
  ["semana", "Semana"],
];

// Gantt del taller (HU-30). Pide GET /api/v1/programacion/ al montar y con "Actualizar". El
// servidor reprograma el saldo por fabricar y decide qué pedido va en plazo, en riesgo o
// atrasado; la isla lo dibuja con frappe-gantt y lo repite en tablas para lector de pantalla y
// teléfono, donde el gráfico no se muestra.
export function GanttTaller({ url, pedir }: PropiedadesGantt) {
  const [estado, setEstado] = useState<Estado>({ tipo: "cargando", anterior: null });
  const [version, setVersion] = useState(0);
  const [escala, setEscala] = useState<Escala>("dia");
  const programacion = estado.tipo === "listo" ? estado.programacion : estado.anterior;
  const cargando = estado.tipo === "cargando";

  useEffect(() => {
    let vigente = true;
    void consultarProgramacion(url, pedir).then((resultado) => {
      if (!vigente) {
        return;
      }
      setEstado((previo) => {
        const anterior = previo.tipo === "listo" ? previo.programacion : previo.anterior;
        return resultado.ok
          ? { tipo: "listo", programacion: resultado.datos, hora: horaActual() }
          : { tipo: "error", mensaje: resultado.mensaje, anterior };
      });
    });
    return () => {
      vigente = false;
    };
  }, [url, pedir, version]);

  function actualizar() {
    setEstado({ tipo: "cargando", anterior: programacion });
    setVersion((valor) => valor + 1);
  }

  return (
    <section aria-labelledby="gantt-titulo" aria-busy={cargando} className="mt-5 space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="gantt-titulo" className="text-2xl">
          Programación del taller
        </h2>
        <div className="flex flex-wrap items-center gap-2">
          <div role="group" aria-label="Escala del Gantt" className="flex gap-1">
            {ESCALAS.map(([valor, texto]) => (
              <button
                key={valor}
                type="button"
                className={`boton ${escala === valor ? "boton-primario" : "boton-secundario"}`}
                aria-pressed={escala === valor}
                onClick={() => setEscala(valor)}
              >
                {texto}
              </button>
            ))}
          </div>
          <button
            type="button"
            className="boton boton-secundario"
            onClick={actualizar}
            disabled={cargando}
          >
            {cargando ? "Actualizando…" : "Actualizar"}
          </button>
        </div>
      </div>

      <div role="alert">
        {estado.tipo === "error" && (
          <p className="aviso bg-peligro-fondo text-peligro">{estado.mensaje}</p>
        )}
      </div>
      <div role="status">
        {cargando && <p className="text-sm text-tinta-suave">Cargando la programación…</p>}
        {estado.tipo === "listo" && (
          <p className="text-sm text-tinta-suave">
            Programación calculada a las {estado.hora}: {estado.programacion.resumen.pedidos}{" "}
            pedidos, {estado.programacion.resumen.en_riesgo} en riesgo y{" "}
            {estado.programacion.resumen.atrasados} atrasados.
          </p>
        )}
      </div>

      {programacion && <Contenido programacion={programacion} escala={escala} />}
    </section>
  );
}

function Contenido({ programacion, escala }: { programacion: Programacion; escala: Escala }) {
  const { resumen } = programacion;
  return (
    <>
      {programacion.limitado && <p>Se muestran los primeros 30 pedidos por fecha comprometida.</p>}
      {programacion.error && (
        <p className="aviso bg-alerta-fondo text-alerta">{programacion.error}</p>
      )}

      <dl className="ficha">
        <div>
          <dt>Pedidos programados</dt>
          <dd>{resumen.pedidos}</dd>
        </div>
        <div>
          <dt>En riesgo</dt>
          <dd className={resumen.en_riesgo > 0 ? "text-alerta" : undefined}>{resumen.en_riesgo}</dd>
        </div>
        <div>
          <dt>Atrasados</dt>
          <dd className={resumen.atrasados > 0 ? "text-peligro" : undefined}>
            {resumen.atrasados}
          </dd>
        </div>
      </dl>

      {programacion.barras.length > 0 && (
        // El gráfico es una vista de apoyo: la tabla siguiente tiene la misma información
        // para lector de pantalla y teléfono, así que el gráfico queda oculto para ambos.
        <div className="isla-gantt hidden sm:block" aria-hidden="true">
          <p className="mb-2 flex flex-wrap items-center gap-2 text-sm text-tinta-suave">
            {(["en_plazo", "en_riesgo", "atrasado"] as const).map((clave) => (
              <span key={clave} className={`estado ${CLASE_ESTADO[clave]}`}>
                {ETIQUETA_ESTADO[clave]}
              </span>
            ))}
            <span>Toca una barra para ver el lote. La línea marca hoy.</span>
          </p>
          <GraficoGantt barras={programacion.barras} escala={escala} />
        </div>
      )}

      <section aria-labelledby="gantt-pedidos">
        <h3 id="gantt-pedidos" className="text-xl">
          Detalle por pedido
        </h3>
        {programacion.pedidos.length === 0 ? (
          <p className="mt-2 text-tinta-suave">Sin programación para mostrar.</p>
        ) : (
          <div className="panel mt-2 overflow-x-auto">
            <table className="tabla tabla-apilable">
              <caption className="sr-only">
                Pedidos programados, con su entrega estimada, atraso, estación actual y lotes
              </caption>
              <thead>
                <tr>
                  <th scope="col">Pedido</th>
                  <th scope="col">Estado</th>
                  <th scope="col">Inicio</th>
                  <th scope="col">Entrega estimada</th>
                  <th scope="col">Comprometida</th>
                  <th scope="col">Estación</th>
                  <th scope="col">Lotes</th>
                </tr>
              </thead>
              <tbody>
                {programacion.pedidos.map((pedido) => (
                  <tr key={pedido.numero}>
                    <th scope="row">
                      <a href={pedido.url}>Pedido {pedido.numero}</a>
                    </th>
                    <td data-etiqueta="Estado">
                      <span className={`estado ${CLASE_ESTADO[pedido.estado]}`}>
                        {ETIQUETA_ESTADO[pedido.estado]}
                        {pedido.dias_atraso > 0 && ` · ${dias(pedido.dias_atraso)} tarde`}
                      </span>
                    </td>
                    <td data-etiqueta="Inicio">{formatearFecha(pedido.inicio)}</td>
                    <td data-etiqueta="Entrega estimada">{formatearFecha(pedido.entrega)}</td>
                    <td data-etiqueta="Comprometida">
                      {pedido.fecha_comprometida ? formatearFecha(pedido.fecha_comprometida) : "—"}
                    </td>
                    <td data-etiqueta="Estación">{textoEstacion(pedido.estacion)}</td>
                    <td data-etiqueta="Lotes">
                      <ul className="lista-detalle">
                        {programacion.barras
                          .filter((barra) => barra.pedido === pedido.numero)
                          .map((barra) => (
                            <li key={barra.id}>
                              {barra.producto}: {barra.cantidad} correas, entrega{" "}
                              {formatearFecha(barra.entrega)}
                            </li>
                          ))}
                      </ul>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section aria-labelledby="gantt-carga">
        <h3 id="gantt-carga" className="text-xl">
          Carga por estación
        </h3>
        <div className="panel mt-2 overflow-x-auto">
          <table className="tabla tabla-apilable">
            <caption className="sr-only">
              Correas por estación según los avances registrados
            </caption>
            <thead>
              <tr>
                <th scope="col">Estación</th>
                <th scope="col" className="cifra">
                  Por iniciar
                </th>
                <th scope="col" className="cifra">
                  En curso
                </th>
                <th scope="col" className="cifra">
                  Terminadas
                </th>
              </tr>
            </thead>
            <tbody>
              {programacion.estaciones.length === 0 ? (
                <tr>
                  <td colSpan={4}>Sin estaciones activas.</td>
                </tr>
              ) : (
                programacion.estaciones.map((estacion) => (
                  <tr key={estacion.nombre}>
                    <th scope="row">{estacion.nombre}</th>
                    <td className="cifra" data-etiqueta="Por iniciar">
                      {estacion.por_iniciar}
                    </td>
                    <td className="cifra" data-etiqueta="En curso">
                      {estacion.en_curso}
                    </td>
                    <td className="cifra" data-etiqueta="Terminadas">
                      {estacion.terminadas}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      <section aria-labelledby="gantt-atrasados">
        <h3 id="gantt-atrasados" className="text-xl">
          Pedidos con la fecha comprometida vencida
        </h3>
        <ul className="mt-2">
          {programacion.atrasados.length === 0 ? (
            <li>Sin atrasos en la cola mostrada.</li>
          ) : (
            programacion.atrasados.map((pedido) => (
              <li key={pedido.numero}>
                <a href={pedido.url}>Pedido {pedido.numero}</a> · comprometido para el{" "}
                {formatearFecha(pedido.fecha_comprometida)}
              </li>
            ))
          )}
        </ul>
      </section>
    </>
  );
}

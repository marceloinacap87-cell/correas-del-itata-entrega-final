import { dias, formatearFecha } from "../comun/formato";
import { useConsulta } from "../comun/useConsulta";
import { consultarSimulacion, type DatosSimulador, type Simulacion } from "./datos";

type PropiedadesSimulador = {
  datos: DatosSimulador;
  pedir?: typeof fetch;
};

// Simulador de urgencias (CU-08, HU-26). El servidor compara la cola habitual con una donde este
// pedido tiene la prioridad más alta y devuelve los pedidos que cambian de fecha y el resumen.
// Simular no guarda nada: las prioridades y las fechas comprometidas quedan como están.
export function Simulador({ datos, pedir }: PropiedadesSimulador) {
  const {
    estado,
    actual: simulacion,
    cargando: calculando,
    ejecutar: simular,
  } = useConsulta(() => consultarSimulacion(datos, pedir));

  return (
    <section
      aria-labelledby="simulador-titulo"
      aria-busy={calculando}
      className="rounded-panel border border-borde bg-pagina p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 id="simulador-titulo" className="text-lg font-semibold text-tinta">
            Simular como pedido urgente
          </h3>
          <p className="text-sm text-tinta-suave">
            Muestra a quién atrasa darle la prioridad más alta. No cambia prioridades ni fechas.
          </p>
        </div>
        <button
          type="button"
          className="boton boton-secundario"
          onClick={() => void simular()}
          disabled={calculando}
        >
          {calculando ? "Simulando…" : simulacion ? "Volver a simular" : "Simular urgencia"}
        </button>
      </div>

      <div role="alert">
        {estado.tipo === "error" && (
          <p className="aviso mt-3 bg-peligro-fondo text-peligro">{estado.mensaje}</p>
        )}
      </div>
      <div role="status">
        {estado.tipo === "listo" && (
          <p className="mt-3 text-sm text-tinta-suave">
            Simulado a las {estado.hora}. {resumenEnPalabras(estado.datos)}
          </p>
        )}
      </div>

      {simulacion && <Resultado simulacion={simulacion} />}
    </section>
  );
}

function pedidos(cantidad: number): string {
  return `${cantidad} pedido${cantidad === 1 ? "" : "s"}`;
}

// Frase corta para el lector de pantalla, con los mismos números del resumen del servidor.
function resumenEnPalabras({ resumen }: Simulacion): string {
  if (resumen.atrasados === 0) {
    return "Ningún otro pedido se atrasa.";
  }
  const verbo = resumen.atrasados === 1 ? "Se atrasa" : "Se atrasan";
  const quedan = resumen.fuera_de_fecha === 1 ? "queda" : "quedan";
  return `${verbo} ${pedidos(resumen.atrasados)}; ${resumen.fuera_de_fecha} ${quedan} fuera de plazo.`;
}

function Cambio({ dias: cambio }: { dias: number }) {
  if (cambio > 0) {
    return <span className="estado estado-alerta">{dias(cambio)} de atraso</span>;
  }
  if (cambio < 0) {
    return <span className="estado estado-ok">{dias(-cambio)} antes</span>;
  }
  return <span className="text-tinta-suave">Sin cambio</span>;
}

function Resultado({ simulacion }: { simulacion: Simulacion }) {
  const { resumen } = simulacion;
  const otros = simulacion.afectados.filter((fila) => !fila.simulado);
  return (
    <div className="mt-4 space-y-4">
      <dl className="ficha">
        <div>
          <dt>Este pedido</dt>
          <dd>
            {resumen.adelanto_dias > 0
              ? `Se adelanta ${dias(resumen.adelanto_dias)}`
              : "No se adelanta"}
          </dd>
        </div>
        <div>
          <dt>Pedidos que se atrasan</dt>
          <dd className={resumen.atrasados > 0 ? "text-alerta" : undefined}>{resumen.atrasados}</dd>
        </div>
        <div>
          <dt>Quedan fuera de plazo</dt>
          <dd className={resumen.fuera_de_fecha > 0 ? "text-peligro" : undefined}>
            {resumen.fuera_de_fecha}
          </dd>
        </div>
      </dl>
      {otros.length === 0 && (
        <p className="text-tinta-suave">Ningún otro pedido cambia su fecha de entrega.</p>
      )}
      <div className="overflow-x-auto">
        <table className="tabla tabla-apilable">
          <caption className="sr-only">
            Pedidos cuya fecha de entrega cambia si el pedido N° {simulacion.numero} pasa a ser
            urgente
          </caption>
          <thead>
            <tr>
              <th scope="col">Pedido</th>
              <th scope="col">Fecha base</th>
              <th scope="col">Con urgencia</th>
              <th scope="col">Cambio</th>
              <th scope="col">Compromiso</th>
            </tr>
          </thead>
          <tbody>
            {simulacion.afectados.map((fila) => (
              <tr key={fila.numero}>
                <th scope="row">
                  <a href={fila.url}>Pedido {fila.numero}</a>
                  {fila.simulado && <span className="estado estado-info ml-2">Simulado</span>}
                </th>
                <td data-etiqueta="Fecha base">{formatearFecha(fila.fecha_base)}</td>
                <td data-etiqueta="Con urgencia">{formatearFecha(fila.fecha_urgente)}</td>
                <td data-etiqueta="Cambio">
                  <Cambio dias={fila.cambio_dias} />
                </td>
                <td data-etiqueta="Compromiso">
                  {fila.fuera_de_fecha ? (
                    <span className="estado estado-peligro">Fuera de plazo</span>
                  ) : (
                    "—"
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

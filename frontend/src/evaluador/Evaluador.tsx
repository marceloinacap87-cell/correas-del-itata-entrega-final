import { useConsulta } from "../comun/useConsulta";
import { consultarEvaluacion, type DatosEvaluador, type Evaluacion } from "./datos";
import {
  dias,
  formatearCantidad,
  formatearFecha,
  formatearPesos,
  unidadMaterial,
} from "../comun/formato";

type PropiedadesEvaluador = {
  datos: DatosEvaluador;
  pedir?: typeof fetch;
};

// Evaluador de pedido (CU-04 a CU-06). El servidor calcula la fecha, el limitante, las
// alternativas, el margen y el cupo con la cola actual; la isla solo los muestra. Calcular
// aquí no guarda nada: proponer la fecha sigue siendo el formulario "Evaluar fecha de entrega".
export function Evaluador({ datos, pedir }: PropiedadesEvaluador) {
  const {
    estado,
    actual: evaluacion,
    cargando: calculando,
    ejecutar: calcular,
  } = useConsulta(() => consultarEvaluacion(datos, pedir));

  return (
    <section
      aria-labelledby="evaluador-titulo"
      aria-busy={calculando}
      className="rounded-panel border border-borde bg-pagina p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 id="evaluador-titulo" className="text-lg font-semibold text-tinta">
            Evaluador de pedido
          </h3>
          <p className="text-sm text-tinta-suave">
            Calcula con la cola actual del taller. No guarda nada ni reserva materiales.
          </p>
        </div>
        <button
          type="button"
          className="boton boton-primario"
          onClick={() => void calcular()}
          disabled={calculando}
        >
          {calculando ? "Calculando…" : evaluacion ? "Volver a calcular" : "Calcular evaluación"}
        </button>
      </div>

      {/* Una sola región viva por mensaje: el error es una alerta y el cálculo, un estado. */}
      <div role="alert">
        {estado.tipo === "error" && (
          <p className="aviso mt-3 bg-peligro-fondo text-peligro">{estado.mensaje}</p>
        )}
      </div>
      <div role="status">
        {estado.tipo === "listo" && (
          <p className="mt-3 text-sm text-tinta-suave">
            Calculado a las {estado.hora}. Si cambia la cola, vuelve a calcular.
          </p>
        )}
      </div>

      {evaluacion && <Resultado evaluacion={evaluacion} />}
    </section>
  );
}

function Holgura({ evaluacion }: { evaluacion: Evaluacion }) {
  const { holgura_dias: holgura, fecha_solicitada: solicitada } = evaluacion;
  if (holgura === null || solicitada === null) {
    return <span className="estado estado-neutro">Sin fecha solicitada</span>;
  }
  if (holgura === 0) {
    return (
      <span className="estado estado-alerta">
        Llega justo en la fecha solicitada ({formatearFecha(solicitada)}), sin holgura
      </span>
    );
  }
  if (holgura > 0) {
    return (
      <span className="estado estado-ok">
        Llega a tiempo · {dias(holgura)} de holgura frente al {formatearFecha(solicitada)}
      </span>
    );
  }
  return (
    <span className="estado estado-peligro">
      {dias(-holgura)} después de lo solicitado ({formatearFecha(solicitada)})
    </span>
  );
}

function Resultado({ evaluacion }: { evaluacion: Evaluacion }) {
  const muestraCostos = evaluacion.alternativas.some((a) => a.costo_neto !== undefined);
  return (
    <div className="mt-4 space-y-5">
      <dl className="ficha">
        <div>
          <dt>Entrega estimada</dt>
          <dd className="text-2xl">{formatearFecha(evaluacion.fecha_entrega)}</dd>
        </div>
        <div>
          <dt>Factor limitante</dt>
          <dd>{evaluacion.limitante.explicacion || "Sin factor limitante informado"}</dd>
        </div>
      </dl>
      <p className="-mt-2">
        <Holgura evaluacion={evaluacion} />
      </p>
      {evaluacion.fecha_sugerida && evaluacion.fecha_sugerida !== evaluacion.fecha_entrega && (
        <p className="aviso bg-alerta-fondo text-alerta">
          La cola cambió: la propuesta guardada es del {formatearFecha(evaluacion.fecha_sugerida)} y
          es la que se aprobaría. Usa «Volver a evaluar» para guardar la fecha nueva.
        </p>
      )}

      <section aria-labelledby="evaluador-faltantes">
        <h4 id="evaluador-faltantes" className="font-semibold">
          Materiales que faltan
        </h4>
        {evaluacion.faltantes.length === 0 ? (
          <p className="mt-1 text-tinta-suave">El stock disponible alcanza para este pedido.</p>
        ) : (
          <ul className="mt-1 list-disc space-y-1 pl-5">
            {evaluacion.faltantes.map((fila) => (
              <li key={fila.codigo}>
                <span className="font-semibold">{fila.nombre}</span> ({fila.codigo}): faltan{" "}
                {formatearCantidad(fila.faltante)}{" "}
                {unidadMaterial(fila.unidad, Number(fila.faltante))}, comprar {fila.a_comprar}{" "}
                {unidadMaterial(fila.unidad, fila.a_comprar)}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="evaluador-alternativas">
        <h4 id="evaluador-alternativas" className="font-semibold">
          Proveedores de respaldo
        </h4>
        {evaluacion.alternativas.length === 0 ? (
          <p className="mt-1 text-tinta-suave">
            Ningún proveedor de respaldo adelanta la entrega con la cola actual.
          </p>
        ) : (
          <div className="mt-2 overflow-x-auto">
            <table className="tabla tabla-apilable">
              <caption className="sr-only">
                Alternativas de compra que adelantan la entrega del pedido N° {evaluacion.numero}
              </caption>
              <thead>
                <tr>
                  <th scope="col">Proveedor</th>
                  <th scope="col">Material</th>
                  <th scope="col" className="cifra">
                    Cantidad
                  </th>
                  {muestraCostos && (
                    <th scope="col" className="cifra">
                      Costo neto
                    </th>
                  )}
                  <th scope="col" className="cifra">
                    Entrega
                  </th>
                </tr>
              </thead>
              <tbody>
                {evaluacion.alternativas.map((alternativa) => (
                  <tr key={`${alternativa.proveedor}-${alternativa.material}`}>
                    <td>{alternativa.proveedor}</td>
                    <td>{alternativa.material}</td>
                    <td className="cifra" data-etiqueta="Cantidad">
                      {formatearCantidad(alternativa.cantidad)}
                    </td>
                    {muestraCostos && (
                      <td className="cifra" data-etiqueta="Costo neto">
                        {alternativa.costo_neto === undefined
                          ? "—"
                          : formatearPesos(alternativa.costo_neto)}
                      </td>
                    )}
                    <td className="cifra" data-etiqueta="Entrega">
                      {formatearFecha(alternativa.fecha)}
                      <span className="block text-sm text-tinta-suave">
                        {dias(alternativa.dias_antes)} antes
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {evaluacion.entrega_parcial && evaluacion.fecha_solicitada && (
        <section aria-labelledby="evaluador-parcial">
          <h4 id="evaluador-parcial" className="font-semibold">
            Entrega parcial
          </h4>
          <p className="mt-1">
            {evaluacion.entrega_parcial.correas === 0
              ? `Ninguna correa alcanza a entregarse al ${formatearFecha(evaluacion.fecha_solicitada)}.`
              : `${evaluacion.entrega_parcial.correas} de ${evaluacion.entrega_parcial.total} correas podrían entregarse al ${formatearFecha(evaluacion.fecha_solicitada)}.`}
          </p>
        </section>
      )}

      {evaluacion.margen && (
        <section aria-labelledby="evaluador-margen">
          <h4 id="evaluador-margen" className="font-semibold">
            Margen sobre materiales
          </h4>
          <dl className="ficha mt-1">
            <div>
              <dt>Ingreso neto pendiente</dt>
              <dd>{formatearPesos(evaluacion.margen.ingreso_neto)}</dd>
            </div>
            <div>
              <dt>Costo de materiales</dt>
              <dd>
                {evaluacion.margen.costo_material === null
                  ? "Faltan precios de proveedores"
                  : formatearPesos(evaluacion.margen.costo_material)}
              </dd>
            </div>
            <div>
              <dt>Margen</dt>
              <dd>
                {evaluacion.margen.margen === null ? "—" : formatearPesos(evaluacion.margen.margen)}
              </dd>
            </div>
          </dl>
        </section>
      )}

      {evaluacion.credito && (
        <section aria-labelledby="evaluador-credito">
          <h4 id="evaluador-credito" className="font-semibold">
            Cupo de crédito
          </h4>
          <dl className="ficha mt-1">
            <div>
              <dt>Cupo registrado</dt>
              <dd>{formatearPesos(evaluacion.credito.cupo)}</dd>
            </div>
            <div>
              <dt>Saldo de otros pedidos</dt>
              <dd>{formatearPesos(evaluacion.credito.comprometido)}</dd>
            </div>
            <div>
              <dt>Este pedido, con IVA</dt>
              <dd>{formatearPesos(evaluacion.credito.pedido)}</dd>
            </div>
          </dl>
          {evaluacion.credito.excede && (
            <p className="aviso mt-2 bg-alerta-fondo text-alerta">
              Supera el cupo: aprobarlo requiere tu autorización y un motivo.
            </p>
          )}
        </section>
      )}
    </div>
  );
}

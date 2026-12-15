import { useEffect, useRef, useState } from "react";
import type { Respuesta } from "./api";
import { horaActual } from "./formato";

// Estados de una consulta que el usuario dispara con un botón. Mientras calcula o si falla, se
// sigue mostrando el último resultado bueno para que la pantalla no salte.
export type EstadoConsulta<T> =
  | { tipo: "inicial" }
  | { tipo: "calculando"; anterior: T | null }
  | { tipo: "listo"; datos: T; hora: string }
  | { tipo: "error"; mensaje: string; anterior: T | null };

export function ultimoResultado<T>(estado: EstadoConsulta<T>): T | null {
  if (estado.tipo === "listo") {
    return estado.datos;
  }
  return estado.tipo === "inicial" ? null : estado.anterior;
}

// Encapsula la máquina de estados común del evaluador y el simulador. Si la isla se desmonta
// mientras espera al servidor, la respuesta se descarta.
export function useConsulta<T>(consultar: () => Promise<Respuesta<T>>) {
  const [estado, setEstado] = useState<EstadoConsulta<T>>({ tipo: "inicial" });
  const montado = useRef(true);
  useEffect(() => {
    montado.current = true;
    return () => {
      montado.current = false;
    };
  }, []);
  const actual = ultimoResultado(estado);

  async function ejecutar() {
    setEstado({ tipo: "calculando", anterior: actual });
    const resultado = await consultar();
    if (!montado.current) {
      return;
    }
    setEstado(
      resultado.ok
        ? { tipo: "listo", datos: resultado.datos, hora: horaActual() }
        : { tipo: "error", mensaje: resultado.mensaje, anterior: actual },
    );
  }

  return { estado, actual, cargando: estado.tipo === "calculando", ejecutar };
}

// Formatos de Chile compartidos por las islas, iguales a los de las plantillas: "$15.588.000" y
// "27-11-2026".

const pesosCl = new Intl.NumberFormat("es-CL", { maximumFractionDigits: 0 });
const cantidadCl = new Intl.NumberFormat("es-CL", { maximumFractionDigits: 2 });

// En Chile el signo va antes del peso: "-$12.345".
export function formatearPesos(monto: number): string {
  return monto < 0 ? `-$${pesosCl.format(-monto)}` : `$${pesosCl.format(monto)}`;
}

// Las cantidades de material llegan como texto decimal ("5.81") para no perder precisión.
export function formatearCantidad(cantidad: string): string {
  return cantidadCl.format(Number(cantidad));
}

// "2026-11-27" → "27-11-2026", sin pasar por Date para no depender de la zona del navegador.
export function formatearFecha(iso: string): string {
  const [anio, mes, dia] = iso.split("-");
  return `${dia}-${mes}-${anio}`;
}

export function dias(cantidad: number): string {
  return `${cantidad} día${Math.abs(cantidad) === 1 ? "" : "s"}`;
}

export function unidadMaterial(unidad: string, cantidad: number): string {
  if (unidad === "piel") {
    return cantidad === 1 ? "piel" : "pieles";
  }
  return cantidad === 1 ? "unidad" : "unidades";
}

// Hora "HH:mm" de Santiago, para avisos como "Calculado a las 14:05".
const horaCl = new Intl.DateTimeFormat("es-CL", {
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
  timeZone: "America/Santiago",
});

export function horaActual(ahora: Date = new Date()): string {
  return horaCl.format(ahora);
}

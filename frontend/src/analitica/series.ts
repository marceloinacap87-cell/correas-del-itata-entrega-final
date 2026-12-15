export interface SerieMensual { mes: string; entregadas: number | null; devueltas: number | null; estado: string; }
export interface Serie { label: string; data: (number | null)[]; borderColor: string; backgroundColor: string; borderDash?: number[]; }
export const colores = ["#7b4321", "#b4893a", "#24613a", "#23507a", "#9b2318"];
export const meses = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"];

export function comparacionAnual(filas: SerieMensual[]): Serie[] {
  const anos = [...new Set(filas.map(f => f.mes.slice(0, 4)))].sort();
  return anos.map((ano, i) => ({
    label: ano,
    data: meses.map((_, m) => filas.find(f => f.mes === `${ano}-${String(m + 1).padStart(2, "0")}`)?.entregadas ?? null),
    borderColor: colores[i % colores.length]!, backgroundColor: colores[i % colores.length]!,
  }));
}

export function nivelIntensidad(valor: number | null, maximo: number): number {
  if (valor === null) return -1;
  if (valor === 0 || maximo <= 0) return 0;
  return Math.max(1, Math.min(4, Math.ceil((valor / maximo) * 4)));
}

export function numero(valor: unknown): number | null {
  if (valor === null || valor === undefined || valor === "") return null;
  const n = Number(valor);
  return Number.isFinite(n) ? n : null;
}

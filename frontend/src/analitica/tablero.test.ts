import { describe, expect, it } from "vitest";
import { seriesAnuales, seriesTendencia } from "./tablero";

describe("dashboard de Gráficos", () => {
  it("usa un color por año y deja el año en curso en cuero", () => {
    const series = seriesAnuales([
      { ano: 2025, valores: [1, 2], fuentes: ["a", "a"] },
      { ano: 2026, valores: [3, null], fuentes: ["a", null] },
    ]);
    expect(series.map(s => s.label)).toEqual(["2025", "2026"]);
    expect(series[1]!.backgroundColor).toBe("#7b4321");
    expect(series[1]!.data).toEqual([3, null]);
  });

  it("separa real y estimado sin inventar meses", () => {
    const [real, estimado] = seriesTendencia([
      { periodo: "2026-10", nombre: "oct 2026", real: 900, estimado: 900, fuente: "x" },
      { periodo: "2026-11", nombre: "nov 2026", real: null, estimado: 1240, fuente: "Motor predictivo" },
    ]);
    expect(real!.data).toEqual([900, null]);
    expect(estimado!.data).toEqual([900, 1240]);
    expect(estimado!.borderDash).toEqual([6, 4]);
  });
});

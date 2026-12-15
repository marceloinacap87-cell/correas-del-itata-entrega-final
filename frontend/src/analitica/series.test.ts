import { describe, expect, it } from "vitest";
import { colores, comparacionAnual, nivelIntensidad, numero } from "./series";

describe("series de análisis", () => {
  it("conserva los meses ausentes como null y el cero explícito", () => {
    const series = comparacionAnual([{mes:"2025-01",entregadas:0,devueltas:0,estado:"Revisado"},{mes:"2026-02",entregadas:20,devueltas:0,estado:"Observado"}]);
    expect(series[0]!.data).toHaveLength(12);
    expect(series[0]!.data[0]).toBe(0); expect(series[0]!.data[1]).toBeNull();
    expect(series[1]!.data[1]).toBe(20); expect(series[1]!.data[0]).toBeNull();
  });
  it("no convierte ausencia en cero y rechaza números no finitos", () => {
    expect(numero(null)).toBeNull(); expect(numero("")).toBeNull(); expect(numero("NaN")).toBeNull(); expect(numero("1.25")).toBe(1.25);
  });
  it("distingue sin datos, cero y máxima intensidad", () => {
    expect(nivelIntensidad(null,10)).toBe(-1); expect(nivelIntensidad(0,10)).toBe(0); expect(nivelIntensidad(1,10)).toBe(1); expect(nivelIntensidad(10,10)).toBe(4);
  });
  it("acepta una selección vacía", () => expect(comparacionAnual([])).toEqual([]));
  it("asigna la paleta cromática de talabartería a las series", () => {
    expect(colores).toEqual(["#7b4321", "#b4893a", "#24613a", "#23507a", "#9b2318"]);
  });
});

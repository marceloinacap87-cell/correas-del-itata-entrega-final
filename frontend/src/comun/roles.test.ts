import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const tokens = readFileSync(resolve("src/comun/tokens.css"), "utf8");

const perfiles = [
  "dueno",
  "finanzas",
  "administracion",
  "jefe_produccion",
  "jefe_bodega",
  "jefe_comercial",
  "operario",
];

function color(nombre: string): string {
  const valor = new RegExp(`--${nombre}: (#\\p{ASCII_Hex_Digit}{6});`, "u").exec(tokens)?.[1];
  if (!valor) throw new Error(`Falta el token ${nombre}`);
  return valor;
}

function luminancia(hex: string): number {
  const pesos = [0.2126, 0.7152, 0.0722];
  return pesos.reduce((suma, peso, indice) => {
    const comienzo = 1 + indice * 2;
    const canal = Number.parseInt(hex.slice(comienzo, comienzo + 2), 16) / 255;
    const lineal = canal <= 0.04045 ? canal / 12.92 : ((canal + 0.055) / 1.055) ** 2.4;
    return suma + peso * lineal;
  }, 0);
}

function contraste(primerColor: string, segundoColor: string): number {
  const primero = luminancia(primerColor);
  const segundo = luminancia(segundoColor);
  return (Math.max(primero, segundo) + 0.05) / (Math.min(primero, segundo) + 0.05);
}

describe("Identidad visual por rol", () => {
  it.each(perfiles)("%s vincula su par de tokens con contraste AA", (perfil) => {
    const nombre = `rol-${perfil.replaceAll("_", "-")}`;
    const bloque = tokens.split(`[data-rol="${perfil}"] {`)[1]?.split("}")[0];
    expect(bloque).toContain(`--rol: var(--${nombre});`);
    expect(bloque).toContain(`--rol-texto: var(--${nombre}-texto);`);
    expect(contraste(color(nombre), color(`${nombre}-texto`))).toBeGreaterThanOrEqual(4.5);
    expect(contraste(color(nombre), color("mesa-ceniza"))).toBeGreaterThanOrEqual(4.5);
  });
});

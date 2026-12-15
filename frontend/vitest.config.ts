// Configuración de Vitest. Hereda vite.config.ts con mergeConfig para probar las islas con
// los mismos plugins (React) que el build. jsdom simula el navegador, porque las islas
// leen y montan sobre el DOM de la plantilla, y css: false evita procesar Tailwind en
// las pruebas, que no verifican estilos.
import { defineConfig, mergeConfig } from "vitest/config";
import configuracionVite from "./vite.config.ts";

export default mergeConfig(
  configuracionVite,
  defineConfig({
    test: {
      environment: "jsdom",
      include: ["src/**/*.test.{ts,tsx}"],
      css: false,
    },
  }),
);

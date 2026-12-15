import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import { VitePWA } from "vite-plugin-pwa";

// Contrato con django-vite (backend/config/settings): STATIC_URL="/static/",
// static_url_prefix="dist", dev_server_port=5173 y manifest en
// backend/static/dist/.vite/manifest.json. Las claves del manifiesto son las
// rutas de entrada relativas a esta carpeta ("src/comun/main.ts", ...).
//
export default defineConfig({
  base: "/static/dist/",
  plugins: [
    react(),
    tailwindcss(),
    VitePWA({
      registerType: "autoUpdate",
      injectRegister: false,
      manifest: {
        name: "Taller · Talabartería Chillán",
        short_name: "Taller",
        start_url: "/static/dist/taller.html",
        scope: "/static/dist/",
        display: "standalone",
        theme_color: "#332517",
        background_color: "#fcf8ef",
        icons: [{ src: "taller-icon.svg", sizes: "any", type: "image/svg+xml" }],
      },
      workbox: {
        clientsClaim: true,
        skipWaiting: true,
        globPatterns: ["taller.html", "taller-icon.svg", "assets/*.{css,js,wasm}"],
        // Las islas internas del dueño no van en la PWA del taller (sin precios ni clientes).
        // El sitio público (encabezado, pie y portada) tampoco: el taller no lo usa.
        globIgnores: [
          "**/evaluador-*",
          "**/simulador-*",
          "**/gantt-*",
          "**/islas-*",
          "**/publico-*",
          "**/analitica-*",
        ],
        navigateFallback: "taller.html",
        navigateFallbackAllowlist: [/^\/static\/dist\/taller\.html$/],
      },
    }),
  ],
  server: {
    host: true, // escucha en 0.0.0.0 para el contenedor "vite" de Docker
    port: 5173,
    strictPort: true,
    origin: "http://localhost:5173",
  },
  build: {
    outDir: "../backend/static/dist",
    emptyOutDir: true,
    manifest: true,
    // Vite 8 renombró rollupOptions a rolldownOptions (la primera sigue como alias obsoleto).
    rolldownOptions: {
      input: {
        comun: "src/comun/main.ts",
        analitica: "src/analitica/main.ts",
        publico: "src/publico/main.ts",
        evaluador: "src/evaluador/main.tsx",
        simulador: "src/simulador/main.tsx",
        gantt: "src/gantt/main.tsx",
        escanear: "src/taller/escanear.ts",
        taller: "taller.html",
      },
      output: {
        // Lo que comparten las islas del dueño (React, zod y los formatos de Chile) va en un
        // trozo con nombre fijo, para excluirlo del precache de la PWA con "**/islas-*".
        // El taller no usa React ni zod; si un día los usa, hay que quitar esa exclusión.
        codeSplitting: {
          groups: [
            {
              name: "islas-comun",
              test: /node_modules[\\/](react|react-dom|scheduler|zod)[\\/]|src[\\/]evaluador[\\/]formato/,
            },
          ],
        },
      },
    },
  },
});

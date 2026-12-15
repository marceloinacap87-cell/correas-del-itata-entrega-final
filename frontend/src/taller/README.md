El lector en línea del taller (CU-17) se compila desde `escanear.ts`. Usa la cámara en un origen seguro y el lector QR local de ZXing.

La PWA se abre desde **Taller → Abrir Taller sin conexión** después de iniciar sesión. `npm run build` genera `taller.html`, el manifiesto, el service worker y sus recursos en los estáticos de Django. En un entorno fuera de localhost debe servirse por HTTPS.

Workbox precachea la aplicación y Dexie guarda los lotes y los eventos pendientes por usuario. La API valida la sesión y las cantidades al sincronizar. Los conflictos se conservan para su revisión en Producción.

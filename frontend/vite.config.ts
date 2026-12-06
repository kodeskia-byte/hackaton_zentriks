import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

declare const process: { env: Record<string, string | undefined> };

// La API rechaza los POST cuyo Origin no está en CORS_ORIGINS ("Origin no permitido").
// En desarrollo la consola puede terminar en otro puerto (5174, 5175...) o abrirse como
// localhost en vez de 127.0.0.1: si la página viene de esta misma máquina, el proxy
// presenta el origen oficial. Un sitio externo conserva su Origin y la API lo sigue bloqueando.
const DEV_ORIGIN = "http://127.0.0.1:5173";
const LOOPBACK_ORIGIN = /^https?:\/\/(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$/i;

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    // Sin esto, si el 5173 está ocupado Vite se muda a 5174 y queda una segunda consola abierta.
    strictPort: true,
    proxy: {
      // API_TARGET permite apuntar la consola a otro backend (p. ej. un stack de prueba en otro puerto).
      "/api": {
        target: process.env.API_TARGET || "http://127.0.0.1:8000",
        changeOrigin: true,
        ws: true,
        configure: (proxy) => {
          proxy.on("proxyReq", (proxyReq, req) => {
            const origin = req.headers.origin;
            if (typeof origin === "string" && LOOPBACK_ORIGIN.test(origin)) proxyReq.setHeader("origin", DEV_ORIGIN);
          });
        },
      },
    },
  },
  preview: { host: "127.0.0.1", port: 4173 },
});

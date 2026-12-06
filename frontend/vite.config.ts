import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

declare const process: { env: Record<string, string | undefined> };

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    // Sin esto, si el 5173 está ocupado Vite se muda a 5174 y la API rechaza los POST
    // ("Origin no permitido") porque ese origen no está en CORS_ORIGINS.
    strictPort: true,
    proxy: {
      // API_TARGET permite apuntar la consola a otro backend (p. ej. un stack de prueba en otro puerto).
      "/api": { target: process.env.API_TARGET || "http://127.0.0.1:8000", changeOrigin: true, ws: true },
    },
  },
  preview: { host: "127.0.0.1", port: 4173 },
});

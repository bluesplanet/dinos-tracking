import path from "node:path";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": path.resolve(import.meta.dirname, "./src") } },
  build: { chunkSizeWarningLimit: 1500 },
  server: {
    port: 5183,
    // Les appels /api partent vers le backend Python
    proxy: {
      "/api": { target: "http://127.0.0.1:8020", changeOrigin: true, ws: true },
      "/dinos-tracking-v1": { target: "http://127.0.0.1:8020", changeOrigin: true },
    },
  },
});

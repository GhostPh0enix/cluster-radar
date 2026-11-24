import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Vývoj: `npm run dev` + backend na :8080 (RADAR_DEMO=1). Build jde do backendu jako statické soubory.
export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": "http://127.0.0.1:8080" } },
  build: { outDir: "dist", emptyOutDir: true },
});

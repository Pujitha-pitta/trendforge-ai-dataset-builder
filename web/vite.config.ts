import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// `npm run dev` serves the UI on :5173 and forwards /api to `python server.py` on :8000.
export default defineConfig({
  plugins: [react()],
  // Recharts makes one ~200 kB (gzipped) bundle; fine for a local tool, so don't warn about it.
  build: { chunkSizeWarningLimit: 1000 },
  server: {
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
});

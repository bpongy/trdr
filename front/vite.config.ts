import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: {
    // En local, l'API tourne sur uvicorn (voir README) : pas besoin de CORS
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
});

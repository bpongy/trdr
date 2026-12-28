import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: {
    // En local, l'API tourne sur uvicorn (voir README) : pas besoin de CORS.
    // /watch : outil local de signaux (python -m trdr.watch), page signaux.html, hors du build de production.
    proxy: { "/api": "http://127.0.0.1:8000", "/watch": "http://127.0.0.1:8010" },
  },
});

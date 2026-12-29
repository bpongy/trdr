import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      // Yahoo Finance refuse les appels venant d'un navigateur : Vite les relaie, sans rien transmettre du navigateur.
      "/yahoo": {
        target: "https://query1.finance.yahoo.com",
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/yahoo/, ""),
        configure: (proxy) => {
          proxy.on("proxyReq", (request) => {
            for (const name of ["origin", "referer", "cookie"]) request.removeHeader(name);
            request.setHeader("User-Agent", "Mozilla/5.0");
          });
        },
      },
    },
  },
});

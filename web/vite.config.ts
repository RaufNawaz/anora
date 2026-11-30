import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// `npm run dev` serves the app on Vite's port and forwards /api to the Anora server, which must
// be running on 127.0.0.1:8750 (the server refuses any other Host header, hence changeOrigin).
export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    proxy: {
      "/api": { target: "http://127.0.0.1:8750", changeOrigin: true },
    },
  },
  build: {
    target: "es2022",
    // MapLibre and deck.gl are each close to a megabyte minified; the app is served from
    // 127.0.0.1, so one large file is acceptable. The real size is reported by the build.
    chunkSizeWarningLimit: 2500,
  },
});

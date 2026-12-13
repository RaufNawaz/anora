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
    // MapLibre is close to a megabyte minified: its own chunk, cached apart from the app's code.
    // deck.gl (MapView), the conjectures sheet (App) and Monaco (Code) are imported lazily, each
    // its own chunk; Monaco is still the largest. The real sizes are reported by the build.
    chunkSizeWarningLimit: 2500,
    rolldownOptions: {
      output: { codeSplitting: { groups: [{ name: "maplibre", test: /node_modules[\\/]maplibre-gl[\\/]/ }] } },
    },
  },
});
